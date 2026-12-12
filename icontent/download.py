"""Tải video theo link (Douyin, Bilibili, Xiaohongshu, Weibo, Kuaishou...) hoặc nhận file có sẵn.

Backend:
  1. yt-dlp  (Bilibili, Douyin*, XiaoHongShu, Weibo, Ixigua, Toutiao, iQiyi, Youku, AcFun, Huya, Douyu, Zhihu...)
     *Douyin: yt-dlp đòi cookie "tươi" -> cấu hình download.cookies_file hoặc cookies_from_browser.
  2. Lệnh ngoài tùy chọn theo nền tảng (download.external), ví dụ lux / f2 / BBDown cho nền tảng
     yt-dlp chưa hỗ trợ (Kuaishou) hoặc khi extractor đang hỏng.
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import re
import shlex
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .util import check_cancel, emit, ffmpeg, find_ffmpeg, log, probe, progress, safe_name, short_hash

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".flv", ".webm", ".avi", ".m4v", ".ts"}

PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "m.youtube.com", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com", "vm.tiktok.com", "vt.tiktok.com"),
    "douyin": ("douyin.com", "iesdouyin.com"),
    "bilibili": ("bilibili.com", "b23.tv"),
    "kuaishou": ("kuaishou.com", "gifshow.com"),
    "xiaohongshu": ("xiaohongshu.com", "xhslink.com"),
    "weibo": ("weibo.com", "weibo.cn"),
    "xigua": ("ixigua.com",),
    "toutiao": ("toutiao.com",),
}
SHORT_HOSTS = ("v.douyin.com", "b23.tv", "v.kuaishou.com", "xhslink.com", "t.cn", "vm.tiktok.com", "vt.tiktok.com")


def is_youtube_shorts(url: str, info: dict | None = None) -> bool:
    """Kiểm tra có phải YouTube Shorts không (theo đường dẫn /shorts/ hoặc thời lượng <= 65s khung dọc)."""
    u = urlparse(extract_url(url))
    if "/shorts/" in (u.path or "").lower():
        return True
    if info:
        dur = float(info.get("duration") or 0)
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if 0 < dur <= 65 and w > 0 and h > w:
            return True
    return False


def _youtube_url(url: str) -> str:
    """Chuẩn hóa link YouTube (watch?v=, youtu.be/, /shorts/). Giữ nguyên /shorts/ để nhận diện video ngắn."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if host.endswith("youtu.be"):
        vid = u.path.strip("/").split("/")[0]
        if re.fullmatch(r"[0-9A-Za-z_-]{11}", vid):
            return f"https://www.youtube.com/watch?v={vid}"
        return url
    m_shorts = re.search(r"/shorts/([0-9A-Za-z_-]{11})", u.path)
    if m_shorts:
        return f"https://www.youtube.com/shorts/{m_shorts.group(1)}"
    q = parse_qs(u.query)
    vid = (q.get("v") or [""])[0]
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", vid):
        return f"https://www.youtube.com/watch?v={vid}"
    return url


def extract_url(text: str) -> str:
    """Lấy link từ chuỗi chia sẻ kiểu '7.43 复制打开抖音，看看【...】 https://v.douyin.com/xxxx/ ...'."""
    m = re.search(r"https?://[^\s\u3000-\u303f\uff00-\uffef\u4e00-\u9fff\"'<>]+", text)
    return m.group(0).rstrip(".,;)") if m else text.strip()


def extract_share_title(text: str) -> str:
    """Trích xuất tiêu đề tiếng Trung từ chuỗi chia sẻ Douyin (nếu người dùng dán nguyên câu chia sẻ từ app/web)."""
    s = re.sub(r"https?://\S+", "", text or "").strip()
    if not s or s.startswith("http"):
        return ""
    # Loại bỏ mã chia sẻ đầu dòng kiểu "1.02 VYM:/ 08/18 m@d.nq :8pm " hoặc "7.43 复制打开抖音，看看"
    s = re.sub(r"^\s*[\d.]+\s+[A-Za-z0-9@/:._\s-]+?(?=[\u4e00-\u9fff#【])", "", s)
    s = re.sub(r"^.*?复制打开抖音[，,\s]*(?:看看)?", "", s)
    s = re.sub(r"复制此链接.*$", "", s)
    return s.strip()[:200]


