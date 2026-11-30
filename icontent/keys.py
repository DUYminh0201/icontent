"""Quản lý danh sách API key (Multi-Key Pool) & Tự động xoay vòng khi chạm giới hạn (Quota Rotation).

Cơ chế hoạt động:
  1. Cho phép nạp 1 hoặc nhiều API key cho mỗi nhà cung cấp (lưu cục bộ tại keys.json).
  2. Bắt đầu sử dụng từ Key #1 -> Key #2 -> ... -> Key #N rồi quay vòng lại Key #1.
  3. Khi 1 key chạm limit (429 / Quota Exceeded / Resource Exhausted), tự động đánh dấu cooldown và chuyển ngay sang key tiếp theo.
  4. Khi TẤT CẢ các key trong danh sách đều hết quota, hệ thống tạm dừng đếm ngược chờ các key hồi lại rồi tự động tiếp tục chạy từ Key #1.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Callable, TypeVar

from .util import ROOT, check_cancel, emit, log

T = TypeVar("T")

KEYS_FILE = ROOT / "keys.json"
ALLOWED = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "GEMINI_API_KEY",
    "META_MODEL_API_KEY",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
)
KEY_LABELS = {
    "GEMINI_API_KEY": "Gemini",
    "ANTHROPIC_API_KEY": "Claude",
    "DEEPSEEK_API_KEY": "DeepSeek",
    "OPENAI_API_KEY": "OpenAI",
    "META_MODEL_API_KEY": "Meta AI",
    "CLOUDFLARE_API_TOKEN": "Cloudflare",
    "CLOUDFLARE_ACCOUNT_ID": "Cloudflare Account",
}
DEFAULT_COOLDOWN_SEC = 60.0
_from_file: set[str] = set()


def _mask_key(k: str) -> str:
    k = (k or "").strip()
    if len(k) <= 8:
        return "…" + k[-4:] if k else ""
    return f"{k[:4]}…{k[-4:]}"


def _split_raw_keys(raw: str | list | None) -> list[str]:
    """Tách chuỗi nhiều dòng / phân cách bằng dấu phẩy hoặc danh sách thành mảng các key duy nhất, giữ nguyên thứ tự."""
    if not raw:
        return []
    if isinstance(raw, str):
        parts = re.split(r"[\r\n,;]+", raw)
    elif isinstance(raw, (list, tuple)):
        parts = []
        for item in raw:
            if isinstance(item, str):
                parts.extend(re.split(r"[\r\n,;]+", item))
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        k = p.strip().strip('"').strip("'")
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _read_raw() -> dict:
    try:
        data = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def is_quota_error(e: Exception) -> bool:
    """Kiểm tra lỗi có phải do chạm hạn mức / giới hạn tần suất (429, Quota Exceeded, Resource Exhausted, Overloaded) không."""
    resp = getattr(e, "response", None)
    status = getattr(e, "status_code", None) or getattr(resp, "status_code", None)
    if status in (429, 503, 529):
        return True
    extra = ""
    try:
        extra = (getattr(resp, "text", "") or "")[:2000] if resp is not None else ""
    except Exception:
        extra = ""
    msg = f"{type(e).__name__} {e} {extra} {repr(getattr(e, 'body', '') or '')[:1500]}".lower()
    quota_tokens = (
        "429",
        "rate limit",
        "ratelimit",
        "rate_limit",
        "resource_exhausted",
        "quota",
        "too many requests",
        "overloaded",
        "overload",
        "quá tải",
        "hết hạn mức",
        "insufficient_quota",
        "credit balance",
        "503",
        "service unavailable",
        "capacity",
    )
    return any(t in msg for t in quota_tokens)


def is_hard_quota_error(e: Exception) -> bool:
    """Kiểm tra lỗi hết hạn mức cứng / hết tiền (không tự hồi sau vài chục giây)."""
    resp = getattr(e, "response", None)
    extra = ""
    try:
        extra = (getattr(resp, "text", "") or "")[:2000] if resp is not None else ""
    except Exception:
        extra = ""
    msg = f"{type(e).__name__} {e} {extra} {repr(getattr(e, 'body', '') or '')[:1500]}".lower()
    hard_tokens = (
        "insufficient_quota",
        "credit balance",
        "billing",
        "exceeded your current quota",
        "quota exceeded for quota metric",
    )
    return any(t in msg for t in hard_tokens)


def is_auth_error(e: Exception) -> bool:
    """Kiểm tra lỗi xác thực/quyền truy cập key sai hoặc bị thu hồi/khóa (401, 403, API_KEY_INVALID, PERMISSION_DENIED)."""
    resp = getattr(e, "response", None)
    status = getattr(e, "status_code", None) or getattr(resp, "status_code", None)
    if status in (401, 403):
        return True
    extra = ""
    try:
        extra = (getattr(resp, "text", "") or "")[:2000] if resp is not None else ""
    except Exception:
        extra = ""
    msg = f"{type(e).__name__} {e} {extra} {repr(getattr(e, 'body', '') or '')[:1500]}".lower()
    auth_tokens = (
        "401",
        "403",
        "api_key_invalid",
        "api key not valid",
        "invalid api key",
        "invalid x-api-key",
        "incorrect api key",
        "authenticationerror",
        "unauthorized",
        "permission_denied",
        "permission denied",
        "forbidden",
    )
    return any(t in msg for t in auth_tokens)


class KeyPoolManager:
    """Quản lý danh sách key và xoay vòng tuần tự (Key 1 -> Key N -> Key 1)."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.pools: dict[str, list[str]] = {k: [] for k in ALLOWED}
        self.index: dict[str, int] = {k: 0 for k in ALLOWED}
        self.cooldown_until: dict[str, dict[str, float]] = {k: {} for k in ALLOWED}
        self.invalid_keys: dict[str, set[str]] = {k: set() for k in ALLOWED}
        self.env_boot: dict[str, str] = {}

    def load_from_disk(self) -> None:
        with self.lock:
            raw = _read_raw()
            for name in ALLOWED:
                env_val = (os.environ.get(name) or "").strip()
                if env_val and name not in _from_file and name not in self.env_boot:
                    self.env_boot[name] = env_val
                file_keys = _split_raw_keys(raw.get(name))
                if file_keys:
                    self.pools[name] = file_keys
                    _from_file.add(name)
                elif self.env_boot.get(name):
                    self.pools[name] = _split_raw_keys(self.env_boot[name])
                else:
                    self.pools[name] = []
                if self.index[name] >= len(self.pools[name]):
                    self.index[name] = 0
                self._sync_env(name)

    def _sync_env(self, name: str) -> None:
        pool = self.pools.get(name) or []
        if pool:
            idx = self.index.get(name, 0) % len(pool)
            self.index[name] = idx
            os.environ[name] = pool[idx]
            _from_file.add(name)
        else:
            if name in _from_file:
                os.environ.pop(name, None)
                _from_file.discard(name)

    def _save_to_disk(self) -> None:
        data: dict[str, list[str] | str] = {}
        for name in ALLOWED:
            pool = self.pools.get(name) or []
            if not pool:
                continue
            # Lưu mảng nếu có nhiều key hoặc lưu mảng chuẩn để dễ quản lý
            data[name] = pool if len(pool) > 1 else pool[0]
        KEYS_FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")

    def get_keys(self, name: str) -> list[str]:
        with self.lock:
            return list(self.pools.get(name) or [])

    def has_usable_key(self, name: str) -> bool:
        with self.lock:
            pool = self.pools.get(name) or []
            if not pool:
                return bool((os.environ.get(name) or "").strip())
            inv = self.invalid_keys.get(name, set())
            return any(k not in inv for k in pool)

    def all_invalid(self, name: str) -> bool:
        with self.lock:
            pool = self.pools.get(name) or []
            if not pool:
                return False
            inv = self.invalid_keys.get(name, set())
            return all(k in inv for k in pool)

    def count(self, name: str) -> int:
        with self.lock:
            return len(self.pools.get(name) or [])

    def set_keys(self, name: str, values: str | list[str] | None, mode: str = "replace") -> list[str]:
        if name not in ALLOWED:
            raise ValueError(f"Không hỗ trợ khóa {name}")
        incoming = _split_raw_keys(values)
        with self.lock:
            cur = list(self.pools.get(name) or [])
            if mode == "append":
                for k in incoming:
                    if k not in cur:
                        cur.append(k)
                new_pool = cur
            else:
                new_pool = incoming
            self.pools[name] = new_pool
            self.cooldown_until[name].clear()
            self.invalid_keys[name].clear()
            if not new_pool:
                self.index[name] = 0
            elif self.index[name] >= len(new_pool):
                self.index[name] = 0
            self._sync_env(name)
            self._save_to_disk()
            return list(new_pool)

    def remove_key(self, name: str, idx_1based: int) -> list[str]:
        if name not in ALLOWED:
            raise ValueError(f"Không hỗ trợ khóa {name}")
        with self.lock:
            pool = list(self.pools.get(name) or [])
            i = idx_1based - 1
            if 0 <= i < len(pool):
                removed = pool.pop(i)
                self.cooldown_until[name].pop(removed, None)
                self.invalid_keys[name].discard(removed)
                if self.index[name] >= len(pool):
                    self.index[name] = 0
                self.pools[name] = pool
                self._sync_env(name)
                self._save_to_disk()
            return list(pool)

    def select_key(self, name: str, idx_1based: int) -> None:
        if name not in ALLOWED:
            raise ValueError(f"Không hỗ trợ khóa {name}")
        with self.lock:
            pool = self.pools.get(name) or []
            i = idx_1based - 1
            if 0 <= i < len(pool):
                self.index[name] = i
                k = pool[i]
                self.cooldown_until[name].pop(k, None)
                self.invalid_keys[name].discard(k)
                self._sync_env(name)

    def current_key(self, name: str) -> tuple[int, str, int]:
        """Trả về (chỉ_số_1_based, key_hiện_tại, tổng_số_key)."""
        with self.lock:
            pool = self.pools.get(name) or []
            if not pool:
                env_k = (os.environ.get(name) or "").strip()
                if env_k:
                    self.pools[name] = [env_k]
                    pool = self.pools[name]
                else:
                    return (0, "", 0)
            idx = self.index.get(name, 0) % len(pool)
            self.index[name] = idx
            k = pool[idx]
            os.environ[name] = k
            return (idx + 1, k, len(pool))

    def mark_success(self, name: str, key: str) -> None:
        with self.lock:
            if name in self.cooldown_until:
                self.cooldown_until[name].pop(key, None)
            if name in self.invalid_keys:
                self.invalid_keys[name].discard(key)

    def mark_invalid(self, name: str, key: str) -> tuple[int, str, int] | None:
        """Đánh dấu key bị sai (401) và xoay sang key kế tiếp nếu có."""
        with self.lock:
            pool = self.pools.get(name) or []
            if not pool:
                return None
            self.invalid_keys[name].add(key)
            n = len(pool)
            cur_idx = pool.index(key) if key in pool else self.index.get(name, 0)
            for step in range(1, n + 1):
                cand_idx = (cur_idx + step) % n
                cand_key = pool[cand_idx]
                if cand_key not in self.invalid_keys[name]:
                    self.index[name] = cand_idx
                    self._sync_env(name)
                    log("translate", f"Key #{cur_idx + 1}/{n} ({_mask_key(key)}) không hợp lệ -> Chuyển sang Key #{cand_idx + 1}/{n} ({_mask_key(cand_key)})")
                    return (cand_idx + 1, cand_key, n)
            return None

    def rotate_on_quota(
        self,
        name: str,
        failed_key: str,
        cooldown_sec: float = DEFAULT_COOLDOWN_SEC,
        reason: str = "",
    ) -> tuple[int, str, int] | None:
        """Đánh dấu key vừa hết limit và xoay tuần tự từ Key hiện tại -> Key tiếp theo (tới cuối lại quay về Key #1).
        Trả về (idx_1based, new_key, total) nếu còn key sẵn sàng, hoặc None nếu TẤT CẢ các key đều đã hết quota."""
        with self.lock:
            pool = self.pools.get(name) or []
            if not pool:
                return None
            now = time.time()
            n = len(pool)
            self.cooldown_until[name][failed_key] = now + max(1.0, cooldown_sec)
            cur_idx = pool.index(failed_key) if failed_key in pool else self.index.get(name, 0)
            label = KEY_LABELS.get(name, name)

            # Tìm key tiếp theo theo vòng tròn: cur_idx + 1 -> ... -> N -> 1
            for step in range(1, n + 1):
                cand_idx = (cur_idx + step) % n
                cand_key = pool[cand_idx]
                if cand_key in self.invalid_keys[name]:
                    continue
                until = self.cooldown_until[name].get(cand_key, 0.0)
                if now >= until:
                    self.index[name] = cand_idx
                    self._sync_env(name)
                    msg = (
                        f"Key {label} #{cur_idx + 1}/{n} ({_mask_key(failed_key)}) chạm giới hạn quota "
                        f"-> Xoay sang Key #{cand_idx + 1}/{n} ({_mask_key(cand_key)})"
                    )
                    log("translate", msg)
                    emit("note", msg=msg)
                    return (cand_idx + 1, cand_key, n)

            # Tất cả key đều đang trong thời gian chờ hồi quota -> Đưa con trỏ về lại Key #1 (hoặc key hợp lệ đầu tiên)
            first_valid = next((i for i, k in enumerate(pool) if k not in self.invalid_keys[name]), 0)
            self.index[name] = first_valid
            self._sync_env(name)
            return None

    def wait_for_quota_recovery(self, name: str, default_wait: float = DEFAULT_COOLDOWN_SEC) -> tuple[int, str, int]:
        """Khi toàn bộ key trong danh sách đều hết quota: tạm dừng đếm ngược chờ key hồi lại rồi bắt đầu lại từ Key #1."""
        with self.lock:
            pool = list(self.pools.get(name) or [])
            n = len(pool)
            label = KEY_LABELS.get(name, name)
            now = time.time()
            valid_keys = [k for k in pool if k not in self.invalid_keys.get(name, set())] or pool
            earliest = min((self.cooldown_until[name].get(k, now + default_wait) for k in valid_keys), default=now + default_wait)
            wait_sec = max(1, int(round(earliest - now)))
            wait_sec = min(wait_sec, max(1, int(round(default_wait))))

        log(
            "translate",
            f"Tất cả {n}/{n} key {label} đều đã chạm giới hạn quota. Tạm dừng {wait_sec}s đợi key hồi lại rồi tiếp tục từ Key #1...",
        )
        for rem in range(wait_sec, 0, -1):
            check_cancel()
            if rem == wait_sec or rem % 5 == 0 or rem <= 3:
                emit(
                    "note",
                    msg=f"Tất cả {n}/{n} key {label} đều hết quota — Đang đợi hồi limit ({rem}s) rồi tiếp tục từ Key #1...",
                )
            time.sleep(1.0)

        with self.lock:
            # Sau khi chờ xong, xóa trạng thái cooldown để thử lại tuần tự từ Key #1 -> Key #N
            self.cooldown_until[name].clear()
            first_valid = next((i for i, k in enumerate(pool) if k not in self.invalid_keys[name]), 0)
            self.index[name] = first_valid
            self._sync_env(name)
            cur_k = pool[first_valid] if pool else ""
            msg = f"Đã hết thời gian chờ hồi quota -> Tiếp tục chạy lại từ Key {label} #{first_valid + 1}/{n} ({_mask_key(cur_k)})"
            log("translate", msg)
            emit("note", msg=msg)
            return (first_valid + 1, cur_k, n)

    def status_of(self, name: str) -> dict:
        with self.lock:
            pool = list(self.pools.get(name) or [])
            if not pool:
                env_k = (os.environ.get(name) or "").strip()
                if env_k:
                    pool = [env_k]
            now = time.time()
            cur_idx = (self.index.get(name, 0) % len(pool)) if pool else 0
            items = []
            for i, k in enumerate(pool):
                cd_left = max(0, int(round(self.cooldown_until[name].get(k, 0.0) - now)))
                if k in self.invalid_keys[name]:
                    st = "invalid"
                elif cd_left > 0:
                    st = "cooldown"
                elif i == cur_idx:
                    st = "active"
                else:
                    st = "ready"
                items.append({
                    "index": i + 1,
                    "hint": _mask_key(k),
                    "active": i == cur_idx,
                    "status": st,
                    "cooldown_left": cd_left,
                })
            active_k = pool[cur_idx] if pool else ""
            return {
                "set": bool(pool),
                "count": len(pool),
                "active_index": (cur_idx + 1) if pool else 0,
                "hint": _mask_key(active_k),
                "source": "" if not pool else ("file" if name in _from_file else "env"),
                "items": items,
            }


