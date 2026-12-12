"""Xóa sub / watermark video bằng ProPainter (Optical Flow + Video Transformer).

Chạy cục bộ trên GPU NVIDIA (tối ưu cho card 4GB VRAM như RTX 3050 Ti nhờ xử lý trên đúng dải crop
và chia cụm 40–48 khung hình, dùng FP16) hoặc tự động lùi về CPU nếu không có CUDA.

Lần đầu sử dụng sẽ tự tải mã nguồn ProPainter và 3 file trọng số (~200 MB) vào thư mục `ai/propainter/`.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .util import ROOT, check_cancel, log

REPO_URL = "https://github.com/sczhou/ProPainter.git"
WEIGHT_URLS = {
    "ProPainter.pth": "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/ProPainter.pth",
    "recurrent_flow_completion.pth": "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/recurrent_flow_completion.pth",
    "raft-things.pth": "https://github.com/sczhou/ProPainter/releases/download/v0.1.0/raft-things.pth",
}

_LOCK = threading.Lock()
_MODELS: dict | None = None


def _propainter_dir() -> Path:
    return ROOT / "ai" / "propainter"


def _ensure_repo_and_weights() -> Path:
    pdir = _propainter_dir()
    if not (pdir / "model" / "propainter.py").is_file():
        pdir.parent.mkdir(parents=True, exist_ok=True)
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)
        log("clean", "Đang tải mã nguồn ProPainter (chỉ tải một lần) ...")
        r = subprocess.run(
            ["git", "clone", "--depth", "1", REPO_URL, str(pdir)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r.returncode != 0 or not (pdir / "model" / "propainter.py").is_file():
            raise RuntimeError(f"Không tải được mã nguồn ProPainter: {r.stderr.strip()[:300]}")

    wdir = pdir / "weights"
    wdir.mkdir(parents=True, exist_ok=True)
    for fname, url in WEIGHT_URLS.items():
        dst = wdir / fname
        if dst.is_file() and dst.stat().st_size > 1_000_000:
            continue
        check_cancel()
        log("clean", f"Đang tải model ProPainter: {fname} (chỉ tải một lần) ...")
        tmp = dst.with_suffix(".part")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "iContent/1.0"})
            with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as fp:
                while True:
                    check_cancel()
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fp.write(chunk)
            tmp.replace(dst)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
    return pdir


def _load_models() -> dict:
    global _MODELS
    with _LOCK:
        if _MODELS is not None:
            return _MODELS
        try:
            import einops  # noqa: F401
            import torch
            import torchvision  # noqa: F401
        except ImportError as e:
            raise RuntimeError(
                "Xóa video AI (ProPainter) cần PyTorch + einops. "
                "Hãy chạy trong terminal: .venv\\Scripts\\pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126 && .venv\\Scripts\\pip install einops"
            ) from e

        pdir = _ensure_repo_and_weights()
        pdir_str = str(pdir)
        if pdir_str not in sys.path:
            sys.path.insert(0, pdir_str)

        from model.modules.flow_comp_raft import RAFT_bi
        from model.propainter import InpaintGenerator
        from model.recurrent_flow_completion import RecurrentFlowCompleteNet

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        use_half = False  # FP32 dùng ~1 GB VRAM trên vùng crop dải sub, tránh tràn số NaN ở FP16
        wdir = pdir / "weights"

        fix_raft = RAFT_bi(str(wdir / "raft-things.pth"), device)
        fix_flow_complete = RecurrentFlowCompleteNet(str(wdir / "recurrent_flow_completion.pth"))
        for p in fix_flow_complete.parameters():
            p.requires_grad = False
        fix_flow_complete.to(device).eval()

        model = InpaintGenerator(model_path=str(wdir / "ProPainter.pth")).to(device).eval()

        if use_half:
            fix_flow_complete = fix_flow_complete.half()
            model = model.half()

        dev_name = torch.cuda.get_device_name(0) if device.type == "cuda" else "CPU"
        log("clean", f"Đã nạp ProPainter ({dev_name}{' · FP16' if use_half else ''})")
        _MODELS = {
            "device": device,
            "use_half": use_half,
            "raft": fix_raft,
            "flow_complete": fix_flow_complete,
            "model": model,
        }
        return _MODELS


def ensure_ready() -> None:
    """Nạp sẵn model ProPainter trước khi chạy vòng xử lý khung hình."""
    _load_models()


def release() -> None:
    """Giải phóng bộ nhớ đệm VRAM sau khi xóa sub xong để nhường GPU cho bước dựng video."""
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _get_ref_index(mid_neighbor_id: int, neighbor_ids: list[int], length: int, ref_stride: int, ref_num: int) -> list[int]:
    ref_index = []
    if ref_num == -1:
        for i in range(0, length, ref_stride):
            if i not in neighbor_ids:
                ref_index.append(i)
    else:
        start_idx = max(0, mid_neighbor_id - ref_stride * (ref_num // 2))
        end_idx = min(length, mid_neighbor_id + ref_stride * (ref_num // 2))
        for i in range(start_idx, end_idx, ref_stride):
            if i not in neighbor_ids:
                if len(ref_index) > ref_num:
                    break
                ref_index.append(i)
    return ref_index


def inpaint_clip(
    frames_bgr: list[np.ndarray],
    masks_u8: list[np.ndarray | None],
    *,
    neighbor_length: int = 8,
    ref_stride: int = 10,
    raft_iter: int = 12,
    max_side: int = 640,
) -> list[np.ndarray]:
    """Vá một chuỗi khung hình (dải sub đã crop) bằng ProPainter, chỉ thay đúng vùng mask (có feather viền).

    Args:
        frames_bgr: Danh sách khung hình BGR uint8 cùng kích thước (H, W, 3).
        masks_u8: Danh sách mặt nạ uint8 (H, W) tương ứng từng khung (None = khung đó không có chữ).
    """
    n_frames = len(frames_bgr)
    if n_frames == 0:
        return []
    any_mask = any(m is not None and bool(m.any()) for m in masks_u8)
    if not any_mask:
        return frames_bgr

    import scipy.ndimage
    import torch

    ctx = _load_models()
    device = ctx["device"]
    use_half = ctx["use_half"]
    fix_raft = ctx["raft"]
    fix_flow_complete = ctx["flow_complete"]
    model = ctx["model"]

    # Cần tối thiểu 2 khung để tính optical flow
    padded_single = False
    if n_frames == 1:
        frames_bgr = [frames_bgr[0], frames_bgr[0]]
        masks_u8 = [masks_u8[0], masks_u8[0]]
        n_frames = 2
        padded_single = True

    orig_h, orig_w = frames_bgr[0].shape[:2]
    scale = min(1.0, max_side / max(orig_h, orig_w))
    proc_w = max(32, int(round(orig_w * scale)) // 8 * 8)
    proc_h = max(32, int(round(orig_h * scale)) // 8 * 8)

    # Chuẩn bị tensor khung hình [-1, 1] và mask nhị phân [0, 1]
    img_arr = np.empty((n_frames, proc_h, proc_w, 3), dtype=np.float32)
    flow_msk_arr = np.zeros((n_frames, proc_h, proc_w), dtype=np.float32)
    dil_msk_arr = np.zeros((n_frames, proc_h, proc_w), dtype=np.float32)

    for i in range(n_frames):
        rgb = cv2.cvtColor(frames_bgr[i], cv2.COLOR_BGR2RGB)
        if proc_w != orig_w or proc_h != orig_h:
            rgb = cv2.resize(rgb, (proc_w, proc_h), interpolation=cv2.INTER_AREA)
        img_arr[i] = (rgb.astype(np.float32) / 127.5) - 1.0

        m = masks_u8[i]
        if m is not None and m.any():
            if proc_w != orig_w or proc_h != orig_h:
                m_s = cv2.resize(m, (proc_w, proc_h), interpolation=cv2.INTER_NEAREST)
            else:
                m_s = m
            b = (m_s > 127)
            flow_msk_arr[i] = scipy.ndimage.binary_dilation(b, iterations=4).astype(np.float32)
            dil_msk_arr[i] = scipy.ndimage.binary_dilation(b, iterations=2).astype(np.float32)

    frames_t = torch.from_numpy(img_arr).permute(0, 3, 1, 2).unsqueeze(0).to(device)
    flow_masks = torch.from_numpy(flow_msk_arr).unsqueeze(1).unsqueeze(0).to(device)
    masks_dilated = torch.from_numpy(dil_msk_arr).unsqueeze(1).unsqueeze(0).to(device)

    with torch.no_grad():
        # 1) Tính optical flow 2 chiều (tắt cuDNN cho RAFT để tránh lỗi tràn NaN trên một số driver/GPU RTX 30xx + PyTorch 2.x)
        with torch.backends.cudnn.flags(enabled=False):
            gt_flows_f, gt_flows_b = fix_raft(frames_t, iters=raft_iter)
        gt_flows_bi = (gt_flows_f, gt_flows_b)

        if use_half:
            frames_t = frames_t.half()
            flow_masks = flow_masks.half()
            masks_dilated = masks_dilated.half()
            gt_flows_bi = (gt_flows_bi[0].half(), gt_flows_bi[1].half())

        # 2) Hoàn thiện optical flow trong vùng mask
        pred_flows_bi, _ = fix_flow_complete.forward_bidirect_flow(gt_flows_bi, flow_masks)
        pred_flows_bi = fix_flow_complete.combine_flow(gt_flows_bi, pred_flows_bi, flow_masks)

        # 3) Lan truyền pixel nền từ khung hình lân cận (Image Propagation)
        masked_frames = frames_t * (1.0 - masks_dilated)
        prop_imgs, updated_local_masks = model.img_propagation(
            masked_frames, pred_flows_bi, masks_dilated, "nearest"
        )
        updated_frames = frames_t * (1.0 - masks_dilated) + prop_imgs.view(1, n_frames, 3, proc_h, proc_w) * masks_dilated
        updated_masks = updated_local_masks.view(1, n_frames, 1, proc_h, proc_w)

        # 4) Feature Propagation + ProPainter Transformer cho vùng còn thiếu
        comp_frames: list[np.ndarray | None] = [None] * n_frames
        neighbor_stride = max(1, neighbor_length // 2)
        for f in range(0, n_frames, neighbor_stride):
            check_cancel()
            neighbor_ids = list(range(max(0, f - neighbor_stride), min(n_frames, f + neighbor_stride + 1)))
            ref_ids = _get_ref_index(f, neighbor_ids, n_frames, ref_stride, -1)
            selected_imgs = updated_frames[:, neighbor_ids + ref_ids, :, :, :]
            selected_masks = masks_dilated[:, neighbor_ids + ref_ids, :, :, :]
            selected_update_masks = updated_masks[:, neighbor_ids + ref_ids, :, :, :]
            selected_pred_flows_bi = (
                pred_flows_bi[0][:, neighbor_ids[:-1], :, :, :],
                pred_flows_bi[1][:, neighbor_ids[:-1], :, :, :],
            )

            l_t = len(neighbor_ids)
            pred_img = model(selected_imgs, selected_pred_flows_bi, selected_masks, selected_update_masks, l_t)
            pred_img = pred_img.view(-1, 3, proc_h, proc_w)
            pred_img = (pred_img + 1.0) / 2.0
            pred_img = pred_img.cpu().permute(0, 2, 3, 1).float().numpy() * 255.0

            for idx, nf in enumerate(neighbor_ids):
                m_bin = dil_msk_arr[nf][..., None]
                orig_p = ((img_arr[nf] + 1.0) * 127.5)
                blended = pred_img[idx] * m_bin + orig_p * (1.0 - m_bin)
                if comp_frames[nf] is None:
                    comp_frames[nf] = blended
                else:
                    comp_frames[nf] = comp_frames[nf] * 0.5 + blended * 0.5

    # 5) Ghép kết quả về đúng kích thước gốc và chỉ thay vùng mask (viền feather mượt)
    out_frames: list[np.ndarray] = []
    out_count = 1 if padded_single else n_frames
    for i in range(out_count):
        m = masks_u8[i]
        if m is None or not m.any() or comp_frames[i] is None:
            out_frames.append(frames_bgr[i])
            continue
        rec_rgb = np.clip(np.nan_to_num(comp_frames[i], nan=0.0), 0, 255).astype(np.uint8)
        rec_bgr = cv2.cvtColor(rec_rgb, cv2.COLOR_RGB2BGR)
        if proc_w != orig_w or proc_h != orig_h:
            rec_bgr = cv2.resize(rec_bgr, (orig_w, orig_h), interpolation=cv2.INTER_CUBIC)
        a = cv2.GaussianBlur(m, (0, 0), 1.5).astype(np.float32)[..., None] / 255.0
        merged = (rec_bgr.astype(np.float32) * a + frames_bgr[i].astype(np.float32) * (1.0 - a)).astype(np.uint8)
        out_frames.append(merged)

    del frames_t, flow_masks, masks_dilated, gt_flows_bi, pred_flows_bi, prop_imgs, updated_frames, updated_masks
    if device.type == "cuda":
        torch.cuda.empty_cache()
    return out_frames
