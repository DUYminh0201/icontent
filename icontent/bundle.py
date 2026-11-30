"""Gói đăng bài: gom mọi thứ cần để đăng một video vào một thư mục gọn gàng, gửi cho ai cũng hiểu.

  <tên video>_goi_dang/
    video.mp4            bản chính
    video_tiktok.mp4     các bản theo nền tảng, clip đã xuất
    anh_bia.jpg
    phu_de.srt
    thong_tin.txt        tiêu đề, mô tả, hashtag, số liệu kiểm định

Video dùng hard link khi được nên không tốn thêm dung lượng đĩa; pipeline luôn thay file bằng file mới (util.copy_replace)
nên gói đã tạo không bị đổi nội dung theo. Phụ đề và ảnh bìa được ghi đè tại chỗ nên phải chép thật.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
import re
import shutil
from pathlib import Path

from .util import safe_name


def _load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def _place(src: Path, dst: Path) -> None:
    dst.unlink(missing_ok=True)
    if src.suffix.lower() == ".mp4":
        try:
            os.link(src, dst)
            return
        except OSError:      # khác ổ đĩa, hoặc ổ không hỗ trợ
            pass
    shutil.copy2(src, dst)


def _info_text(meta: dict, context: dict, qc: dict) -> str:
    pub = context.get("publish") or {}
    tags = " ".join(h if str(h).startswith("#") else f"#{h}" for h in pub.get("hashtags") or [])
    parts = []
    if pub.get("title"):
        parts.append(f"TIÊU ĐỀ\n{pub['title']}")
    else:
        parts.append(f"TIÊU ĐỀ GỐC\n{meta.get('title') or ''}\n(Chưa có tiêu đề tiếng Việt. Kết nối AI trong Cài đặt rồi dịch lại để có gợi ý.)")
    if pub.get("caption"):
        parts.append(f"MÔ TẢ\n{pub['caption']}")
    if tags:
        parts.append(f"HASHTAG\n{tags}")
    facts = [f"Độ dài: {float(meta.get('duration') or 0):.0f} giây (video gốc)"]
    if qc.get("score") is not None:
        facts.append(f"Điểm kiểm định: {qc['score']}/100")
        stats = qc.get("stats") or {}
        if stats.get("lufs") is not None:
            facts.append(f"Độ to: {stats['lufs']:.1f} LUFS, đỉnh {stats.get('peak') or 0:.1f} dB".replace(".", ","))
        need = [c["title"] for c in qc.get("checks") or [] if c.get("level") in ("bad", "warn")]
        if need:
            facts.append("Nên xem lại: " + "; ".join(need))
    if meta.get("url"):
        facts.append(f"Nguồn: {meta['url']}")
    parts.append("THÔNG TIN\n" + "\n".join(facts))
    return "\n\n".join(parts) + "\n"


def _bundle_folder(parent: Path, stem: str, order_num: int | None = None) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    prefix = f"#{order_num} - " if isinstance(order_num, int) and order_num >= 1 else ""
    base = f"{prefix}{stem} - {stamp}"
    folder = parent / base
    idx = 1
    while folder.exists():
        folder = parent / f"{base}_{idx}"
        idx += 1
    return folder


def _resolve_order_num(job: Path, opts: dict) -> int:
    raw = opts.get("order_num")
    if isinstance(raw, (int, float, str)) and str(raw).strip().isdigit() and int(raw) >= 1:
        return int(raw)
    work = job.parent
    pid = str(opts.get("project_id") or "").strip()
    siblings: list[tuple[float, str, Path, dict]] = []
    if work.is_dir():
        for d in work.iterdir():
            if not d.is_dir() or d.name.startswith(".") or d.name == "projects" or not (d / "meta.json").exists():
                continue
            d_opts = _load(d / "options.json")
            if str(d_opts.get("project_id") or "").strip() == pid:
                siblings.append(((d / "meta.json").stat().st_mtime, d.name, d, d_opts))
    siblings.sort(key=lambda x: (x[0], x[1]))
    used = {
        int(x[3]["order_num"])
        for x in siblings
        if isinstance(x[3].get("order_num"), (int, float, str)) and str(x[3].get("order_num")).strip().isdigit() and int(x[3]["order_num"]) >= 1
    }
    nxt = 1
    chosen = 1
    for _, _, d, d_opts in siblings:
        ro = d_opts.get("order_num")
        if isinstance(ro, (int, float, str)) and str(ro).strip().isdigit() and int(ro) >= 1:
            val = int(ro)
        else:
            while nxt in used:
                nxt += 1
            val = nxt
            used.add(val)
            nxt += 1
            d_opts["order_num"] = val
            try:
                (d / "options.json").write_text(json.dumps(d_opts, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        if d.name == job.name:
            chosen = val
    return chosen


def _clean_title(job: Path, video: Path, context: dict) -> str:
    pub_title = ((context.get("publish") or {}).get("title") or "").strip()
    if not pub_title:
        try:
            from . import thumbs as thumbs_mod
            pub_title = (thumbs_mod.job_text(job)[0] or "").strip()
        except Exception:
            pub_title = ""
    if not pub_title:
        meta = _load(job / "meta.json")
        pub_title = str(meta.get("title") or video.stem).strip()
    # Bỏ tiền tố kiểu douyin_proj_1794804279_228e08_p_ nếu lấy từ tên file xuất
    pub_title = re.sub(
        r"^(?:douyin|youtube|tiktok|bilibili|kuaishou|xiaohongshu|weibo|xigua|toutiao|web)_(?:proj_\d+_[a-f0-9]+_[a-z0-9]+_|[A-Za-z0-9_-]{6,20}_)",
        "",
        pub_title,
        flags=re.I,
    )
    return safe_name(pub_title or video.stem, 70)


def make(job: Path) -> dict:
    """-> {folder, files}. Mỗi lần tạo gói sẽ tạo thư mục mới theo thời gian bấm tạo."""
    output = _load(job / "output.json")
    video = Path(output["video"]) if output.get("video") else None
    if not video or not video.exists():
        raise FileNotFoundError("Chưa có video đã xuất. Hãy bấm Cập nhật video trước.")
    context = _load(job / "context.json")
    opts = _load(job / "options.json")
    order_num = _resolve_order_num(job, opts)
    stem = _clean_title(job, video, context)
    folder = _bundle_folder(video.parent, stem, order_num=order_num)
    folder.mkdir(parents=True, exist_ok=True)
    # gói mới thay hẳn gói cũ: không để sót bản của lần trước. Chỉ đụng tới file do chính nó tạo ra. Đổi tên trước, có file đang được mở thì trả
    # lại nguyên trạng rồi báo, không để gói cũ bị xóa dở
    moved: list[tuple[Path, Path]] = []
    try:
        for old in list(folder.glob("video*.*")) + list(folder.glob("anh_bia*.jpg")) + [folder / x for x in ("phu_de.srt", "thong_tin.txt")]:
            if old.exists():
                tmp = old.with_name(old.name + ".cu")
                os.replace(old, tmp)
                moved.append((tmp, old))
    except OSError:
        for tmp, old in moved:
            os.replace(tmp, old)
        raise
    files: list[str] = []

    def add(src: Path, name: str) -> None:
        _place(src, folder / name)
        files.append(name)

    add(video, "video.mp4")
    for x in output.get("extra") or []:
        p = Path(x)
        if p.exists():
            tail = p.stem[len(video.stem):].lstrip("_") if p.stem.startswith(video.stem) else p.stem
            add(p, f"video_{tail}{p.suffix}")
    from .editor import latest_edited
    edited = latest_edited(job)
    if edited:      # bản mới nhất gửi về từ trình dựng
        add(edited, f"video_da_dung{edited.suffix}")
    cover_meta = _load(job / "cover.json")
    cover_items = [c for c in (cover_meta.get("covers") or []) if isinstance(c, dict) and c.get("file") and (job / str(c["file"])).exists()]
    if len(cover_items) > 1:
        for c in cover_items:
            asp = str(c.get("aspect") or "").replace(":", "x")
            out_name = f"anh_bia_{asp}.jpg" if asp else f"anh_bia_{Path(str(c['file'])).stem}.jpg"
            add(job / str(c["file"]), out_name)
        if cover_meta.get("edited") and (job / "cover.jpg").exists():
            add(job / "cover.jpg", "anh_bia_da_sua.jpg")
    elif (job / "cover.jpg").exists():
        add(job / "cover.jpg", "anh_bia.jpg")
    elif cover_items:
        add(job / str(cover_items[0]["file"]), "anh_bia.jpg")
    if (job / "final.srt").exists():
        add(job / "final.srt", "phu_de.srt")
    from .qc import cached
    qc = cached(job) or {}
    text = _info_text(_load(job / "meta.json"), _load(job / "context.json"), qc if qc.get("fresh") else {})      # số của bản dựng cũ thì không ghi
    (folder / "thong_tin.txt").write_text(text, encoding="utf-8")
    files.append("thong_tin.txt")
    for tmp, _ in moved:
        tmp.unlink(missing_ok=True)
    return {"folder": str(folder.resolve()), "files": files}