POOL = KeyPoolManager()


def load_keys() -> None:
    """Đưa danh sách key đã lưu vào KeyPoolManager và biến môi trường."""
    POOL.load_from_disk()


def set_key(name: str, value: str | list[str], mode: str = "replace") -> None:
    """Lưu 1 hoặc nhiều key (mỗi dòng 1 key hoặc mảng key). mode='append' để thêm vào danh sách hiện có."""
    POOL.set_keys(name, value, mode=mode)


def remove_key(name: str, index_1based: int) -> None:
    POOL.remove_key(name, index_1based)


def select_key(name: str, index_1based: int) -> None:
    POOL.select_key(name, index_1based)


def key_status() -> dict:
    """Trả về trạng thái danh sách key của mọi nhà cung cấp (ẩn nội dung nhạy cảm, chỉ hiển thị 4 ký tự đầu/cuối)."""
    return {name: POOL.status_of(name) for name in ALLOWED}


def _probe_single_key(name: str, api_key: str, model: str = "", base_url: str = "") -> str:
    """Kiểm tra 1 key: trả về 'ok', 'cooldown', hoặc 'invalid'."""
    try:
        if name == "GEMINI_API_KEY":
            from openai import OpenAI
            from .translate import GEMINI_FALLBACK, GEMINI_HOST
            c = OpenAI(base_url=f"https://{GEMINI_HOST}/v1beta/openai/", api_key=api_key, max_retries=0, timeout=12)
            m = model if (model and model != "gemini-auto") else GEMINI_FALLBACK
            c.chat.completions.create(model=m, messages=[{"role": "user", "content": "hi"}], max_tokens=2, reasoning_effort="none")
            return "ok"
        if name == "ANTHROPIC_API_KEY":
            import anthropic
            c = anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=12)
            c.messages.create(model=model or "claude-opus-5-5", max_tokens=2, messages=[{"role": "user", "content": "hi"}])
            return "ok"
        from openai import OpenAI
        url = base_url or ("https://api.deepseek.com" if name == "DEEPSEEK_API_KEY" else None)
        m = model or ("deepseek-chat" if name == "DEEPSEEK_API_KEY" else "gpt-4o-mini")
        c = OpenAI(base_url=url, api_key=api_key, max_retries=0, timeout=12)
        c.chat.completions.create(model=m, messages=[{"role": "user", "content": "hi"}], max_tokens=2)
        return "ok"
    except Exception as e:
        if is_hard_quota_error(e) or is_auth_error(e):
            return "invalid"
        if is_quota_error(e):
            return "cooldown"
        # Lỗi mạng / timeout / sai URL / 404 / 5xx: không được đánh dấu "ok" giả
        return "error"


