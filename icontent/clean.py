"""Xóa hẳn sub gốc in trong video (hardsub_mode = inpaint) — không làm mờ cả dải.

Chỉ xử lý dải phụ đề rồi lưu thành clean_band.mp4; lúc dựng video chỉ cần overlay dải này lên video gốc,
nên phần hình còn lại không bị nén thêm một lần và xử lý rất nhanh.

Cách làm:
  1. Với mỗi câu sub gốc (ocr_events.json) lấy vài mẫu 4 khung/giây, OCR 1 lần để biết vùng chữ, rồi lấy mặt nạ
     nét chữ (top-hat: nét sáng, mảnh) giao qua các mẫu: chữ đứng yên còn nền thì chuyển động -> mặt nạ ổn định,
     ôm sát nét chữ, không nháy giữa các khung.
  2. Quét toàn bộ khung hình: khung nào thực sự có chữ của câu đó thì vá (inpaint) đúng mặt nạ ấy.
     Khung không có chữ được giữ nguyên, nên không làm hỏng hình ở những đoạn không có sub.
"""
from __future__ import annotations

import json
import os
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .util import check_cancel, find_ffmpeg, log, progress, short_hash

VERSION = "9"
SAMPLE_FPS = 4
MIN_COVERAGE = 0.45     # tỉ lệ nét của mặt nạ phải sáng trong khung để coi là khung đó đang có chữ
_LAMA_SESS = None
_LAMA_LOCK = __import__("threading").Lock()


def _lama_model_path() -> Path:
    from .util import ROOT
    p = ROOT / "ai" / "models" / "lama_fp32.onnx"
    if p.is_file():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    log("clean", "Đang tải model LaMa ONNX (~208 MB, chỉ tải một lần) ...")
    from huggingface_hub import hf_hub_download
    hf_hub_download(repo_id="Carve/LaMa-ONNX", filename="lama_fp32.onnx", local_dir=str(p.parent))
    return p


def _lama_session():
    global _LAMA_SESS
    with _LAMA_LOCK:
        if _LAMA_SESS is not None:
            return _LAMA_SESS
        import sys
        import onnxruntime as ort
        # Thêm thư mục DLL CUDA/cuDNN/cuFFT trong .venv vào PATH để CUDAExecutionProvider nhận diện được trên Windows
        if sys.platform == "win32":
            nv_root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
            if nv_root.is_dir():
                bins = [str(d) for d in nv_root.glob("*/bin") if d.is_dir()]
                if bins:
                    os.environ["PATH"] = os.pathsep.join(bins) + os.pathsep + os.environ.get("PATH", "")
                    for d in bins:
                        try:
                            os.add_dll_directory(d)
                        except OSError:
                            pass
        if hasattr(ort, "preload_dlls"):
            try:
                ort.preload_dlls()
            except Exception:
                pass
        model = _lama_model_path()
        avail = ort.get_available_providers()
        provs = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider") if p in avail]
        if not provs:
            provs = ["CPUExecutionProvider"]
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.log_severity_level = 3
        _LAMA_SESS = ort.InferenceSession(str(model), sess_options=opts, providers=provs)
        used = _LAMA_SESS.get_providers()
        log("clean", f"Đã nạp LaMa ONNX ({used[0] if used else 'CPU'})")
        return _LAMA_SESS


