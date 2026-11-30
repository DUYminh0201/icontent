"""Gemini 3.8 Flash TTS: tổng hợp giọng đọc biểu cảm qua Google Gemini Interactions API (/v1beta/interactions).

Tận dụng pool GEMINI_API_KEY trong keys.py (tự xoay vòng key khi gặp 429/quota) và hỗ trợ chỉ đạo cảm xúc,
nhấn nhá theo từng câu thoại qua speech_metadata.style.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import langs as _langs
from .keys import POOL, call_with_key_rotation
from .util import check_cancel, log

DEFAULT_MODEL = "gemini-3.8-flash-tts"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"

# 30 giọng studio dựng sẵn của Gemini 3.8 TTS, sắp theo độ tự nhiên & phổ biến khi lồng tiếng
VOICES: list[dict] = [
    # Giọng nữ
    {"id": "Kore", "gender": "female", "style": "Chắc chắn, rõ ràng", "label": "Kore · Nữ · Chắc chắn, rõ ràng"},
    {"id": "Zephyr", "gender": "female", "style": "Tươi sáng, tự nhiên", "label": "Zephyr · Nữ · Tươi sáng, tự nhiên"},
    {"id": "Aoede", "gender": "female", "style": "Nhẹ nhàng, kể chuyện", "label": "Aoede · Nữ · Nhẹ nhàng, kể chuyện"},
    {"id": "Leda", "gender": "female", "style": "Trẻ trung, năng động", "label": "Leda · Nữ · Trẻ trung, năng động"},
    {"id": "Sulafat", "gender": "female", "style": "Ấm áp, truyền cảm", "label": "Sulafat · Nữ · Ấm áp, truyền cảm"},
    {"id": "Vindemiatrix", "gender": "female", "style": "Dịu dàng", "label": "Vindemiatrix · Nữ · Dịu dàng"},
    {"id": "Despina", "gender": "female", "style": "Mượt mà", "label": "Despina · Nữ · Mượt mà"},
    {"id": "Callirrhoe", "gender": "female", "style": "Tự nhiên, gần gũi", "label": "Callirrhoe · Nữ · Tự nhiên, gần gũi"},
    {"id": "Autonoe", "gender": "female", "style": "Sáng, linh hoạt", "label": "Autonoe · Nữ · Sáng, linh hoạt"},
    {"id": "Erinome", "gender": "female", "style": "Rõ nét", "label": "Erinome · Nữ · Rõ nét"},
    {"id": "Laomedeia", "gender": "female", "style": "Sôi nổi", "label": "Laomedeia · Nữ · Sôi nổi"},
    {"id": "Achernar", "gender": "female", "style": "Nhẹ nhàng", "label": "Achernar · Nữ · Nhẹ nhàng"},
    {"id": "Gacrux", "gender": "female", "style": "Trưởng thành", "label": "Gacrux · Nữ · Trưởng thành"},
    {"id": "Pulcherrima", "gender": "female", "style": "Tự tin", "label": "Pulcherrima · Nữ · Tự tin"},
    # Giọng nam
    {"id": "Puck", "gender": "male", "style": "Sôi nổi, giải trí", "label": "Puck · Nam · Sôi nổi, giải trí"},
    {"id": "Charon", "gender": "male", "style": "Thuyết minh, điềm tĩnh", "label": "Charon · Nam · Thuyết minh, điềm tĩnh"},
    {"id": "Fenrir", "gender": "male", "style": "Hào hứng, năng lượng", "label": "Fenrir · Nam · Hào hứng, năng lượng"},
    {"id": "Orus", "gender": "male", "style": "Mạnh mẽ, dứt khoát", "label": "Orus · Nam · Mạnh mẽ, dứt khoát"},
    {"id": "Iapetus", "gender": "male", "style": "Rõ ràng, chuẩn mực", "label": "Iapetus · Nam · Rõ ràng, chuẩn mực"},
    {"id": "Umbriel", "gender": "male", "style": "Thư thái, tự nhiên", "label": "Umbriel · Nam · Thư thái, tự nhiên"},
    {"id": "Algieba", "gender": "male", "style": "Trầm ấm, mượt mà", "label": "Algieba · Nam · Trầm ấm, mượt mà"},
    {"id": "Algenib", "gender": "male", "style": "Khàn nhẹ, cá tính", "label": "Algenib · Nam · Khàn nhẹ, cá tính"},
    {"id": "Rasalgethi", "gender": "male", "style": "Kể chuyện, kiến thức", "label": "Rasalgethi · Nam · Kể chuyện, kiến thức"},
    {"id": "Alnilam", "gender": "male", "style": "Vững vàng", "label": "Alnilam · Nam · Vững vàng"},
    {"id": "Schedar", "gender": "male", "style": "Đều đặn, tin tức", "label": "Schedar · Nam · Đều đặn, tin tức"},
    {"id": "Achird", "gender": "male", "style": "Thân thiện", "label": "Achird · Nam · Thân thiện"},
    {"id": "Zubenelgenubi", "gender": "male", "style": "Đời thường, gần gũi", "label": "Zubenelgenubi · Nam · Đời thường, gần gũi"},
    {"id": "Enceladus", "gender": "male", "style": "Nhẹ, tình cảm", "label": "Enceladus · Nam · Nhẹ, tình cảm"},
    {"id": "Sadachbia", "gender": "male", "style": "Hoạt bát", "label": "Sadachbia · Nam · Hoạt bát"},
    {"id": "Sadaltager", "gender": "male", "style": "Hiểu biết, chuyên gia", "label": "Sadaltager · Nam · Hiểu biết, chuyên gia"},
]

_VOICE_IDS = {v["id"] for v in VOICES}

TONE_STYLES: dict[str, tuple[str, str]] = {
    "": ("Tự nhiên", "natural, conversational, clear pronunciation"),
    "excited": ("Hào hứng", "enthusiastic, energetic, bright and expressive"),
    "angry": ("Tức giận", "angry, intense, sharp emphasis and forceful delivery"),
    "surprised": ("Ngạc nhiên", "surprised, shocked, expressive rising intonation"),
    "sad": ("Buồn / Trầm", "sad, subdued, gentle and emotional"),
    "whisper": ("Thì thầm", "softly whispered, quiet and intimate"),
    "sarcastic": ("Châm biếm", "playfully sarcastic, wry and dry wit"),
    "serious": ("Nghiêm túc", "serious, calm, authoritative and measured"),
    "funny": ("Hài hước", "playful, cheerful, comedic timing"),
    "urgent": ("Gấp gáp", "urgent, fast-paced, tense and focused"),
}


def voices() -> list[dict]:
    return [dict(v) for v in VOICES]


def tones() -> list[dict]:
    return [{"id": k, "label": v[0]} for k, v in TONE_STYLES.items()]


def is_gemini(voice: str | None) -> bool:
    v = (voice or "").strip()
    return v in _VOICE_IDS or v.startswith("voice_") or v.startswith("voicekey_")


def default_voice(gender: str) -> str:
    return "Kore" if gender == "female" else "Puck"


def ready() -> bool:
    return POOL.count("GEMINI_API_KEY") > 0 or bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def build_style(tone: str = "", delivery: str = "", acoustic: dict | None = None, lang: str = "vi") -> str:
    """Tạo chỉ dẫn phong cách đọc ngắn gọn bằng tiếng Anh cho speech_metadata.style."""
    lang_en = (_langs.LANGS.get(lang) or {}).get("en") or "Vietnamese"
    parts = [f"speak naturally in {lang_en}"]
    t_key = (tone or "").strip().lower()
    _, t_prompt = TONE_STYLES.get(t_key, TONE_STYLES[""])
    parts.append(t_prompt)
    if delivery and delivery.strip():
        parts.append(delivery.strip()[:120])
    if acoustic:
        energy = acoustic.get("energy")
        pace = acoustic.get("pace")
        pitch = acoustic.get("pitch")
        if energy == "loud" and t_key not in ("angry", "excited", "whisper"):
            parts.append("projected and emphatic")
        elif energy == "quiet" and t_key != "whisper":
            parts.append("soft-spoken")
        if pace == "fast" and t_key != "urgent":
            parts.append("brisk pacing")
        elif pace == "slow":
            parts.append("deliberate pacing")
        if pitch == "high" and t_key in ("", "excited", "surprised"):
            parts.append("animated inflection")
    return ", ".join(parts)


def _extract_audio_b64(data: dict) -> str:
    out_audio = data.get("output_audio")
    if isinstance(out_audio, dict) and out_audio.get("data"):
        return str(out_audio["data"])
    steps = data.get("steps") or []
    for step in reversed(steps):
        if not isinstance(step, dict):
            continue
        if step.get("type") not in (None, "model_output"):
            continue
        for c in reversed(step.get("content") or []):
            if isinstance(c, dict) and c.get("type") == "audio" and c.get("data"):
                return str(c["data"])
    outputs = data.get("outputs") or []
    for o in reversed(outputs):
        if isinstance(o, dict) and o.get("type") == "audio" and o.get("data"):
            return str(o["data"])
    return ""


def synth_one(text: str, voice: str, out: Path, style: str = "", model: str = DEFAULT_MODEL) -> None:
    """Tổng hợp một câu thoại qua Gemini Interactions API, dùng Multi-Key Pool tự xoay key khi chạm hạn mức."""
    v = (voice or "").strip() or "Kore"
    item: dict = {"type": "text", "text": text}
    if style:
        item["annotations"] = [{"type": "speech_metadata", "style": style}]
    payload = json.dumps({
        "model": model or DEFAULT_MODEL,
        "input": [{"type": "user_input", "content": [item]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": v}]},
    }).encode("utf-8")

    def _do_call(api_key: str) -> bytes:
        key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
        if not key:
            raise RuntimeError("Thiếu GEMINI_API_KEY trong Cài đặt > Kết nối AI")
        req = urllib.request.Request(
            ENDPOINT,
            data=payload,
            method="POST",
            headers={
                "x-goog-api-key": key,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:  # noqa: S310 — Google Gemini API cố định
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_txt = ""
            try:
                err_txt = e.read().decode("utf-8", errors="ignore")[:600]
            except Exception:
                pass
            raise RuntimeError(f"Gemini TTS HTTP {e.code}: {err_txt or e.reason}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Không kết nối được Gemini TTS: {e.reason}") from e
        b64 = _extract_audio_b64(body)
        if not b64:
            raise RuntimeError("Gemini TTS không trả về dữ liệu âm thanh")
        raw = base64.b64decode(b64)
        if len(raw) < 200:
            raise RuntimeError("Gemini TTS trả về file âm thanh rỗng")
        return raw

    raw = call_with_key_rotation("GEMINI_API_KEY", _do_call)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.wav")
    tmp.write_bytes(raw)
    tmp.replace(out)


def synth_many(jobs: list[tuple[str, str, str, Path]], concurrency: int = 3,
               model: str = DEFAULT_MODEL, on_step=None) -> list[Path]:
    """jobs: [(text, voice, style, out_path)]. Trả về danh sách out_path bị lỗi."""
    todo = [j for j in jobs if not j[3].exists()]
    if not todo:
        return []
    failed: list[Path] = []
    workers = max(1, min(int(concurrency or 1), 4))

    def _run(job: tuple[str, str, str, Path]) -> tuple[Path, Exception | None]:
        text, voice, style, out = job
        check_cancel()
        try:
            synth_one(text, voice, out, style=style, model=model)
            return out, None
        except Exception as e:  # noqa: BLE001
            return out, e

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_run, j) for j in todo]
        for (text, _, _, _), fut in zip(todo, futs):
            check_cancel()
            out, err = fut.result()
            if err is not None:
                log("tts", f"Gemini TTS lỗi câu '{text[:40]}': {err}")
                failed.append(out)
            if on_step:
                on_step(1, len(todo))
    return failed