def check_keys_status(name: str, model: str = "", base_url: str = "") -> dict:
    """Kiểm tra song song toàn bộ key trong pool của `name` và cập nhật trạng thái (ok / cooldown / invalid / error)."""
    from concurrent.futures import ThreadPoolExecutor

    if name not in ALLOWED:
        raise ValueError(f"Không hỗ trợ khóa {name}")
    keys = POOL.get_keys(name)
    if not keys:
        return {"ok": 0, "cooldown": 0, "invalid": 0, "error": 0, "total": 0}

    with ThreadPoolExecutor(max_workers=min(8, len(keys))) as ex:
        results = list(ex.map(lambda k: _probe_single_key(name, k, model=model, base_url=base_url), keys))

    counts = {"ok": 0, "cooldown": 0, "invalid": 0, "error": 0, "total": len(keys)}
    now = time.time()
    with POOL.lock:
        for k, st in zip(keys, results):
            counts[st] = counts.get(st, 0) + 1
            if st == "ok":
                POOL.cooldown_until[name].pop(k, None)
                POOL.invalid_keys[name].discard(k)
            elif st == "cooldown":
                POOL.invalid_keys[name].discard(k)
                POOL.cooldown_until[name][k] = now + DEFAULT_COOLDOWN_SEC
            elif st == "invalid":
                POOL.cooldown_until[name].pop(k, None)
                POOL.invalid_keys[name].add(k)
            # st == "error": giữ nguyên trạng thái cooldown/invalid trước đó, không xóa lỗi cũ
        # Đưa con trỏ sang key hoạt động đầu tiên nếu key hiện tại không khả dụng
        cur_idx = POOL.index.get(name, 0) % len(keys)
        if results[cur_idx] != "ok":
            for i, st in enumerate(results):
                if st == "ok":
                    POOL.index[name] = i
                    break
        POOL._sync_env(name)
    return counts