def band_rect(meta: dict, box: list[float]) -> tuple[int, int, int, int]:
    """Toạ độ pixel chẵn của dải sub trên video gốc: (rộng, cao, x, y)."""
    W, H = int(meta["width"]), int(meta["height"])
    x, y, w, h = box
    cx, cy = int(W * x) // 2 * 2, int(H * y) // 2 * 2
    cw = min(max(16, int(W * w) // 2 * 2), (W - cx) // 2 * 2)
    ch = min(max(8, int(H * h) // 2 * 2), (H - cy) // 2 * 2)
    return cw, ch, cx, cy


def _kernel(k: int):
    import cv2

    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))


def stroke_mask(band, text_h: int, region=None):
    """Mặt nạ nét chữ: nét sáng trên nền (kể cả phụ đề 2 màu trắng + vàng/cam/xanh kiểu CapCut/Douyin);
    nếu gần như không có thì thử nét tối (chữ đen).
    """
    import cv2

    # Dùng kênh sáng nhất max(B,G,R) để chữ màu vàng/cam/đỏ/xanh đều nổi rõ như chữ trắng
    g = band.max(axis=2)
    sat = g.astype(np.int16) - band.min(axis=2).astype(np.int16)
    k = max(9, int(text_h * 0.55)) | 1
    se = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    tophat = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, se)
    bright = ((tophat > 40) & (g > 145)) | ((tophat > 32) & (g > 110) & (sat > 55))
    if region is not None:
        bright &= region > 0
    if bright.mean() < 0.004:
        g_gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
        blackhat = cv2.morphologyEx(g_gray, cv2.MORPH_BLACKHAT, se)
        dark = (blackhat > 60) & (g_gray < 90)
        return (dark if region is None else dark & (region > 0)).astype(np.uint8) * 255
    strong = bright & (tophat >= np.percentile(tophat[bright], 65))
    color1 = np.median(band[strong], axis=0)
    near = np.abs(band.astype(np.int16) - color1).max(axis=2) < 55
    # Hỗ trợ phụ đề highlight 2 màu trên cùng 1 dòng (xét trên toàn bộ `bright` để không sót chữ trên nền sáng có tophat thấp hơn)
    rem_bright = bright & ~near
    if rem_bright.sum() >= max(16, int(0.04 * bright.sum())):
        rem_strong = rem_bright & (tophat >= np.percentile(tophat[rem_bright], 50))
        color2 = np.median(band[rem_strong if rem_strong.any() else rem_bright], axis=0)
        near |= np.abs(band.astype(np.int16) - color2).max(axis=2) < 55
    # Luôn bắt chữ trắng chuẩn (R,G,B đều cao và cân bằng) nằm trong `bright`
    white_stroke = (band.min(axis=2) > 195) & ((band.max(axis=2).astype(np.int16) - band.min(axis=2).astype(np.int16)) < 40)
    near |= white_stroke
    # Nét sáng nằm sát viền đen (outline chữ) trong vùng OCR cũng giữ lại
    dark_edge = cv2.dilate((band.min(axis=2) < 90).astype(np.uint8), _kernel(5)) > 0
    near |= dark_edge
    return (bright & near).astype(np.uint8) * 255


def _text_regions(band) -> tuple[object, int]:
    """OCR 1 lần -> (ảnh vùng chữ 0/255, chiều cao chữ). Không đọc được chữ -> cả dải."""
    import cv2

    from .hardsub import _ocr_lines

    h, w = band.shape[:2]
    lines = _ocr_lines(np.ascontiguousarray(band), 0.5, min_cjk=1)
    if not lines:
        return np.full((h, w), 255, np.uint8), h // 2
    tx_h = int(np.median([(d["y1"] - d["y0"]) * h for d in lines]))
    pad = max(4, tx_h // 6)
    reg = np.zeros((h, w), np.uint8)
    for d in lines:
        cv2.rectangle(reg, (max(0, int(d["x0"] * w) - pad), max(0, int(d["y0"] * h) - pad)),
                      (min(w - 1, int(d["x1"] * w) + pad), min(h - 1, int(d["y1"] * h) + pad)), 255, -1)
    return reg, tx_h


def event_mask(samples: list) -> tuple[object, object, bool] | None:
    """Từ vài mẫu của 1 câu -> (lõi nét chữ, mặt nạ đã nới để vá viền chữ, is_dark)."""
    import cv2

    if not samples:
        return None
    mid = samples[len(samples) // 2]
    reg, tx_h = _text_regions(mid)
    single = stroke_mask(mid, tx_h, reg)
    core = single
    if len(samples) > 1:
        both = single.copy()
        for s in samples:
            both = cv2.bitwise_and(both, stroke_mask(s, tx_h, reg))
        # chữ có hiệu ứng / di chuyển thì phần giao quá ít -> dùng mặt nạ của mẫu giữa
        if both.sum() > 0.4 * single.sum():
            core = both
    if core.sum() == 0:
        return None
    is_dark = float(np.median(cv2.cvtColor(mid, cv2.COLOR_BGR2GRAY)[core > 0])) < 120
    # nới mặt nạ để gồm cả viền chữ: viền tối (đen/xám đậm) lẫn viền màu (đỏ, xanh, cam...) đứng yên sát nét chữ
    r, ring = max(3, tx_h // 10), max(6, int(tx_h * 0.25))
    near = cv2.dilate(core, _kernel(ring * 2 + 1)) > 0
    outline = near.copy()
    for s in samples:
        g_s = cv2.cvtColor(s, cv2.COLOR_BGR2GRAY)
        sat_s = s.max(axis=2).astype(np.int16) - s.min(axis=2).astype(np.int16)
        outline &= (g_s < 105) | (sat_s > 45)
    full = cv2.bitwise_or(cv2.dilate(core, _kernel(r * 2 + 1)), outline.astype(np.uint8) * 255)
    return core, cv2.dilate(full, _kernel(7)), is_dark


def inpaint_band(band, mask):
    """Vá vùng mask. Làm ở nửa độ phân giải cho nhanh, chỉ thay đúng các điểm trong mask (viền có feather)."""
    import cv2

    h, w = band.shape[:2]
    scale = 0.5 if w > 500 else 1.0
    small = cv2.resize(band, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else band
    ms = cv2.resize(mask, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST) if scale < 1 else mask
    fill = cv2.inpaint(small, ms, 4, cv2.INPAINT_TELEA)
    if scale < 1:
        fill = cv2.resize(fill, (w, h), interpolation=cv2.INTER_CUBIC)
    a = cv2.GaussianBlur(mask, (0, 0), 1.5).astype(np.float32)[..., None] / 255.0
    return (band * (1.0 - a) + fill * a).astype(np.uint8)


def inpaint_band_lama(band, mask):
    """Vá vùng mask bằng LaMa ONNX (512x512) — giữ nguyên tỉ lệ khung hình bằng đệm viền reflect (không kéo giãn 10:1)."""
    import cv2

    sess = _lama_session()
    h, w = band.shape[:2]
    rgb = cv2.cvtColor(band, cv2.COLOR_BGR2RGB)
    scale = min(1.0, 512.0 / max(w, h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    if scale < 1.0:
        rgb_s = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        msk_s = (cv2.resize(mask, (nw, nh), interpolation=cv2.INTER_NEAREST) > 127).astype(np.float32)
    else:
        rgb_s = rgb
        msk_s = (mask > 127).astype(np.float32)

    pad_r = 512 - nw
    pad_b = 512 - nh
    rgb_p = cv2.copyMakeBorder(rgb_s, 0, pad_b, 0, pad_r, cv2.BORDER_REFLECT_101)
    msk_p = cv2.copyMakeBorder(msk_s, 0, pad_b, 0, pad_r, cv2.BORDER_CONSTANT, value=0.0)

    inp_img = np.transpose(rgb_p.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]
    inp_msk = msk_p[None, None, ...]
    out = sess.run(None, {"image": inp_img, "mask": inp_msk})[0][0]
    out_hwc = np.transpose(out, (1, 2, 0))
    if out.max() <= 1.5:
        out_hwc = out_hwc * 255.0
    out_crop = np.clip(out_hwc[:nh, :nw], 0, 255).astype(np.uint8)
    out_bgr = cv2.cvtColor(out_crop, cv2.COLOR_RGB2BGR)
    fill = cv2.resize(out_bgr, (w, h), interpolation=cv2.INTER_CUBIC) if (nw != w or nh != h) else out_bgr
    a = cv2.GaussianBlur(mask, (0, 0), 1.5).astype(np.float32)[..., None] / 255.0
    return (band * (1.0 - a) + fill * a).astype(np.uint8)


def clean_frame(im, box: list[float]):
    """Xóa sub gốc trên 1 ảnh (dùng cho ảnh bìa)."""
    h, w = im.shape[:2]
    cw, ch, cx, cy = band_rect({"width": w, "height": h}, box)
    band = im[cy:cy + ch, cx:cx + cw].copy()
    res = event_mask([band])
    if res is None:
        return im
    out = im.copy()
    out[cy:cy + ch, cx:cx + cw] = inpaint_band(band, res[1])
    return out


def load_manual_cleans(job: Path) -> list[dict]:
    p = job / "manual_clean.json"
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_manual_cleans(job: Path, items: list[dict]) -> None:
    (job / "manual_clean.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def manual_cleans_hash(job: Path) -> str:
    items = load_manual_cleans(job)
    if not items:
        return ""
    return short_hash(json.dumps([[round(m["start"], 2), round(m["end"], 2), m["box"]] for m in items]))


def effective_clean_box(job: Path, box: list[float] | None) -> list[float] | None:
    """Mở rộng box xóa sub để bao phủ cả các vùng xóa thủ công nằm ngoài hardsub_box."""
    items = load_manual_cleans(job)
    if not items:
        return box
    boxes = [box] if box else []
    boxes.extend(m["box"] for m in items if isinstance(m.get("box"), list) and len(m["box"]) == 4)
    if not boxes:
        return box
    x0 = max(0.0, min(b[0] for b in boxes))
    y0 = max(0.0, min(b[1] for b in boxes))
    x1 = min(1.0, max(b[0] + b[2] for b in boxes))
    y1 = min(1.0, max(b[1] + b[3] for b in boxes))
    return [round(x0, 4), round(y0, 4), round(max(0.01, x1 - x0), 4), round(max(0.01, y1 - y0), 4)]


def _manual_mask_in_band(meta: dict, rect: tuple[int, int, int, int], mbox: list[float]):
    """Chuyển box chuẩn hóa [x, y, w, h] (toàn khung) sang mặt nạ nhị phân kích thước (ch, cw) trong dải sub."""
    W, H = int(meta["width"]), int(meta["height"])
    cw, ch, cx, cy = rect
    mx0 = max(0, int(round(mbox[0] * W)) - cx)
    my0 = max(0, int(round(mbox[1] * H)) - cy)
    mx1 = min(cw, int(round((mbox[0] + mbox[2]) * W)) - cx)
    my1 = min(ch, int(round((mbox[1] + mbox[3]) * H)) - cy)
    mask = np.zeros((ch, cw), dtype=np.uint8)
    if mx1 > mx0 and my1 > my0:
        mask[my0:my1, mx0:mx1] = 255
    return mask


def patch_clean_band(job: Path, meta: dict, box: list[float], item: dict, mode: str = "inpaint") -> bool:
    """Vá trực tiếp 1 vùng xóa thủ công lên clean_band.mp4 hiện có (chỉ xử lý các khung trong [start, end])."""
    out = job / "clean_band.mp4"
    if not out.is_file():
        return False
    rect = band_rect(meta, box)
    cw, ch, cx, cy = rect
    W, H = int(meta["width"]), int(meta["height"])
    mb = item["box"]
    # Nếu vùng khoanh thủ công vượt ra ngoài dải clean_band.mp4 hiện tại -> trả False để dựng lại dải mở rộng
    if int(mb[0] * W) < cx or int(mb[1] * H) < cy or int((mb[0] + mb[2]) * W) > cx + cw or int((mb[1] + mb[3]) * H) > cy + ch:
        return False
    m_mask = _manual_mask_in_band(meta, rect, mb)
    if not m_mask.any():
        return False

    ff, _ = find_ffmpeg()
    fps = _source_fps(job)
    size = cw * ch * 3
    use_lama = mode == "lama"
    paint_fn = inpaint_band_lama if use_lama else inpaint_band
    if use_lama:
        _lama_session()

    t_start = max(0.0, float(item["start"]) - 0.1)
    t_end = float(item["end"]) + 0.1
    tmp = job / "clean_band.patch.tmp.mp4"
    dec = subprocess.Popen(
        [ff, "-hide_banner", "-loglevel", "error", "-i", str(out), "-an", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    enc = subprocess.Popen(
        [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{cw}x{ch}",
         "-r", f"{fps:.5f}", "-i", "pipe:0", "-an", "-c:v", "libx264", "-crf", "15", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", str(tmp)],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    n, patched = 0, 0
    try:
        while True:
            buf = dec.stdout.read(size)
            if len(buf) < size:
                break
            t = n / fps
            n += 1
            if t_start <= t <= t_end:
                band = np.frombuffer(buf, np.uint8).reshape(ch, cw, 3).copy()
                enc.stdin.write(paint_fn(band, m_mask).tobytes())
                patched += 1
            else:
                enc.stdin.write(buf)
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg không ghi được clean_band.mp4")
        tmp.replace(out)
        mode_tag = "lama" if use_lama else "telea"
        box_round = [round(float(v), 4) for v in box]
        (job / "clean.meta.json").write_text(
            json.dumps({"box": box_round, "mode": mode_tag, "manual": manual_cleans_hash(job)}),
            encoding="utf-8",
        )
        log("clean", f"Đã xóa thủ công trực tiếp trên {patched} khung ({t_start:.1f}s–{t_end:.1f}s)")
        return patched > 0
    finally:
        dec.kill()
        dec.wait()
        if enc.poll() is None:
            enc.kill()
            enc.wait()
        tmp.unlink(missing_ok=True)


def _source_fps(job: Path) -> float:
    import cv2

    cap = cv2.VideoCapture(str(job / "source.mp4"))
    fps = cap.get(cv2.CAP_PROP_FPS) if cap.isOpened() else 0.0
    cap.release()
    return float(fps) if 1.0 <= fps <= 240.0 else 30.0


def _read_band_cmd(ff: str, job: Path, fps: float, rect: tuple[int, int, int, int]) -> list[str]:
    cw, ch, cx, cy = rect
    return [ff, "-hide_banner", "-loglevel", "error", "-i", str(job / "source.mp4"), "-an", "-vf",
            f"fps={fps:.5f},crop={cw}:{ch}:{cx}:{cy}", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]


def _build_masks(job: Path, ff: str, rect, events: list[dict], total_s: float) -> list:
    """Đọc dải sub 4 khung/giây -> mặt nạ từng câu (nén PNG để câu nhiều vẫn ít tốn RAM)."""
    import cv2

    cw, ch = rect[:2]
    size = cw * ch * 3
    masks: list = [None] * len(events)
    pool: list[list] = [[] for _ in events]
    proc = subprocess.Popen(_read_band_cmd(ff, job, SAMPLE_FPS, rect), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    i, ev = 0, 0

    def finish(k: int) -> None:
        res = event_mask(pool[k])
        pool[k] = []
        if res is not None:
            masks[k] = (cv2.imencode(".png", res[0])[1], cv2.imencode(".png", res[1])[1], bool(res[2]))

    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            t = i / SAMPLE_FPS
            i += 1
            if i % 20 == 0:
                check_cancel()
                progress("clean", 0.25 * min(1.0, t / max(1.0, total_s)))
            while ev < len(events) and t >= events[ev]["end"]:
                finish(ev)
                ev += 1
            if ev < len(events) and t >= events[ev]["start"] and len(pool[ev]) < 6:
                pool[ev].append(np.frombuffer(buf, np.uint8).reshape(ch, cw, 3).copy())
    finally:
        proc.kill()
        proc.wait()
    while ev < len(events):
        finish(ev)
        ev += 1
    return masks


def clean_video(job: Path, meta: dict, box: list[float], events: list[dict], mode: str = "inpaint",
                reuse_existing: bool = False) -> Path | None:
    """Tạo clean_band.mp4 (dải sub đã xóa chữ). Có cache. Không có câu sub nào -> None."""
    import cv2

    if not events:
        return None
    use_lama = mode == "lama"
    mode_tag = "lama" if use_lama else "telea"
    box_round = [round(v, 4) for v in box]
    manual_items = load_manual_cleans(job)
    m_hash = manual_cleans_hash(job)
    out, key_file, meta_file = job / "clean_band.mp4", job / "clean.key", job / "clean.meta.json"
    key = short_hash(VERSION, mode_tag, json.dumps(box_round),
                     json.dumps([[e["start"], e["end"]] for e in events]),
                     m_hash)
    if out.exists() and key_file.exists() and key_file.read_text() == key:
        log("clean", "Dùng lại dải sub đã xóa (cache)")
        return out
    if reuse_existing and out.exists():
        try:
            cm = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
        except Exception:
            cm = {}
        # Nếu người dùng không đổi vùng/chế độ/vùng xóa thủ công khi bấm Cập nhật video -> giữ nguyên bản xóa sub đã có
        if (not cm and not m_hash) or (cm.get("box") == box_round and cm.get("mode") == mode_tag and cm.get("manual", "") == m_hash):
            log("clean", "Dùng lại dải sub đã xóa (không thay đổi vùng/chế độ)")
            return out
    if use_lama:
        _lama_session()
    ff, _ = find_ffmpeg()
    rect = band_rect(meta, box)
    cw, ch = rect[:2]
    size = cw * ch * 3
    total_s = float(meta.get("duration") or 1)
    fps = _source_fps(job)
    log("clean", f"Xóa sub gốc ({'LaMa AI' if use_lama else 'Xóa sạch'}): {len(events)} câu, dải {cw}x{ch} ...")
    masks = _build_masks(job, ff, rect, events, total_s)
    ok_events = [(e, m) for e, m in zip(events, masks) if m is not None]
    if not ok_events:
        log("clean", "Không tách được nét chữ -> dùng cách làm mờ")
        return None

    tmp = job / "clean_band.tmp.mp4"
    enc = subprocess.Popen(
        [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{cw}x{ch}",
         "-r", f"{fps:.5f}", "-i", "pipe:0", "-an", "-c:v", "libx264", "-crf", "15", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", str(tmp)],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    dec = subprocess.Popen(_read_band_cmd(ff, job, fps, rect), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    decoded: dict[int, tuple] = {}

    def get_mask(k: int):
        if k not in decoded:
            if len(decoded) > 4:
                decoded.pop(next(iter(decoded)))
            core_png, full_png, is_dark = ok_events[k][1]
            decoded[k] = (cv2.imdecode(core_png, cv2.IMREAD_GRAYSCALE) > 0,
                          cv2.imdecode(full_png, cv2.IMREAD_GRAYSCALE),
                          bool(is_dark))
        return decoded[k]

    workers = 1 if use_lama else max(2, min(6, (os.cpu_count() or 4) - 2))
    paint_fn = inpaint_band_lama if use_lama else inpaint_band
    pending: deque = deque()
    n, first, n_fixed, total_frames = 0, 0, 0, max(1, int(total_s * fps))
    margin = 1.0 / SAMPLE_FPS + 0.05     # sub có thể bắt đầu/kết thúc lệch tối đa 1 mẫu so với OCR

    manual_masks = [
        (float(m["start"]) - 0.1, float(m["end"]) + 0.1, _manual_mask_in_band(meta, rect, m["box"]))
        for m in manual_items
    ]
    manual_masks = [(a, b, mm) for a, b, mm in manual_masks if mm.any()]

    def flush(limit: int) -> None:
        while len(pending) > limit:
            head = pending.popleft()
            data = head.result() if hasattr(head, "result") else head
            enc.stdin.write(data.tobytes())

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            while True:
                buf = dec.stdout.read(size)
                if len(buf) < size:
                    break
                t = n / fps
                n += 1
                if n % 30 == 0:
                    check_cancel()
                    progress("clean", 0.25 + 0.75 * min(1.0, n / total_frames))
                while first < len(ok_events) and ok_events[first][0]["end"] + margin < t:
                    first += 1
                band = np.frombuffer(buf, np.uint8).reshape(ch, cw, 3)
                best, best_cov = None, MIN_COVERAGE
                k = first
                g = None
                g_gray = None
                while k < len(ok_events) and ok_events[k][0]["start"] - margin <= t:
                    core, _, is_dark = get_mask(k)
                    if not core.any():
                        cov = 0.0
                    elif is_dark:
                        if g_gray is None:
                            g_gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
                        cov = float((g_gray[core] < 110).mean())
                    else:
                        if g is None:
                            g = band.max(axis=2)
                        cov = float((g[core] > 145).mean())
                    if cov >= best_cov:
                        best, best_cov = k, cov
                    k += 1
                extra_mask = None
                for ma, mb, mm in manual_masks:
                    if ma <= t <= mb:
                        extra_mask = mm if extra_mask is None else cv2.bitwise_or(extra_mask, mm)
                if best is None and extra_mask is None:
                    pending.append(band)
                else:
                    n_fixed += 1
                    use_mask = get_mask(best)[1] if best is not None else extra_mask
                    if best is not None and extra_mask is not None:
                        use_mask = cv2.bitwise_or(use_mask, extra_mask)
                    pending.append(ex.submit(paint_fn, band, use_mask))
                flush(workers * 2)
            flush(0)
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg không ghi được clean_band.mp4")
        tmp.replace(out)
        key_file.write_text(key)
        meta_file.write_text(json.dumps({"box": box_round, "mode": mode_tag, "manual": m_hash}), encoding="utf-8")
    finally:
        dec.kill()
        dec.wait()
        if enc.poll() is None:
            enc.kill()
            enc.wait()
        tmp.unlink(missing_ok=True)
    log("clean", f"Đã xóa sub gốc trên {n_fixed}/{n} khung hình")
    return out
