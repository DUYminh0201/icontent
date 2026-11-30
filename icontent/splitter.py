"""Tích hợp tải YouTube, cắt video thông minh (Fixed / AI Smart Semantic Splitting) & luồng lưu trữ cục bộ khép kín.

Kiến trúc thư mục dự án (Zero-Upload Local Pipeline):
  ./workspace/projects/{project_id}/
    ├── raw/
    │   ├── source.mp4          (Tự động xóa bởi StorageCleanupWorker ngay sau khi cắt xong)
    │   └── meta.json
    ├── chunks/
    │   ├── part_001.mp4
    │   ├── part_002.mp4
    │   └── ...
    ├── output/
    │   ├── dubbed_part_001.mp4
    │   ├── dubbed_part_002.mp4
    │   └── ...
    └── project.json
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Callable

from .config import with_overrides
from .download import (
    VIDEO_EXT,
    _extract,
    _make_hook,
    _short_err,
    _sleep,
    _to_mp4,
    _ytdlp_opts,
    download_douyin_snaptik,
    is_youtube_shorts,
    normalize_url,
    platform_of,
    SERVER_BUSY,
)
from .util import check_cancel, emit, ffmpeg, log, probe, progress, safe_name, short_hash, stage


SPLIT_SCHEMA = {
    "type": "object",
    "properties": {
        "cut_timestamp": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["cut_timestamp", "reason"],
    "additionalProperties": False,
}

SENTENCE_END_RE = re.compile(r"[.!?。！？…]+[\"'”’)\]]*\s*$")


def normalize_split_config(raw: dict | None, cfg=None) -> dict:
    """Chuẩn hóa cấu hình cắt video: mode (NONE | FIXED | AI_SMART), target_minutes, tolerance_minutes."""
    base = {"mode": "NONE", "target_minutes": 10.0, "tolerance_minutes": 1.5}
    if cfg is not None and hasattr(cfg, "split"):
        s = cfg.split
        base["mode"] = str(getattr(s, "mode", "NONE") or "NONE").upper()
        base["target_minutes"] = float(getattr(s, "target_minutes", 10.0) or 10.0)
        base["tolerance_minutes"] = float(getattr(s, "tolerance_minutes", 1.5) or 1.5)
    if isinstance(raw, dict):
        if raw.get("mode") is not None:
            base["mode"] = str(raw["mode"]).strip().upper()
        if raw.get("target_minutes") is not None:
            try:
                base["target_minutes"] = max(0.5, float(raw["target_minutes"]))
            except (TypeError, ValueError):
                pass
        if raw.get("tolerance_minutes") is not None:
            try:
                base["tolerance_minutes"] = max(0.25, min(5.0, float(raw["tolerance_minutes"])))
            except (TypeError, ValueError):
                pass
    if base["mode"] not in ("NONE", "FIXED", "AI_SMART"):
        base["mode"] = "NONE"
    return base


class YouTubeDownloaderService:
    """Service chuyên trách tải video YouTube (Video thường & Shorts) và các nền tảng khác về thư mục raw/ của Project."""

    @staticmethod
    def download(src: str, project_dir: Path, cfg, force: bool = False) -> tuple[Path, dict]:
        stage("download")
        progress("download", 0.0)
        raw_dir = project_dir / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        raw_video = raw_dir / "source.mp4"
        meta_file = raw_dir / "meta.json"

        # Nếu là đường dẫn file local hoặc thư mục job có sẵn
        p = Path(src.strip().strip('"'))
        if p.is_dir() and (p / "meta.json").exists():
            meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
            if not (force and str(meta.get("source", "")).startswith("http")):
                if (p / "source.mp4").exists() and not raw_video.exists():
                    shutil.copy2(p / "source.mp4", raw_video)
                info = probe(raw_video) if raw_video.exists() else {}
                meta.update({k: info[k] for k in ("duration", "width", "height", "has_audio") if k in info})
                meta.setdefault("is_shorts", is_youtube_shorts(str(meta.get("source", "")), meta))
                meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
                progress("download", 1.0)
                return raw_video, meta
            src = str(meta["source"])
        elif p.is_file() and p.suffix.lower() in VIDEO_EXT:
            log("download", f"Dùng file cục bộ: {p}")
            emit("note", msg="Đang nạp video từ máy (100%)")
            _to_mp4(p, raw_video)
            info = probe(raw_video)
            meta = {
                "source": str(p.resolve()),
                "platform": "local",
                "id": p.stem,
                "title": p.stem,
                "description": "",
                "uploader": "",
                "is_shorts": False,
                "duration": info["duration"],
                "width": info["width"],
                "height": info["height"],
                "has_audio": info["has_audio"],
            }
            meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            progress("download", 1.0)
            return raw_video, meta

        url = normalize_url(src)
        plat = platform_of(url)
        label = "YouTube" if plat == "youtube" else (plat.capitalize() if plat != "web" else "Web")
        emit("note", msg=f"Đang tải từ {label} (0%)")

        if force and raw_video.exists():
            raw_video.unlink(missing_ok=True)

        info: dict | None = None
        if plat == "douyin":
            try:
                info = download_douyin_snaptik(url, raw_video, raw_text=src, proxy=cfg.download.proxy or "")
            except Exception as dy_err:
                log("download", f"SnapTik Douyin API lỗi ({dy_err}), chuyển sang thử yt-dlp...")
                info = None

        if info is None:
            import yt_dlp
            from yt_dlp.utils import DownloadError

            opts = _ytdlp_opts(cfg, plat)
            info = _extract(yt_dlp, DownloadError, url, plat, opts)
            vid = str(info.get("id") or short_hash(url))

            if not raw_video.exists():
                log("download", f"[{plat}] {info.get('title', '')[:70]} ({info.get('duration') or '?'}s) -> {raw_video}")
                opts["outtmpl"] = str(raw_dir / "dl.%(ext)s")
                for attempt in range(3):
                    try:
                        with yt_dlp.YoutubeDL(opts) as ydl:
                            ydl.process_ie_result(info, download=True)
                        break
                    except DownloadError as e:
                        if plat == "youtube" and attempt == 0 and not opts.get("cookiefile"):
                            opts.setdefault("extractor_args", {})["youtube"] = {"player_client": ["ios", "web"]}
                            for f in raw_dir.glob("dl.*"):
                                f.unlink(missing_ok=True)
                            info = _extract(yt_dlp, DownloadError, url, plat, opts)
                            continue
                        if attempt == 2 or not SERVER_BUSY.search(str(e)):
                            raise
                        wait = 20 * (attempt + 1)
                        log("download", f"Máy chủ {plat} báo bận ({_short_err(e)}), chờ {wait} giây rồi thử lại ...")
                        _sleep(wait)
                        for f in raw_dir.glob("dl.*"):
                            f.unlink(missing_ok=True)
                        info = _extract(yt_dlp, DownloadError, url, plat, opts)

                got = sorted((f for f in raw_dir.glob("dl.*") if f.suffix.lower() in VIDEO_EXT), key=lambda f: f.stat().st_size)
                if not got:
                    raise RuntimeError("yt-dlp chạy xong nhưng không thấy file video")
                _to_mp4(got[-1], raw_video)
                for f in raw_dir.glob("dl.*"):
                    f.unlink(missing_ok=True)
        else:
            vid = str(info.get("id") or short_hash(url))

        pinfo = probe(raw_video)
        shorts = is_youtube_shorts(url, {**info, **pinfo}) if plat == "youtube" else False
        meta = {
            "source": url,
            "platform": plat,
            "id": vid,
            "title": info.get("title") or vid,
            "description": (info.get("description") or "")[:1000],
            "uploader": info.get("uploader") or "",
            "is_shorts": shorts,
            "duration": pinfo["duration"],
            "width": pinfo["width"],
            "height": pinfo["height"],
            "has_audio": pinfo["has_audio"],
        }
        meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        emit("note", msg=f"Đang tải từ {label} (100%)")
        progress("download", 1.0)
        return raw_video, meta


class StorageCleanupWorker:
    """Tự động dọn dẹp file video thô (raw/source.mp4) ngay sau khi bước cắt hoàn tất để giải phóng ổ cứng."""

    @staticmethod
    def cleanup_raw(project_dir: Path) -> bool:
        raw_dir = project_dir / "raw"
        removed = False
        for fname in ("source.mp4", "raw_audio.wav"):
            f = raw_dir / fname
            if f.exists():
                try:
                    size_mb = f.stat().st_size / (1024 * 1024)
                    f.unlink(missing_ok=True)
                    log("split", f"Đã xóa file tạm {f.name} ({size_mb:.1f} MB) để giải phóng dung lượng.")
                    removed = True
                except OSError as e:
                    log("split", f"Không thể xóa {f}: {e}")
        return removed


class VideoSplitterService:
    """Service tiền xử lý & cắt nhỏ video dài theo 2 chế độ:
    - FIXED: Cắt theo thời lượng cố định bằng FFmpeg Stream Copy (-c copy).
    - AI_SMART: Nhận diện thoại lấy timestamps, lọc cửa sổ [T - tolerance, T + tolerance] và gọi LLM chọn điểm ngắt câu trọn ý.
    """

    @staticmethod
    def should_split(meta: dict, split_cfg: dict) -> bool:
        mode = (split_cfg.get("mode") or "NONE").upper()
        if mode == "NONE":
            return False
        if meta.get("is_shorts"):
            log("split", "Video là YouTube Shorts -> Bỏ qua bước cắt.")
            return False
        duration = float(meta.get("duration") or 0.0)
        target_sec = float(split_cfg.get("target_minutes") or 10.0) * 60.0
        if duration <= 0 or duration <= target_sec:
            log("split", f"Thời lượng video ({duration:.1f}s) <= mốc cắt ({target_sec:.1f}s) -> Bỏ qua bước cắt.")
            return False
        return True

    @classmethod
    def split(cls, raw_video: Path, chunks_dir: Path, meta: dict, split_cfg: dict, cfg) -> list[dict]:
        chunks_dir.mkdir(parents=True, exist_ok=True)
        for old in chunks_dir.glob("part_*.mp4"):
            old.unlink(missing_ok=True)

        duration = float(meta.get("duration") or probe(raw_video)["duration"])
        if not cls.should_split(meta, split_cfg):
            dst = chunks_dir / "part_001.mp4"
            shutil.move(str(raw_video), str(dst))
            return [{
                "index": 1,
                "name": "part_001.mp4",
                "path": dst,
                "start": 0.0,
                "end": round(duration, 2),
                "duration": round(duration, 2),
                "reason": "Giữ nguyên video gốc (không cắt)",
                "segments": None,
            }]

        mode = (split_cfg.get("mode") or "FIXED").upper()
        target_sec = max(30.0, float(split_cfg.get("target_minutes") or 10.0) * 60.0)
        tolerance_sec = max(15.0, float(split_cfg.get("tolerance_minutes") or 1.5) * 60.0)

        stage("split")
        progress("split", 0.05)
        if mode == "AI_SMART":
            emit("note", msg="AI đang phân tích & cắt video")
            return cls.split_ai_smart(raw_video, chunks_dir, duration, target_sec, tolerance_sec, cfg)
        else:
            emit("note", msg="Đang cắt video theo thời lượng cố định")
            return cls.split_fixed(raw_video, chunks_dir, duration, target_sec)

    @classmethod
    def split_fixed(cls, raw_video: Path, chunks_dir: Path, duration: float, target_sec: float) -> list[dict]:
        """Chế độ A: Cắt theo thời lượng cố định bằng FFmpeg Stream Copy (-c copy)."""
        log("split", f"Cắt cố định mỗi {target_sec / 60:.1f} phút cho video dài {duration:.1f}s ...")
        points: list[tuple[float, float]] = []
        cursor = 0.0
        while cursor < duration:
            nxt = cursor + target_sec
            # Nếu phần dư cuối rất ngắn (< 15s), gộp luôn vào phần hiện tại để tránh tạo mẩu vụn
            if duration - nxt < 15.0:
                nxt = duration
            points.append((round(cursor, 2), round(min(nxt, duration), 2)))
            cursor = nxt

        chunks: list[dict] = []
        total = len(points)
        for idx, (st, en) in enumerate(points, 1):
            check_cancel()
            out_name = f"part_{idx:03d}.mp4"
            out_path = chunks_dir / out_name
            cls._cut_stream_copy(raw_video, out_path, st, en, is_last=(idx == total))
            pinfo = probe(out_path)
            chunks.append({
                "index": idx,
                "name": out_name,
                "path": out_path,
                "start": st,
                "end": en,
                "duration": round(float(pinfo.get("duration") or (en - st)), 2),
                "reason": f"Cắt cố định ({int(round(target_sec / 60))} phút/phần)",
                "segments": None,
            })
            progress("split", idx / total)
        log("split", f"Đã cắt xong {len(chunks)} phần (chế độ FIXED).")
        return chunks

    @classmethod
    def split_ai_smart(
        cls,
        raw_video: Path,
        chunks_dir: Path,
        duration: float,
        target_sec: float,
        tolerance_sec: float,
        cfg,
    ) -> list[dict]:
        """Chế độ B: AI tự động cắt theo nội dung (Smart Semantic Splitting)."""
        log(
            "split",
            f"AI Smart Split: thời lượng chuẩn {target_sec / 60:.1f}p ± {tolerance_sec / 60:.1f}p (tổng {duration:.1f}s)",
        )
        emit("note", msg="AI đang phân tích & cắt video")
        # Bước 1: Trích xuất âm thanh & nhận diện thoại (ASR) để lấy danh sách câu kèm timestamps
        raw_audio = raw_video.parent / "raw_audio.wav"
        ffmpeg(["-i", raw_video, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", raw_audio])
        progress("split", 0.2)

        from .asr import resegment, transcribe_words

        emit("note", msg="AI đang phân tích & cắt video (Nhận diện câu thoại...)")
        words = transcribe_words(raw_audio, cfg.asr)
        raw_audio.unlink(missing_ok=True)
        seg_objs = resegment(words, cfg.asr) if words else []
        segs = [{"id": s.id, "start": float(s.start), "end": float(s.end), "text": s.text} for s in seg_objs]
        progress("split", 0.55)

        if not segs:
            log("split", "Video không có thoại nhận diện được -> Chuyển sang cắt cố định theo thời lượng.")
            return cls.split_fixed(raw_video, chunks_dir, duration, target_sec)

        # Bước 2 & 3: Lọc theo khung thời gian [T - tolerance, T + tolerance] và gọi LLM quyết định điểm cắt
        cut_plan: list[dict] = []
        cursor = 0.0
        part_no = 1
        while duration - cursor > target_sec:
            check_cancel()
            # Nếu phần còn lại nằm gọn trong ngưỡng (target + tolerance * 0.5), giữ làm phần cuối luôn
            if duration - cursor <= target_sec + min(tolerance_sec * 0.5, 45.0):
                break

            target_t = cursor + target_sec
            win_min = max(cursor + 30.0, target_t - tolerance_sec)
            win_max = min(duration - 15.0, target_t + tolerance_sec)

            # Lọc các câu thoại nằm trong khoảng [win_min, win_max]
            candidates = [
                s for s in segs
                if win_min <= float(s["end"]) <= win_max
            ]
            # Nếu không có câu nào kết thúc đúng trong cửa sổ (ví dụ đoạn nhạc dạo dài), mở rộng tìm câu gần target_t nhất
            if not candidates:
                candidates = [
                    s for s in segs
                    if cursor + 20.0 < float(s["end"]) < duration - 10.0
                ]
                candidates.sort(key=lambda s: abs(float(s["end"]) - target_t))
                candidates = candidates[:12]
                candidates.sort(key=lambda s: float(s["end"]))

            emit("note", msg=f"AI đang phân tích & cắt video (Chọn điểm ngắt phần {part_no}...)")
            cut_ts, reason = cls._decide_semantic_cut(candidates, segs, target_t, win_min, win_max, cfg)
            cut_ts = round(max(cursor + 20.0, min(duration - 10.0, cut_ts)), 2)

            cut_plan.append({
                "start": round(cursor, 2),
                "end": cut_ts,
                "reason": reason,
            })
            log("split", f"Phần {part_no}: [{cursor:.2f}s -> {cut_ts:.2f}s] ({(cut_ts - cursor)/60:.1f}p) | Lý do: {reason}")
            cursor = cut_ts
            part_no += 1

        # Phần cuối cùng từ cursor đến hết video
        cut_plan.append({
            "start": round(cursor, 2),
            "end": round(duration, 2),
            "reason": "Phần kết thúc video",
        })

        # Bước 4: Thực thi cắt vật lý từng phân đoạn và trích xuất sẵn transcript con cho từng phần để không phải ASR lại
        chunks: list[dict] = []
        total = len(cut_plan)
        for idx, item in enumerate(cut_plan, 1):
            check_cancel()
            st, en = item["start"], item["end"]
            out_name = f"part_{idx:03d}.mp4"
            out_path = chunks_dir / out_name
            emit("note", msg=f"AI đang phân tích & cắt video (Cắt file {idx}/{total}...)")
            cls._cut_stream_copy(raw_video, out_path, st, en, is_last=(idx == total))
            pinfo = probe(out_path)
            actual_dur_f = float(pinfo.get("duration") or (en - st))
            actual_dur = round(actual_dur_f, 2)

            # Dịch chuyển mốc thời gian từng từ về gốc 0 thực tế của phân đoạn (tính cả độ lệch keyframe -ss)
            part_words = cls._shift_words_for_cut(words, st, en, actual_dur_f)
            if part_words:
                words_cache = chunks_dir / f"part_{idx:03d}.words.json"
                words_cache.write_text(
                    json.dumps(part_words, ensure_ascii=False),
                    encoding="utf-8",
                )

            chunks.append({
                "index": idx,
                "name": out_name,
                "path": out_path,
                "start": st,
                "end": en,
                "duration": actual_dur,
                "reason": item["reason"],
                "words": part_words if part_words else None,
            })
            progress("split", 0.55 + 0.45 * (idx / total))

        log("split", f"Đã cắt thông minh xong {len(chunks)} phần (chế độ AI_SMART).")
        return chunks

    @classmethod
    def _decide_semantic_cut(
        cls,
        candidates: list[dict],
        all_segs: list[dict],
        target_t: float,
        win_min: float,
        win_max: float,
        cfg,
    ) -> tuple[float, str]:
        """Gọi LLM với JSON schema {"cut_timestamp": float, "reason": string} để chọn điểm kết thúc câu trọn ý nhất.
        Nếu chế độ dịch offline hoặc không có API key, dùng thuật toán chấm điểm ngữ nghĩa + khoảng nghỉ tự nhiên."""
        if not candidates:
            return round(target_t, 2), "Cắt tại mốc thời lượng chuẩn (không có câu thoại trong vùng đệm)"

        # Tính khoảng nghỉ (pause) sau mỗi câu để cung cấp thêm tín hiệu ngữ cảnh
        end_to_gap: dict[float, float] = {}
        for i, s in enumerate(all_segs):
            en = round(float(s["end"]), 2)
            if i + 1 < len(all_segs):
                gap = max(0.0, round(float(all_segs[i + 1]["start"]) - float(s["end"]), 2))
            else:
                gap = 1.0
            end_to_gap[en] = gap

        payload = [
            {
                "start": round(float(s["start"]), 2),
                "end": round(float(s["end"]), 2),
                "pause_after_sec": end_to_gap.get(round(float(s["end"]), 2), 0.0),
                "text": str(s.get("text") or "").strip(),
            }
            for s in candidates
        ]

        # Thử gọi LLM nếu có cấu hình dịch LLM và có API key
        tcfg = getattr(cfg, "translate", None)
        if tcfg and str(getattr(tcfg, "provider", "")).lower() not in ("offline", "google", "none"):
            try:
                from .keys import translator_ready
                from .pipeline import _ensure_translator
                from .translate import make_translator

                eff_tcfg = _ensure_translator(cfg).translate
                if str(getattr(eff_tcfg, "provider", "")).lower() in ("claude", "openai") and translator_ready(eff_tcfg):
                    tr = make_translator(eff_tcfg)
                    sys_prompt = (
                        "Bạn là chuyên gia biên tập video và phân tích ngữ nghĩa kịch bản. "
                        "Nhiệm vụ của bạn là tìm thời điểm kết thúc câu (end) thích hợp nhất trong danh sách các câu thoại "
                        f"để cắt video (mốc lý tưởng là khoảng {target_t:.1f}s, trong vùng [{win_min:.1f}s, {win_max:.1f}s]).\n"
                        "Nguyên tắc bắt buộc:\n"
                        "1. Chọn đúng giá trị `end` của một câu hoàn chỉnh, kết thúc trọn vẹn một ý hoặc chuyển đoạn.\n"
                        "2. TUYỆT ĐỐI KHÔNG cắt ngang câu đang nói dở.\n"
                        "3. Ưu tiên câu có dấu chấm kết câu rõ ràng và có khoảng nghỉ (pause_after_sec) tự nhiên phía sau.\n"
                        "4. Trả về JSON đúng định dạng: {\"cut_timestamp\": <float>, \"reason\": \"<lý do ngắn gọn bằng tiếng Việt>\"}."
                    )
                    user_prompt = json.dumps(
                        {
                            "target_timestamp": round(target_t, 2),
                            "window": [round(win_min, 2), round(win_max, 2)],
                            "segments": payload,
                        },
                        ensure_ascii=False,
                    )
                    res = tr.json_call(sys_prompt, user_prompt, SPLIT_SCHEMA, max_tokens=512)
                    cut_ts = float(res.get("cut_timestamp") or 0.0)
                    reason = str(res.get("reason") or "").strip() or "AI chọn điểm kết thúc câu trọn ý"
                    if win_min - 5.0 <= cut_ts <= win_max + 5.0:
                        # Khớp về đúng timestamp `end` của câu gần nhất để không cắt lẹm vào câu sau
                        best_cand = min(payload, key=lambda c: abs(c["end"] - cut_ts))
                        if abs(best_cand["end"] - cut_ts) <= 2.5:
                            cut_ts = best_cand["end"]
                        return round(cut_ts, 2), reason
            except Exception as e:
                log("split", f"LLM semantic cut fallback sang phân tích câu & khoảng nghỉ ({e})")

        # Thuật toán Fallback thông minh: Chấm điểm câu hoàn chỉnh + khoảng nghỉ sau câu + độ gần với target_t
        def _score(c: dict) -> float:
            txt = c["text"]
            has_punct = 1.0 if SENTENCE_END_RE.search(txt) else 0.0
            gap = min(2.5, float(c.get("pause_after_sec") or 0.0))
            dist_penalty = abs(float(c["end"]) - target_t) / max(1.0, (win_max - win_min))
            return (has_punct * 2.0) + (gap * 1.5) - (dist_penalty * 1.2)

        best = max(payload, key=_score)
        reason = (
            f"Ngắt sau câu hoàn chỉnh (nghỉ {best['pause_after_sec']:.2f}s): "
            f"“{best['text'][-45:]}”"
        )
        return round(float(best["end"]), 2), reason

    @staticmethod
    def _shift_words_for_cut(words: list, start: float, end: float, actual_dur: float) -> list:
        """Dịch chuyển mốc thời gian words về gốc 0 thực tế của file đã cắt (bù sai số keyframe -ss)."""
        planned_dur = max(0.0, end - start)
        snap_offset = max(0.0, actual_dur - planned_dur)
        real_start = max(0.0, start - snap_offset)
        part_words = []
        for w in words:
            wa, wb, wtxt = float(w[0]), float(w[1]), w[2]
            wbrk = w[3] if len(w) > 3 else 0
            if wb <= real_start + 0.05 or wa >= end - 0.05:
                continue
            na = max(0.0, round(wa - real_start, 3))
            nb = min(round(actual_dur, 3), round(wb - real_start, 3))
            if nb > na + 0.02:
                part_words.append([na, nb, wtxt, wbrk])
        return part_words

    @staticmethod
    def _cut_stream_copy(src: Path, dst: Path, start: float, end: float, is_last: bool = False) -> None:
        """Cắt video siêu tốc bằng FFmpeg Stream Copy (-c copy) tại keyframe."""
        args = ["-ss", f"{start:.3f}"]
        if not is_last:
            args += ["-to", f"{end:.3f}"]
        args += [
            "-i", src,
            "-map", "0:v:0",
            "-map", "0:a:0?",
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            dst,
        ]
        ffmpeg(args)


def project_dir_of(work_dir: str | Path, project_id: str) -> Path:
    return Path(work_dir) / "projects" / safe_name(project_id, 80)


def load_project(work_dir: str | Path, project_id: str) -> dict | None:
    pdir = project_dir_of(work_dir, project_id)
    pfile = pdir / "project.json"
    if not pfile.is_file():
        return None
    try:
        return json.loads(pfile.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_project(pdir: Path, data: dict) -> None:
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_pipeline(
    src: str,
    cfg,
    overrides: dict | None = None,
    split_config: dict | None = None,
    project_id: str | None = None,
    from_stage: str | None = None,
    force: bool = False,
    on_update: Callable[[dict], None] | None = None,
) -> dict:
    """Thực thi luồng khép kín (End-to-End Zero-Upload Local Pipeline):
    1. Tải video nguồn về ./workspace/projects/{project_id}/raw/source.mp4
    2. Tiền xử lý & cắt nhỏ (NONE / FIXED / AI_SMART) vào ./workspace/projects/{project_id}/chunks/part_XXX.mp4
    3. Xóa file gốc raw/source.mp4 bằng StorageCleanupWorker
    4. Tự động đẩy từng phần vào pipeline dịch & lồng tiếng
    5. Lưu thành phẩm tại ./workspace/projects/{project_id}/output/dubbed_part_XXX.mp4
    """
    from .pipeline import run_job

    eff_cfg = with_overrides(cfg, overrides) if overrides else cfg
    raw_split = split_config or (overrides or {}).get("split")
    split_cfg = normalize_split_config(raw_split, eff_cfg)

    work = Path(eff_cfg.work_dir)
    if not project_id:
        project_id = f"proj_{int(time.time())}_{short_hash(src)[:6]}"
    pdir = project_dir_of(work, project_id)
    chunks_dir = pdir / "chunks"
    output_dir = pdir / "output"
    for d in (pdir, chunks_dir, output_dir):
        d.mkdir(parents=True, exist_ok=True)

    existing_proj = load_project(work, project_id)
    existing_chunks = sorted(chunks_dir.glob("part_*.mp4"))

    if existing_proj and existing_proj.get("parts") and existing_chunks:
        # TÁI SỬ DỤNG DỰ ÁN ĐÃ CÓ: Không tải lại, không cắt lại, tiếp tục từ phần chưa xong
        proj_state = existing_proj
        total_parts = proj_state.get("total_parts") or len(existing_chunks)
        was_split = total_parts > 1
        chunk_list = []
        for p in proj_state["parts"]:
            words_cache = chunks_dir / f"part_{p['index']:03d}.words.json"
            cached_words = None
            if words_cache.is_file():
                try:
                    cached_words = json.loads(words_cache.read_text(encoding="utf-8"))
                except Exception:
                    cached_words = None
            chunk_list.append({
                "index": p["index"],
                "name": p["name"],
                "path": chunks_dir / p["name"],
                "start": p.get("start", 0.0),
                "end": p.get("end", 0.0),
                "duration": p.get("duration", 0.0),
                "reason": p.get("reason", ""),
                "words": cached_words,
            })
        raw_meta = {}
        raw_meta_file = pdir / "raw" / "meta.json"
        if raw_meta_file.is_file():
            try:
                raw_meta = json.loads(raw_meta_file.read_text(encoding="utf-8"))
            except Exception:
                raw_meta = {}
        meta = {
            **raw_meta,
            "title": proj_state.get("title") or raw_meta.get("title", ""),
            "platform": proj_state.get("platform") or raw_meta.get("platform", "web"),
            "duration": proj_state.get("duration") or raw_meta.get("duration", 0.0),
            "is_shorts": proj_state.get("is_shorts", raw_meta.get("is_shorts", False)),
        }
    else:
        proj_state = {
            "project_id": project_id,
            "source": src,
            "title": src,
            "platform": "web",
            "is_shorts": False,
            "duration": 0.0,
            "split_config": split_cfg,
            "was_split": False,
            "total_parts": 0,
            "completed_parts": 0,
            "status": "downloading",
            "created_at": int(time.time()),
            "parts": [],
        }
        save_project(pdir, proj_state)
        if on_update:
            on_update(proj_state)

        # Bước 1: Tải video nguồn về ./workspace/projects/{project_id}/raw/source.mp4
        raw_video, meta = YouTubeDownloaderService.download(src, pdir, eff_cfg, force=force)
        proj_state.update({
            "title": meta.get("title") or src,
            "platform": meta.get("platform") or "web",
            "is_shorts": bool(meta.get("is_shorts")),
            "duration": float(meta.get("duration") or 0.0),
            "status": "splitting",
        })
        save_project(pdir, proj_state)
        if on_update:
            on_update(proj_state)

        # Bước 2: Tiền xử lý & cắt nhỏ
        chunk_list = VideoSplitterService.split(raw_video, chunks_dir, meta, split_cfg, eff_cfg)
        total_parts = len(chunk_list)
        was_split = total_parts > 1

        # Bước 3: Tự động xóa file raw/source.mp4 sau khi cắt xong để giải phóng dung lượng
        StorageCleanupWorker.cleanup_raw(pdir)

        proj_state["was_split"] = was_split
        proj_state["total_parts"] = total_parts
        proj_state["status"] = "dubbing"
        proj_state["parts"] = [
            {
                "index": c["index"],
                "name": c["name"],
                "start": c["start"],
                "end": c["end"],
                "duration": c["duration"],
                "reason": c["reason"],
                "status": "queued",
                "job_id": f"{project_id}_part_{c['index']:03d}",
                "output_name": f"dubbed_part_{c['index']:03d}.mp4",
                "output_ready": False,
            }
            for c in chunk_list
        ]
        save_project(pdir, proj_state)
        if on_update:
            on_update(proj_state)

    # Bước 4 & 5: Đẩy tự động từng part vào Pipeline Dịch & Lồng tiếng và lưu vào output/dubbed_part_XXX.mp4
    last_out: Path | None = None
    last_job_id: str | None = None
    resuming_stage = from_stage
    for idx, chunk in enumerate(chunk_list, 1):
        check_cancel()
        part_info = proj_state["parts"][idx - 1]
        dubbed_path = output_dir / part_info["output_name"]

        # Nếu phần này đã hoàn tất trước đó và có file thành phẩm -> BỎ QUA LUÔN!
        if part_info.get("status") == "done" and dubbed_path.is_file() and dubbed_path.stat().st_size > 1000:
            last_out = dubbed_path
            last_job_id = part_info.get("job_id")
            continue

        part_info["status"] = "running"
        proj_state["last_job_id"] = part_info["job_id"]
        save_project(pdir, proj_state)
        if on_update:
            on_update(proj_state)

        if total_parts > 1:
            part_label = f"Đang dịch & lồng tiếng (Phần {idx}/{total_parts})"
            emit("part_progress", part=idx, total_parts=total_parts, msg=part_label)
            emit("note", msg=part_label)
            log("pipeline", f"=== {part_label}: {chunk['name']} [{chunk['start']}s - {chunk['end']}s] ===")

        # Khởi tạo thư mục job trong workspace để tận dụng toàn bộ pipeline & bộ nhớ đệm hiện có
        job_id = part_info["job_id"]
        job_dir = work / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        job_src = job_dir / "source.mp4"
        if not job_src.exists():
            shutil.copy2(chunk["path"], job_src)

        existing_job_meta = {}
        job_meta_file = job_dir / "meta.json"
        if job_meta_file.is_file():
            try:
                existing_job_meta = json.loads(job_meta_file.read_text(encoding="utf-8"))
            except Exception:
                existing_job_meta = {}

        base_title = meta.get("title") or existing_job_meta.get("title") or project_id
        part_title = f"{base_title} (Phần {idx}/{total_parts})" if total_parts > 1 else base_title
        part_meta = {
            **existing_job_meta,
            **meta,
            "id": job_id,
            "title": part_title,
            "duration": chunk["duration"] or existing_job_meta.get("duration", 0.0),
            "project_id": project_id,
            "part_index": idx,
            "total_parts": total_parts,
            "split_start": chunk["start"],
            "split_end": chunk["end"],
            "split_reason": chunk["reason"],
        }
        if any(k not in part_meta or not part_meta.get(k) for k in ("width", "height")) or "has_audio" not in part_meta:
            try:
                pinfo = probe(job_src if job_src.exists() else chunk["path"])
                for k in ("width", "height", "has_audio", "duration"):
                    if k not in part_meta or not part_meta.get(k):
                        part_meta[k] = pinfo.get(k)
            except Exception:
                pass
        job_meta_file.write_text(json.dumps(part_meta, ensure_ascii=False, indent=1), encoding="utf-8")

        # Nếu bước AI_SMART đã nhận diện sẵn các từ của phân đoạn này thì ghi luôn words.json để tiết kiệm thời gian ASR!
        if chunk.get("words") and not (job_dir / "words.json").exists():
            (job_dir / "words.json").write_text(
                json.dumps(chunk["words"], ensure_ascii=False),
                encoding="utf-8",
            )

        # Tự suy luận bước chạy tiếp riêng cho từng job_dir của phần đang xử lý (tránh dùng nhầm stage của phần trước)
        stage_for_this_part = None
        if resuming_stage is not None:
            if (job_dir / "segments.json").exists():
                try:
                    segs_data = json.loads((job_dir / "segments.json").read_text(encoding="utf-8"))
                    if any(not str(s.get("trans") or "").strip() for s in segs_data):
                        stage_for_this_part = "translate"
                    elif not (job_dir / "dub.wav").exists():
                        stage_for_this_part = "tts"
                    else:
                        stage_for_this_part = "render"
                except Exception:
                    stage_for_this_part = "asr"
            elif (job_dir / "audio.wav").exists() or (job_dir / "source.mp4").exists():
                stage_for_this_part = "asr"
            else:
                stage_for_this_part = "download"
        out_video = run_job(str(job_dir), cfg, from_stage=stage_for_this_part, overrides=overrides)
        resuming_stage = None

        if out_video and Path(out_video).is_file():
            shutil.copy2(out_video, dubbed_path)
            last_out = dubbed_path
            last_job_id = job_id

        part_info["status"] = "done"
        part_info["output_ready"] = dubbed_path.is_file()
        part_info["output_path"] = str(dubbed_path)
        proj_state["completed_parts"] = idx
        save_project(pdir, proj_state)
        if on_update:
            on_update(proj_state)

    proj_state["status"] = "done"
    proj_state["last_job_id"] = last_job_id
    proj_state["last_output"] = str(last_out) if last_out else ""
    save_project(pdir, proj_state)
    if on_update:
        on_update(proj_state)
    return proj_state