def call_with_key_rotation(
    key_name: str,
    fn: Callable[[str], T],
    cooldown_sec: float = DEFAULT_COOLDOWN_SEC,
) -> T:
    """Thực thi hàm gọi AI `fn(api_key)` với cơ chế tự động xoay vòng qua danh sách key:
    Key #1 -> Key #2 -> ... -> Key #N -> quay lại Key #1.
    Khi tất cả các key đều chạm quota, tự động tạm dừng chờ các key hồi lại rồi tiếp tục chạy."""
    if not key_name or key_name not in ALLOWED:
        return fn("")
    waited_cycles = 0
    while True:
        check_cancel()
        idx, api_key, total = POOL.current_key(key_name)
        if not api_key:
            return fn("")
        try:
            result = fn(api_key)
            POOL.mark_success(key_name, api_key)
            return result
        except Exception as e:
            check_cancel()
            if is_hard_quota_error(e) and total > 1:
                nxt = POOL.mark_invalid(key_name, api_key)
                if nxt is not None:
                    continue
                raise
            if is_quota_error(e):
                nxt = POOL.rotate_on_quota(key_name, api_key, cooldown_sec=cooldown_sec, reason=str(e)[:120])
                if nxt is not None:
                    # Đã chuyển sang key tiếp theo trong danh sách -> thử lại ngay lập tức
                    continue
                if POOL.all_invalid(key_name) or waited_cycles >= 1:
                    raise
                waited_cycles += 1
                # Tất cả các key trong danh sách đều đã chạm limit -> tạm dừng đợi hồi quota 1 lượt rồi thử lại
                POOL.wait_for_quota_recovery(key_name, default_wait=cooldown_sec)
                continue
            if is_auth_error(e) and total > 1:
                nxt = POOL.mark_invalid(key_name, api_key)
                if nxt is not None:
                    continue
            raise