DOUYIN_SNAPTIK_MIRRORS = (
    ("https://snapdouyin.app/", "https://snapdouyin.app/wp-json/mx-downloader/video-data/"),
    ("https://unduhtiktok.com/en/douyin/", "https://unduhtiktok.com/wp-json/mx-downloader/video-data/"),
)


def download_douyin_douyinvid(url: str, dst_mp4: Path, raw_text: str = "", proxy: str = "") -> dict:
    """Tải video Douyin không logo qua DouyinVid API (không cần cookie, vượt qua lỗi 403/a_bogus của yt-dlp)."""
    m_id = re.search(r"/video/(\d+)", url)
    vid = m_id.group(1) if m_id else short_hash(url)
    share_title = extract_share_title(raw_text)

    handlers: list = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)

    check_cancel()
    req_api = urllib.request.Request(
        "https://douyinvid.com/api/download",
        data=json.dumps({"url": url}).encode("utf-8"),
        headers={
            "User-Agent": UA,
            "Content-Type": "application/json",
            "Origin": "https://douyinvid.com",
            "Referer": "https://douyinvid.com/",
        },
    )
    with opener.open(req_api, timeout=25) as r_api:
        res = json.loads(r_api.read().decode("utf-8", errors="ignore"))

    if not res.get("ok") or not isinstance(res.get("data"), dict):
        raise RuntimeError(str(res.get("error") or res.get("message") or "DouyinVid không phân tích được video"))

    data = res["data"]
    dl = data.get("downloads") or {}
    candidates = [str(dl[k]) for k in ("hd", "sd", "noWatermark", "video", "watermark") if dl.get(k)]
    if not candidates:
        raise RuntimeError("DouyinVid không trả về link MP4")

    api_title = str(data.get("title") or "").strip()
    if share_title and (not api_title or api_title.startswith("#")):
        title = share_title
    else:
        title = api_title or share_title or f"douyin_{vid}"
    author = data.get("author") or {}
    uploader = str(author.get("nickname") or author.get("uniqueId") or "")

    log("download", f"[douyin] Tải qua DouyinVid API: {title[:70]} ...")
    emit("note", msg="Đang tải từ Douyin (0%)")

    tmp_part = dst_mp4.with_suffix(".part.mp4")
    last_err: Exception | None = None
    for dl_url in candidates:
        check_cancel()
        try:
            req_dl = urllib.request.Request(dl_url, headers={"User-Agent": UA})
            with opener.open(req_dl, timeout=60) as r_dl:
                ctype = (r_dl.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    raise RuntimeError(f"CDN trả về HTML ({ctype})")
                clen = int(r_dl.headers.get("Content-Length") or 0)
                downloaded = 0
                last_pct = -1
                with open(tmp_part, "wb") as fp:
                    while True:
                        check_cancel()
                        chunk = r_dl.read(256 * 1024)
                        if not chunk:
                            break
                        fp.write(chunk)
                        downloaded += len(chunk)
                        if clen > 0:
                            frac = max(0.0, min(1.0, downloaded / clen))
                            progress("download", frac)
                            pct = int(frac * 100)
                            if pct != last_pct and (pct % 5 == 0 or pct == 100):
                                last_pct = pct
                                emit("note", msg=f"Đang tải từ Douyin ({pct}%)")

            if tmp_part.exists() and tmp_part.stat().st_size > 10_000:
                _to_mp4(tmp_part, dst_mp4)
                tmp_part.unlink(missing_ok=True)
                progress("download", 1.0)
                return {
                    "id": str(data.get("id") or vid),
                    "title": title,
                    "description": api_title or title,
                    "uploader": uploader,
                    "thumbnail": str(data.get("cover") or ""),
                }
        except Exception as dl_e:
            last_err = dl_e
            tmp_part.unlink(missing_ok=True)
            continue

    raise RuntimeError(f"DouyinVid API không tải được {url}: {last_err}")


def download_douyin_snaptik(url: str, dst_mp4: Path, raw_text: str = "", proxy: str = "") -> dict:
    """Tải video Douyin không logo theo cơ chế SnapTik Douyin / UnduhTikTok (mx-downloader API).
    Hoạt động độc lập không cần cookie của người dùng và vượt qua lỗi chặn chữ ký a_bogus của yt-dlp."""
    m_id = re.search(r"/video/(\d+)", url)
    vid = m_id.group(1) if m_id else short_hash(url)
    share_title = extract_share_title(raw_text)

    handlers: list = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))

    last_err: Exception | None = None
    for home_url, api_url in DOUYIN_SNAPTIK_MIRRORS:
        check_cancel()
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(*handlers, urllib.request.HTTPCookieProcessor(cj))
        origin = f"{urlparse(home_url).scheme}://{urlparse(home_url).netloc}"
        try:
            req_home = urllib.request.Request(home_url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
            with opener.open(req_home, timeout=15) as r_home:
                html = r_home.read().decode("utf-8", errors="ignore")
            m_tok = re.search(r'id="token"[^>]+value="([^"]+)"|name="token"[^>]+value="([^"]+)"', html)
            if not m_tok:
                continue
            token = m_tok.group(1) or m_tok.group(2)

            b_url = base64.b64encode(url.encode("utf-8")).decode("ascii")
            b_salt = base64.b64encode(b"aio-dl").decode("ascii")
            sig_hash = f"{b_url}{len(url) + 1000}{b_salt}"

            body = urllib.parse.urlencode({"url": url, "token": token, "hash": sig_hash}).encode("utf-8")
            req_api = urllib.request.Request(
                api_url,
                data=body,
                headers={
                    "User-Agent": UA,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": origin,
                    "Referer": home_url,
                },
            )
            with opener.open(req_api, timeout=25) as r_api:
                res = json.loads(r_api.read().decode("utf-8", errors="ignore"))

            medias = res.get("medias") or []
            if not medias or res.get("error"):
                raise RuntimeError(str(res.get("error") or "Không tìm thấy luồng video Douyin"))

            # Lọc các luồng MP4 có hình + tiếng, ưu tiên không watermark
            mp4_list = [
                m for m in medias
                if str(m.get("extension") or "").lower() == "mp4"
                and m.get("videoAvailable", True) is not False
                and m.get("url")
            ]
            if not mp4_list:
                mp4_list = [m for m in medias if m.get("url")]

            def _rank_media(m: dict) -> tuple[int, int]:
                q = str(m.get("quality") or "").lower()
                sz = int(m.get("size") or 0)
                if "watermark" in q:
                    return (9, sz)
                # Nếu có bản "hd" tiêu chuẩn (1080p H.264) và bản "hd ⭐" quá nặng (> 220MB), ưu tiên "hd" để tải nhanh gấp 5 lần
                if q == "hd":
                    return (0, sz)
                if "hd" in q:
                    return (1 if sz > 220 * 1024 * 1024 else 0, sz)
                if "sd" in q:
                    return (2, sz)
                return (3, sz)

            mp4_list.sort(key=_rank_media)

            api_title = str(res.get("title") or "").strip()
            if share_title and (not api_title or api_title.startswith("#")):
                title = share_title
            else:
                title = api_title or share_title or f"douyin_{vid}"

            log("download", f"[douyin] Tải qua SnapTik Douyin API: {title[:70]} ...")
            emit("note", msg="Đang tải từ Douyin (0%)")

            tmp_part = dst_mp4.with_suffix(".part.mp4")
            for m in mp4_list:
                check_cancel()
                dl_url = str(m["url"])
                if "bandwidth_saving=" not in dl_url:
                    dl_url += ("&" if "?" in dl_url else "?") + "bandwidth_saving=1"
                try:
                    # Tuyệt đối không gửi Referer của snapdouyin sang CDN của Douyin (zjcdn / douyinvod sẽ chặn 403 nếu có Referer lạ)
                    req_dl = urllib.request.Request(dl_url, headers={"User-Agent": UA})
                    with opener.open(req_dl, timeout=60) as r_dl:
                        ctype = (r_dl.headers.get("Content-Type") or "").lower()
                        clen = int(r_dl.headers.get("Content-Length") or m.get("size") or 0)
                        if "text/html" in ctype and clen == 0:
                            # Fallback nếu không hỗ trợ bandwidth_saving redirect
                            req_dl2 = urllib.request.Request(str(m["url"]), headers={"User-Agent": UA})
                            r_dl = opener.open(req_dl2, timeout=60)
                            clen = int(r_dl.headers.get("Content-Length") or m.get("size") or 0)

                        downloaded = 0
                        last_pct = -1
                        with open(tmp_part, "wb") as fp:
                            while True:
                                check_cancel()
                                chunk = r_dl.read(256 * 1024)
                                if not chunk:
                                    break
                                fp.write(chunk)
                                downloaded += len(chunk)
                                if clen > 0:
                                    frac = max(0.0, min(1.0, downloaded / clen))
                                    progress("download", frac)
                                    pct = int(frac * 100)
                                    if pct != last_pct and (pct % 5 == 0 or pct == 100):
                                        last_pct = pct
                                        emit("note", msg=f"Đang tải từ Douyin ({pct}%)")

                    if tmp_part.exists() and tmp_part.stat().st_size > 10_000:
                        _to_mp4(tmp_part, dst_mp4)
                        tmp_part.unlink(missing_ok=True)
                        progress("download", 1.0)
                        return {
                            "id": vid,
                            "title": title,
                            "description": api_title or title,
                            "uploader": "",
                            "thumbnail": res.get("thumbnail") or "",
                        }
                except Exception as dl_e:
                    last_err = dl_e
                    tmp_part.unlink(missing_ok=True)
                    continue
        except Exception as e:
            last_err = e
            continue

    raise RuntimeError(f"SnapTik Douyin API không tải được {url}: {last_err}")


def platform_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for name, hosts in PLATFORMS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name
    return "web"


def resolve_short(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host not in SHORT_HOSTS:
        return url
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="GET")
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.geturl()


def normalize_url(url: str) -> str:
    url = resolve_short(extract_url(url))
    plat = platform_of(url)
    if plat == "youtube":
        return _youtube_url(url)
    elif plat == "douyin":
        # /video/ID, /note/ID, ?modal_id=ID, iesdouyin.com/share/video/ID
        q = parse_qs(urlparse(url).query)
        vid = (q.get("modal_id") or q.get("aweme_id") or [None])[0]
        if not vid:
            m = re.search(r"/(?:video|note|slides)/(\d{8,})", url)
            vid = m.group(1) if m else None
        if vid:
            return f"https://www.douyin.com/video/{vid}"
    elif plat == "bilibili":
        url = _bilibili_url(url)
    return url


def _bilibili_url(url: str) -> str:
    """Link Bilibili về dạng chuẩn www.bilibili.com/video/<BV|av>. Link khách dán hay có thêm đoạn ngôn ngữ (/vi/video/, /en/video/
    khi trình duyệt dịch trang) và mã theo dõi (?trackid=, ?spm_id_from=): yt-dlp không nhận ra là Bilibili, tải về trang HTML
    rồi báo "The extracted extension ('html') is unusual". Giữ ?p= (tập mấy của video nhiều phần)."""
    u = urlparse(url)
    if (u.hostname or "").lower().endswith("b23.tv"):
        return url
    q = parse_qs(u.query)
    m = re.search(r"/(?:[a-z]{2}(?:[-_][a-z]{2,4})?/)?video/(BV[0-9A-Za-z]{10}|av\d+)", u.path, re.I)
    vid = m.group(1) if m else (q.get("bvid") or [""])[0]
    if not re.fullmatch(r"BV[0-9A-Za-z]{10}|av\d+", vid or "", re.I):
        return url
    vid = ("BV" + vid[2:]) if vid[:2].lower() == "bv" else ("av" + vid[2:])
    page = (q.get("p") or [""])[0]
    return f"https://www.bilibili.com/video/{vid}/" + (f"?p={page}" if page.isdigit() and page != "1" else "")


# --------------------------------------------------------------------------- main entry

def fetch(src: str, cfg, force: bool = False) -> Path:
    """Tải/nhận nguồn, trả về thư mục job chứa source.mp4 + meta.json. force=True: tải lại."""
    work = Path(cfg.work_dir)
    work.mkdir(parents=True, exist_ok=True)

    p = Path(src.strip().strip('"'))
    if p.is_dir() and (p / "meta.json").exists():          # chạy lại job cũ
        meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
        if not (force and str(meta.get("source", "")).startswith("http")):
            return p
        src = meta["source"]
    elif p.is_file() and p.suffix.lower() in VIDEO_EXT:
        return _from_local(p, work)

    url = normalize_url(src)
    plat = platform_of(url)
    ext_cmd = (cfg.download.external or {}).get(plat)
    if ext_cmd:
        return _from_external(url, plat, ext_cmd, work, cfg, force)
    return _from_ytdlp(url, plat, work, cfg, force, raw_src=src)


def _clear(job: Path) -> None:
    for f in ("source.mp4", "meta.json"):
        (job / f).unlink(missing_ok=True)


def _write_meta(job: Path, meta: dict) -> None:
    info = probe(job / "source.mp4")
    meta.update({k: info[k] for k in ("duration", "width", "height", "has_audio")})
    (job / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _to_mp4(src: Path, dst: Path) -> None:
    if src.suffix.lower() == ".mp4":
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
    else:
        ffmpeg(["-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", dst])


def _from_local(p: Path, work: Path) -> Path:
    job = work / f"local_{safe_name(p.stem, 40)}_{short_hash(str(p.resolve()), str(p.stat().st_size))[:6]}"
    job.mkdir(exist_ok=True)
    if not (job / "source.mp4").exists():
        log("download", f"Dùng file có sẵn: {p}")
        _to_mp4(p, job / "source.mp4")
    if not (job / "meta.json").exists():
        _write_meta(job, {"source": str(p.resolve()), "platform": "local", "id": p.stem, "title": p.stem, "description": ""})
    return job


def _make_hook(plat: str = ""):
    last_pct = [-1]

    def _hook(d: dict) -> None:
        check_cancel()
        if d.get("status") == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate")
            if tot:
                frac = max(0.0, min(1.0, d.get("downloaded_bytes", 0) / tot))
                progress("download", frac)
                pct = int(frac * 100)
                if pct != last_pct[0] and (pct % 5 == 0 or pct == 100):
                    last_pct[0] = pct
                    label = "YouTube" if plat == "youtube" else (plat.capitalize() if plat else "video")
                    emit("note", msg=f"Đang tải từ {label} ({pct}%)")

    return _hook


def _backoff(n: int) -> float:
    """Chờ giữa các lần thử lại: 5 lần thử liền nhau trong một giây vô ích với máy chủ đang bận (HTTP 503)."""
    return min(2.0 ** n, 20.0)


def _ytdlp_opts(cfg, plat: str = "") -> dict:
    from .fixes import cookie_file_for
    d = cfg.download
    ff, _ = find_ffmpeg(cfg.ffmpeg)
    h = int(d.max_height)
    opts = {
        # "res" của yt-dlp = cạnh ngắn -> video dọc 1080x1920 vẫn được tính là 1080p
        "format": "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b",
        "format_sort": [f"res:{h}", "vcodec:h264", "acodec:aac"],
        "merge_output_format": "mp4",
        "ffmpeg_location": str(Path(ff).parent),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 3,
        "socket_timeout": 30,
        "retry_sleep_functions": {"http": _backoff, "fragment": _backoff, "extractor": _backoff},
        "progress_hooks": [_make_hook(plat)],
    }
    cookies = cookie_file_for(plat, cfg)
    if cookies:
        opts["cookiefile"] = cookies
    elif d.cookies_from_browser and plat != "youtube":
        opts["cookiesfrombrowser"] = (d.cookies_from_browser,)
    if d.proxy:
        opts["proxy"] = d.proxy
    return opts


def _from_ytdlp(url: str, plat: str, work: Path, cfg, force: bool = False, raw_src: str = "") -> Path:
    if plat == "douyin":
        m_id = re.search(r"/video/(\d+)", url)
        vid = m_id.group(1) if m_id else short_hash(url)
        job = work / f"douyin_{safe_name(vid, 40)}"
        job.mkdir(exist_ok=True)
        if force:
            _clear(job)
        if not (job / "source.mp4").exists() or not (job / "meta.json").exists():
            info = None
            for name, fn in (("DouyinVid", download_douyin_douyinvid), ("SnapTik Douyin", download_douyin_snaptik)):
                try:
                    info = fn(url, job / "source.mp4", raw_text=raw_src, proxy=cfg.download.proxy or "")
                    break
                except Exception as dy_err:
                    log("download", f"{name} API lỗi ({dy_err}), thử nguồn tiếp theo...")
            if info is not None:
                _write_meta(job, {
                    "source": url,
                    "platform": "douyin",
                    "id": vid,
                    "title": info.get("title") or "",
                    "description": (info.get("description") or "")[:1000],
                    "uploader": info.get("uploader") or "",
                    "is_shorts": False,
                })
                return job

    import yt_dlp
    from yt_dlp.utils import DownloadError

    opts = _ytdlp_opts(cfg, plat)
    info = _extract(yt_dlp, DownloadError, url, plat, opts)

    vid = str(info.get("id") or short_hash(url))
    job = work / f"{plat}_{safe_name(vid, 40)}"
    job.mkdir(exist_ok=True)
    if force:
        _clear(job)
    if not (job / "source.mp4").exists():
        log("download", f"[{plat}] {info.get('title', '')[:70]}  ({info.get('duration') or '?'}s) ...")
        opts["outtmpl"] = str(job / "dl.%(ext)s")
        for attempt in range(3):
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.process_ie_result(info, download=True)
                break
            except DownloadError as e:
                msg = str(e)
                if opts.get("cookiesfrombrowser") and any(k in msg.lower() for k in ("cookie database", "could not copy", "dpapi", "permission denied")):
                    opts.pop("cookiesfrombrowser", None)
                    continue
                if attempt == 2 or not SERVER_BUSY.search(str(e)):
                    raise
                # máy chủ video bận/chặn tạm thời: chờ rồi xin link tải mới (link cũ có hạn dùng, có khi trỏ vào máy chủ khác)
                wait = 20 * (attempt + 1)
                log("download", f"Máy chủ {plat} báo bận ({_short_err(e)}), chờ {wait} giây rồi thử lại ...")
                _sleep(wait)
                for f in job.glob("dl.*"):
                    f.unlink(missing_ok=True)
                info = _extract(yt_dlp, DownloadError, url, plat, opts)
        got = sorted((f for f in job.glob("dl.*") if f.suffix.lower() in VIDEO_EXT), key=lambda f: f.stat().st_size)
        if not got:
            raise RuntimeError("yt-dlp chạy xong nhưng không thấy file video")
        _to_mp4(got[-1], job / "source.mp4")
        for f in job.glob("dl.*"):
            f.unlink(missing_ok=True)
    if not (job / "meta.json").exists():
        _write_meta(job, {
            "source": url, "platform": plat, "id": vid,
            "title": info.get("title") or "", "description": (info.get("description") or "")[:1000],
            "uploader": info.get("uploader") or "",
            "is_shorts": is_youtube_shorts(url, info) if plat == "youtube" else False,
        })
    return job


SERVER_BUSY = re.compile(r"HTTP Error 5\d\d|Service Unavailable|Bad Gateway|Gateway Time-?out", re.I)


def _short_err(e) -> str:
    return re.sub(r"^ERROR:\s*", "", str(e).strip().splitlines()[0])[:120]


def _sleep(sec: float) -> None:
    end = time.time() + sec
    while time.time() < end:
        check_cancel()
        time.sleep(max(0.0, min(1.0, end - time.time())))


def _extract(yt_dlp, DownloadError, url: str, plat: str, opts: dict) -> dict:
    """Đọc thông tin video (chưa tải). Lỗi quen thì đổi thành câu dễ hiểu, giao diện còn gắn thêm nút sửa (fixes.py)."""
    info = None
    for attempt in range(3):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            break
        except Exception as e:
            msg = str(e)
            if opts.get("cookiesfrombrowser") and any(k in msg.lower() for k in ("cookie database", "could not copy", "dpapi", "permission denied")):
                opts.pop("cookiesfrombrowser", None)
                log("download", "Trình duyệt đang mở khóa cơ sở dữ liệu cookie -> Tự động tải không qua cookie trình duyệt...")
                continue
            if not isinstance(e, DownloadError):
                raise RuntimeError(f"yt-dlp không tải được {url}: {msg}") from e
            if plat == "douyin" and "cookies" in msg.lower():
                lead = ("Douyin không nhận cookie đã nạp (cookie cũ, hoặc xuất lúc trang chưa tải xong). " if opts.get("cookiefile")
                        else "Douyin yêu cầu cookie của trình duyệt. ")
                raise RuntimeError(lead + "Trong Studio: bấm Thêm cookie Douyin ở thẻ lỗi. Dòng lệnh: --cookies cookies.txt\n"
                                   f"Chi tiết: {msg}") from e
            if plat == "youtube" and attempt < 2 and not opts.get("cookiefile") and "extractor_args" not in opts:
                # Thử lại với player_client ios/web nếu YouTube chặn mặc định
                opts.setdefault("extractor_args", {})["youtube"] = {"player_client": ["ios", "web"]}
                continue
            if plat == "youtube" and ("sign in" in msg.lower() or "bot" in msg.lower() or "age" in msg.lower()):
                raise RuntimeError(
                    "YouTube yêu cầu xác thực (chặn bot hoặc giới hạn độ tuổi). "
                    "Hãy cấu hình file cookies.txt trong mục Cài đặt → Tải xuống.\n"
                    f"Chi tiết: {msg}"
                ) from e
            if attempt == 0 and SERVER_BUSY.search(msg):
                log("download", f"Máy chủ {plat} báo bận ({_short_err(e)}), chờ 15 giây rồi thử lại ...")
                _sleep(15)
                continue
            raise RuntimeError(f"yt-dlp không tải được {url}: {msg}") from e

    if info.get("_type") == "playlist":
        entries = [e for e in info.get("entries") or [] if e]
        if not entries:
            raise RuntimeError("Link là playlist rỗng")
        log("download", f"Link là playlist ({len(entries)} video) — chỉ lấy video đầu. Dùng links.txt để chạy nhiều video.")
        info = entries[0]
    if plat != "web" and str(info.get("extractor_key") or info.get("extractor") or "").lower() == "generic":
        # trang của nền tảng quen mà yt-dlp chỉ đọc như trang web thường: link không trỏ tới video (hoặc là kiểu link mới)
        raise RuntimeError(f"Không thấy video trong link này: {url}\n"
                           "Mở đúng video, bấm Chia sẻ → Sao chép liên kết rồi dán lại.")
    return info


def _from_external(url: str, plat: str, cmd_tpl: str, work: Path, cfg, force: bool = False) -> Path:
    m = re.search(r"(\d{8,}|BV[0-9A-Za-z]{10})", url)
    vid = m.group(1) if m else short_hash(url)
    job = work / f"{plat}_{vid}"
    job.mkdir(exist_ok=True)
    if force:
        _clear(job)
    if not (job / "source.mp4").exists():
        raw = job / "raw"
        raw.mkdir(exist_ok=True)
        from .fixes import cookie_file_for
        cmd = cmd_tpl.format(url=url, dir=str(raw), cookies=cookie_file_for(plat, cfg))
        log("download", f"[{plat}] lệnh ngoài: {cmd}")
        r = subprocess.run(shlex.split(cmd, posix=False), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"Lệnh tải ngoài lỗi:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
        vids = sorted((f for f in raw.rglob("*") if f.suffix.lower() in VIDEO_EXT), key=lambda f: f.stat().st_size)
        if not vids:
            raise RuntimeError(f"Lệnh ngoài không tạo ra file video trong {raw}")
        _to_mp4(vids[-1], job / "source.mp4")
        shutil.rmtree(raw, ignore_errors=True)
    if not (job / "meta.json").exists():
        _write_meta(job, {"source": url, "platform": plat, "id": vid, "title": vid, "description": ""})
    return job
