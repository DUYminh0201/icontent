"""MCP Server cho iContent Studio.

Cho phép AI Agent (Antigravity, Claude Desktop, Cursor...) trực tiếp:
  1. Điều khiển & vận hành hàng đợi (tạo project, thêm link/file, theo dõi tiến độ, chạy lại từng bước)
  2. Kiểm duyệt & QA (đọc danh sách video, đọc kịch bản/phụ đề, xem điểm QC, chụp khung hình kiểm tra xóa sub)
  3. Sửa nội dung & xuất bản (sửa câu dịch/thời gian/sắc thái, đổi giọng nhân vật, sửa tiêu đề, tạo ảnh bìa, dựng & xuất gói đăng bài)

Chạy độc lập (stdio):
    python -m icontent.mcp_server
Biến môi trường tùy chọn:
    ICONTENT_API_URL  (mặc định: http://127.0.0.1:8765)
"""
from __future__ import annotations

import json
import os
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

try:
    from mcp.server.mcpserver import Image, MCPServer
except ImportError:  # mcp 1.x fallback
    from mcp.server.fastmcp import FastMCP as MCPServer, Image  # type: ignore

API_URL = os.environ.get("ICONTENT_API_URL", "http://127.0.0.1:8765").rstrip("/")
TIMEOUT = float(os.environ.get("ICONTENT_MCP_TIMEOUT", "60"))

mcp = MCPServer("icontent")