def _is_local(url: str) -> bool:
    return any(h in (url or "") for h in ("localhost", "127.0.0.1", "0.0.0.0"))


def translator_ready(tcfg) -> bool:
    """Đã đủ điều kiện gọi nhà cung cấp dịch đang chọn chưa (Google/none và máy chủ local không cần key)."""
    p = tcfg.provider
    if p in ("google", "none"):
        return True
    if p == "offline":
        from .offline import ready
        return ready(tcfg.get("offline_model"))
    if p == "claude":
        kname = tcfg.get("api_key_env") or "ANTHROPIC_API_KEY"
        return bool(POOL.get_keys(kname) or os.environ.get(kname))
    if p == "openai":
        if _is_local(tcfg.get("base_url") or ""):
            return True
        kname = tcfg.get("api_key_env") or "OPENAI_API_KEY"
        return bool(POOL.get_keys(kname) or os.environ.get(kname))
    return True


def test_translator(tcfg) -> str:
    """Gọi thử 1 câu rất ngắn để biết key/model dùng được. Trả về bản dịch, lỗi thì raise."""
    from .translate import make_translator

    tr = make_translator(tcfg)
    if hasattr(tr, "one"):
        return tr.one({"id": 1, "zh": "你好，朋友们"})
    if not hasattr(tr, "json_call"):
        return ""
    schema = {
        "type": "object", "properties": {"text": {"type": "string"}},
        "required": ["text"], "additionalProperties": False,
    }
    res = tr.json_call("Dịch sang tiếng Việt. Trả JSON {\"text\": bản dịch}.", "你好，朋友们", schema, max_tokens=400)
    return str(res.get("text", ""))