def _req(method: str, path: str, *, json_body: Any = None, params: dict[str, Any] | None = None) -> Any:
    url = f"{API_URL}{path}"
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            r = client.request(method, url, json=json_body, params=params)
    except httpx.ConnectError as e:
        raise RuntimeError(
            f"Không kết nối được iContent Studio tại {API_URL}. "
            "Hãy mở ứng dụng iContent Studio trước rồi thử lại."
        ) from e
    except Exception as e:
        raise RuntimeError(f"Lỗi gọi iContent API ({method} {path}): {e}") from e

    if r.status_code >= 400:
        detail = r.text[:400]
        try:
            j = r.json()
            if isinstance(j, dict) and j.get("detail"):
                detail = str(j["detail"])
        except Exception:
            pass
        raise RuntimeError(f"iContent API lỗi {r.status_code} ({method} {path}): {detail}")

    if not r.content:
        return {"ok": True}
    ctype = (r.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        return r.json()
    return r.content


def _enc(s: str) -> str:
    return urllib.parse.quote(str(s), safe="")


# ============================================================================
# NHÓM 1: ĐIỀU KHIỂN & VẬN HÀNH HÀNG ĐỢI
# ============================================================================

@mcp.tool()
def get_app_status() -> dict[str, Any]:
    """Kiểm tra trạng thái iContent Studio (đang chạy không, cấu hình dịch/TTS, hàng đợi)."""
    st = _req("GET", "/api/status")
    cfg = _req("GET", "/api/config")
    q = _req("GET", "/api/queue")
    items = q.get("items") or []
    running = [i for i in items if i.get("state") in ("running", "queued")]
    return {
        "api_url": API_URL,
        "status": st,
        "translate": (cfg.get("config") or cfg).get("translate", {}),
        "tts": (cfg.get("config") or cfg).get("tts", {}),
        "queue_paused": bool(q.get("paused")),
        "active_queue_count": len(running),
        "total_queue_items": len(items),
    }


@mcp.tool()
def list_projects() -> dict[str, Any]:
    """Liệt kê tất cả các Project (thư mục dự án) trong iContent Studio."""
    return _req("GET", "/api/user-projects")


@mcp.tool()
def create_project(name: str) -> dict[str, Any]:
    """Tạo một Project mới để gom nhóm video và thư mục xuất ra."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Tên project không được để trống")
    return _req("POST", "/api/user-projects", json_body={"name": name})


@mcp.tool()
def enqueue_video(
    sources: list[str],
    project_id: str = "",
    voice_mode: str = "auto",
    hardsub_mode: str = "inpaint",
    target_lang: str = "vi",
    clean_only: bool = False,
) -> dict[str, Any]:
    """Đưa 1 hoặc nhiều link video (Douyin, YouTube, Bilibili...) hoặc đường dẫn file cục bộ vào hàng đợi xử lý.

    Args:
        sources: Danh sách link video hoặc đường dẫn file .mp4/.mkv... trên máy.
        project_id: ID của Project (lấy từ list_projects). Để trống nếu không gắn project.
        voice_mode: 'auto' (mỗi người một giọng), 'per_line', 'fixed', 'clone', hoặc 'off'.
        hardsub_mode: 'propainter' (Xóa video AI ProPainter), 'inpaint' (Xóa sạch), 'blur' (Làm mờ), 'band' (Dải tối), hoặc 'off' (Không xóa).
        target_lang: Mã ngôn ngữ đích ('vi', 'en', 'id', 'th'...).
        clean_only: True để chạy chế độ Không lồng tiếng (chỉ xóa sub, giữ âm thanh gốc).
    """
    if not sources:
        raise ValueError("Cần ít nhất 1 link hoặc đường dẫn file video")
    is_off = clean_only or voice_mode == "off"
    opts: dict[str, Any] = {
        "translate": {"target_lang": target_lang or "vi"},
        "tts": {
            "enabled": not is_off,
            "voice_mode": "off" if is_off else (voice_mode or "auto"),
        },
        "edit": {
            "blur_hardsub": False if hardsub_mode == "off" else "auto",
        },
    }
    if hardsub_mode != "off":
        opts["edit"]["hardsub_mode"] = hardsub_mode
    if project_id:
        opts["project"] = {"id": project_id}
    return _req("POST", "/api/queue", json_body={"sources": sources, "options": opts})


@mcp.tool()
def get_queue_status(limit: int = 15) -> dict[str, Any]:
    """Xem trạng thái hàng đợi xử lý hiện tại (tiến độ %, bước hiện tại, log gần nhất và lỗi nếu có)."""
    q = _req("GET", "/api/queue")
    items = (q.get("items") or [])[: max(1, min(limit, 50))]
    compact = []
    for it in items:
        compact.append({
            "qid": it.get("qid"),
            "job": it.get("job"),
            "title": it.get("title") or it.get("src"),
            "state": it.get("state"),
            "stage": it.get("stage"),
            "progress": it.get("progress"),
            "message": it.get("message"),
            "error": it.get("error"),
            "recent_logs": (it.get("logs") or [])[-8:],
        })
    return {"paused": bool(q.get("paused")), "items": compact}


@mcp.tool()
def control_queue(action: str, qid: str = "") -> dict[str, Any]:
    """Điều khiển hàng đợi: 'pause_all', 'resume_all', 'pause', 'resume', 'cancel', 'remove'."""
    act = (action or "").strip().lower()
    if act == "pause_all":
        return _req("POST", "/api/queue/pause")
    if act == "resume_all":
        return _req("POST", "/api/queue/resume")
    if not qid:
        raise ValueError(f"Hành động '{act}' cần cung cấp qid")
    if act in ("pause", "resume", "cancel"):
        return _req("POST", f"/api/queue/{_enc(qid)}/{act}")
    if act == "remove":
        return _req("DELETE", f"/api/queue/{_enc(qid)}")
    raise ValueError("action phải là một trong: pause_all, resume_all, pause, resume, cancel, remove")


@mcp.tool()
def run_job_stage(job_id: str, from_stage: str = "") -> dict[str, Any]:
    """Chạy lại hoặc cập nhật video cho một job.

    Args:
        job_id: Mã job (lấy từ list_jobs).
        from_stage: Để trống ('') để Cập nhật thông minh (chỉ đọc lại câu đã sửa và dựng lại video);
                    hoặc chỉ định 'translate' (dịch lại toàn bộ), 'tts', 'render', 'asr'.
    """
    body: dict[str, Any] = {}
    if from_stage:
        body["from_stage"] = from_stage
    return _req("POST", f"/api/jobs/{_enc(job_id)}/run", json_body=body)


# ============================================================================
# NHÓM 2: KIỂM DUYỆT & QA (REVIEW / AUDIT / VISUAL CHECK)
# ============================================================================

@mcp.tool()
def list_jobs(project_id: str = "", limit: int = 30) -> dict[str, Any]:
    """Liệt kê các video (job) trong Thư viện kèm tiêu đề, thời lượng, trạng thái và điểm QC."""
    res = _req("GET", "/api/jobs")
    items = res.get("jobs") if isinstance(res, dict) else (res if isinstance(res, list) else [])
    if project_id:
        items = [j for j in items if (j.get("project_id") or "") == project_id]
    out = []
    for j in items[: max(1, min(limit, 100))]:
        pub = (j.get("context") or {}).get("publish") or {}
        out.append({
            "id": j.get("id"),
            "title": pub.get("title") or j.get("title"),
            "source_title": j.get("title"),
            "platform": j.get("platform"),
            "duration": j.get("duration"),
            "segments_count": j.get("segments") if isinstance(j.get("segments"), int) else j.get("n_segments"),
            "stale": j.get("stale"),
            "project_id": j.get("project_id"),
            "qc_score": (j.get("qc") or {}).get("score") if isinstance(j.get("qc"), dict) else None,
            "stages": j.get("stages"),
        })
    return {"total": len(items), "jobs": out}


@mcp.tool()
def get_job_script(job_id: str, only_issues: bool = False) -> dict[str, Any]:
    """Đọc toàn bộ kịch bản, phụ đề gốc/dịch, nhân vật, giọng đọc, tốc độ đọc và tiêu đề đăng bài của một video.

    Args:
        job_id: Mã job cần kiểm duyệt.
        only_issues: True để chỉ lọc các câu có vấn đề (chưa dịch, đọc nhanh > 1.3x, hoặc trống).
    """
    j = _req("GET", f"/api/jobs/{_enc(job_id)}")
    segs = j.get("segments") or []
    if only_issues:
        segs = [
            s for s in segs
            if not str(s.get("trans") or "").strip()
            or float(s.get("speed") or 0) > 1.3
        ]
    compact_segs = [
        {
            "id": s.get("id"),
            "start": s.get("start"),
            "end": s.get("end"),
            "text": s.get("text") or "",
            "trans": s.get("trans") or "",
            "speaker": s.get("speaker") or "",
            "gender": s.get("gender") or "",
            "voice": s.get("voice") or "",
            "tone": s.get("tone") or "",
            "speed": s.get("speed"),
        }
        for s in segs
    ]
    return {
        "id": job_id,
        "meta": j.get("meta") or {},
        "publish": (j.get("context") or {}).get("publish") or {},
        "speakers": (j.get("speakers") or {}).get("speakers") or [],
        "stale": j.get("stale"),
        "total_segments": len(j.get("segments") or []),
        "returned_segments": len(compact_segs),
        "segments": compact_segs,
    }


@mcp.tool()
def get_job_qc(job_id: str, rerun: bool = False) -> dict[str, Any]:
    """Đọc hoặc chạy lại báo cáo kiểm định thành phẩm (QC) của một video."""
    method = "POST" if rerun else "GET"
    return _req(method, f"/api/jobs/{_enc(job_id)}/qc")


@mcp.tool()
def capture_frame(job_id: str, time_sec: float = 0.0, clean: bool = False) -> Image:
    """Chụp 1 khung hình của video tại thời điểm time_sec (giây) để AI nhìn trực tiếp kiểm tra chất lượng / xóa sub.

    Args:
        job_id: Mã job.
        time_sec: Thời điểm (giây) muốn chụp.
        clean: True để xem khung hình sau khi xóa phụ đề gốc.
    """
    raw = _req("GET", f"/api/jobs/{_enc(job_id)}/frame.jpg", params={"t": max(0.0, float(time_sec)), "clean": 1 if clean else 0})
    if not isinstance(raw, (bytes, bytearray)):
        raise RuntimeError("Không nhận được dữ liệu ảnh khung hình")
    return Image(data=bytes(raw), format="jpeg")


@mcp.tool()
def list_voices() -> dict[str, Any]:
    """Liệt kê các bộ đọc TTS, danh sách giọng đọc (VieNeu, Gemini TTS, Edge, Vox) và danh sách sắc thái (tone)."""
    return _req("GET", "/api/voices")


# ============================================================================
# NHÓM 3: SỬA NỘI DUNG, GIỌNG ĐỌC, ẢNH BÌA & XUẤT BẢN
# ============================================================================

@mcp.tool()
def update_segments(job_id: str, edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Sửa trực tiếp một hoặc nhiều câu phụ đề theo id (chỉ cần truyền các trường muốn đổi).

    Args:
        job_id: Mã job.
        edits: Danh sách dict, mỗi phần tử bắt buộc có 'id' và các trường muốn sửa trong:
               'trans' (bản dịch), 'text' (câu gốc), 'start', 'end', 'speaker', 'voice', 'tone', 'delivery'.
    """
    if not edits:
        raise ValueError("Danh sách edits đang trống")
    j = _req("GET", f"/api/jobs/{_enc(job_id)}")
    segs = j.get("segments") or []
    by_id = {int(s["id"]): dict(s) for s in segs}
    allowed = {"start", "end", "text", "trans", "voice", "gender", "speaker", "tone", "delivery"}
    updated_ids: list[int] = []
    for e in edits:
        if "id" not in e:
            raise ValueError(f"Mỗi mục sửa cần có 'id': {e}")
        sid = int(e["id"])
        if sid not in by_id:
            raise ValueError(f"Không tìm thấy câu có id={sid} trong job {job_id}")
        for k, v in e.items():
            if k in allowed:
                by_id[sid][k] = v
        updated_ids.append(sid)

    payload = [by_id[int(s["id"])] for s in segs]
    res = _req("PUT", f"/api/jobs/{_enc(job_id)}/segments", json_body={"segments": payload})
    return {"ok": True, "updated_ids": updated_ids, "total_segments": res.get("n", len(payload))}


@mcp.tool()
def retranslate_line(job_id: str, segment_id: int) -> dict[str, Any]:
    """Nhờ AI dịch lại đúng 1 câu cụ thể theo ngữ cảnh toàn video."""
    return _req("POST", f"/api/jobs/{_enc(job_id)}/lines/{int(segment_id)}/retranslate")


@mcp.tool()
def set_speaker_voice(
    job_id: str,
    speaker_id: str,
    voice: str,
    name: str = "",
    apply_to_lines: bool = True,
) -> dict[str, Any]:
    """Đổi giọng đọc (và tùy chọn đổi tên) cho một nhân vật, đồng bộ sang toàn bộ câu thoại của nhân vật đó."""
    j = _req("GET", f"/api/jobs/{_enc(job_id)}")
    cur = (j.get("speakers") or {}).get("speakers") or []
    sp = next((x for x in cur if str(x.get("id")) == str(speaker_id)), None)
    if sp is None:
        raise ValueError(f"Không tìm thấy nhân vật '{speaker_id}' trong job {job_id}")
    entry = {"id": sp["id"], "name": name.strip() or sp.get("name") or sp["id"], "voice": voice}
    return _req(
        "PUT",
        f"/api/jobs/{_enc(job_id)}/speakers",
        json_body={"speakers": [entry], "apply_to_lines": apply_to_lines, "force_sync": True},
    )


@mcp.tool()
def update_publish_meta(
    job_id: str,
    title: str = "",
    caption: str = "",
    hashtags: list[str] | None = None,
) -> dict[str, Any]:
    """Cập nhật tiêu đề tiếng Việt, mô tả (caption) và hashtags dùng để hiển thị trong Studio và đặt tên file xuất ra."""
    fp = _req("GET", f"/api/jobs/{_enc(job_id)}/file-path", params={"name": "meta.json"})
    job_dir = Path(fp["path"]).parent
    ctx_path = job_dir / "context.json"
    ctx: dict[str, Any] = {}
    if ctx_path.exists():
        try:
            ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
        except Exception:
            ctx = {}
    pub = ctx.setdefault("publish", {})
    if title.strip():
        pub["title"] = title.strip()
    if caption.strip():
        pub["caption"] = caption.strip()
    if hashtags is not None:
        pub["hashtags"] = [str(h).strip() for h in hashtags if str(h).strip()]
    ctx_path.write_text(json.dumps(ctx, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "publish": pub}


@mcp.tool()
def generate_cover(
    job_id: str,
    time_sec: float = 0.0,
    headline: str = "",
    aspects: list[str] | None = None,
) -> dict[str, Any]:
    """Tạo ảnh bìa (thumbnail) cho video ở một hoặc nhiều tỉ lệ cùng lúc (ví dụ ['9:16', '16:9'])."""
    body: dict[str, Any] = {
        "time": max(0.0, float(time_sec)),
        "aspects": aspects or ["9:16"],
    }
    if headline.strip():
        body["headline"] = headline.strip()
    return _req("POST", f"/api/jobs/{_enc(job_id)}/cover", json_body=body)


@mcp.tool()
def create_bundle(job_id: str, open_folder: bool = False) -> dict[str, Any]:
    """Tạo gói đăng bài hoàn chỉnh (video thành phẩm + ảnh bìa các tỉ lệ + caption + phụ đề) vào thư mục theo thời gian."""
    return _req("POST", f"/api/jobs/{_enc(job_id)}/bundle", json_body={"open": bool(open_folder)})


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
