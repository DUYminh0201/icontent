# TÀI LIỆU ĐẶC TẢ KỸ THUẬT HỆ THỐNG (SYSTEM SPECIFICATION) — iContent v0.1.0

Tài liệu này là bản kiểm toán và bóc tách 100% mã nguồn của ứng dụng **iContent** tại `C:\iContent`, phục vụ tái xây dựng (rebuild) toàn bộ hệ thống từ con số 0 mà không cần tham chiếu lại mã nguồn gốc.

---

## PHẦN 1: MÔ HÌNH HỆ THỐNG & CƠ CHẾ KHỞI ĐỘNG (SYSTEM BOOTSTRAP)

### 1. Entry Point & Lifecycle

#### 1.1. Các Điểm Khởi Động (Entry Points) từ Hệ điều hành Windows
Ứng dụng cung cấp 4 điểm vào cấp hệ điều hành và Python package:

1. **[iContent Studio.cmd](file:///C:/iContent/iContent%20Studio.cmd) (Khởi chạy chế độ Desktop App không cửa sổ console)**:
   - Thiết lập thư mục làm việc về `%~dp0` (`C:\iContent\`).
   - Dò tìm trình thông dịch Python ưu tiên theo thứ tự:
     1. `%~dp0python\pythonw.exe` (Bản đóng gói Portable).
     2. `%~dp0.venv\Scripts\pythonw.exe` (Môi trường ảo `.venv` cài qua `setup.ps1`).
   - Nếu tồn tại `pythonw.exe`: thực thi bất đồng bộ `start "" "<PYW>" -m icontent studio --app` và thoát ngay với mã `0`.
   - Nếu không tìm thấy `pythonw.exe`: bật `chcp 65001`, kiểm tra `%~dp0.venv\Scripts\python.exe` hoặc `python` trên `PATH`; nếu chưa có thì tự động gọi `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"`, sau đó chạy `python -m icontent studio --app`.

2. **[icontent.cmd](file:///C:/iContent/icontent.cmd) (Wrapper CLI)**:
   - Bật `chcp 65001 >nul`.
   - Ưu tiên gọi:
     1. `%~dp0python\python.exe -m icontent %*`
     2. `%~dp0.venv\Scripts\python.exe -m icontent %*`
     3. `python -m icontent %*`

3. **[Cai dat iContent.cmd](file:///C:/iContent/Cai%20dat%20iContent.cmd) & [setup.ps1](file:///C:/iContent/setup.ps1) (Trình cài đặt môi trường)**:
   - `Cai dat iContent.cmd` gọi `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"`.
   - `setup.ps1` thực hiện tuần tự 4 bước:
     - **Bước [1/4] Python 3.11**: Kiểm tra `py -3.11` hoặc `python` (phiên bản `3.10 <= ver <= 3.12`). Nếu thiếu, gọi `winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements`.
     - **Bước [2/4] FFmpeg**: Kiểm tra `ffmpeg -version`. Nếu thiếu, gọi `winget install -e --id Gyan.FFmpeg --scope user`. Nếu FFmpeg không có bộ lọc `subtitles` (libass), tải bản `ffmpeg-release-essentials.zip` từ `https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip` vào `%LOCALAPPDATA%\iContent\ffmpeg\bin` và thêm vào `User PATH`.
     - **Bước [3/4] Môi trường ảo `.venv` & Packages**: Tạo `.venv`, nâng cấp `pip`, phát hiện GPU NVIDIA qua `nvidia-smi` (nếu có thì cài `torch==2.6.0 torchvision==0.21.0 torchaudio==2.6.0` từ `https://download.pytorch.org/whl/cu124` và `onnxruntime-gpu`), cài đặt `requirements.txt -c constraints.txt`, cài đặt `vieNeu-TTS --no-deps` cùng `phonemizer>=3.3.0 neucodec>=0.0.4 librosa>=0.11.0 perth>=1.0.1`, và cài đặt eSpeak NG (`winget install -e --id eSpeak-NG.eSpeak-NG`, nếu lỗi thì tải MSI `espeak-ng-X64.msi` từ GitHub `espeak-ng/espeak-ng/releases/download/1.51/`).
     - **Bước [4/4] Khởi tạo cấu hình & Shortcut**: Copy `config.example.yaml` sang `config.yaml` (nếu chưa có), tạo shortcut `iContent Studio.lnk` trên Desktop trỏ vào `wscript.exe` hoặc `iContent Studio.cmd` với icon `icontent\web\static\icon.ico`.

4. **[icontent/__main__.py](file:///C:/iContent/icontent/__main__.py) -> [icontent/cli.py](file:///C:/iContent/icontent/cli.py)**:
   - Hàm `main()` trong `icontent/cli.py`:
     1. Gọi `_ensure_utf8()` để ép `sys.stdout` và `sys.stderr` sang encoding `utf-8` với `errors="replace"`.
     2. Gọi `keys_mod.export_to_env()` từ [icontent/keys.py](file:///C:/iContent/icontent/keys.py) để đọc `keys.json` và đẩy các API key (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `TOGETHER_API_KEY`, `FAL_KEY`, `REPLICATE_API_TOKEN`, `HF_TOKEN`) vào `os.environ` (chỉ gán nếu biến môi trường đó chưa có sẵn trong `os.environ`).
     3. Khởi tạo `argparse.ArgumentParser(prog="icontent")` với các subcommands:
        - `run`: Chạy pipeline đầy đủ cho 1 URL hoặc file video cục bộ.
        - `batch`: Chạy hàng loạt từ file danh sách.
        - `resume`: Chạy tiếp 1 job trong `workspace/<job_id>` từ stage chỉ định (`download`, `asr`, `translate`, `tts`, `render`).
        - `jobs`: Liệt kê các job trong `workspace/`.
        - `doctor`: Kiểm tra hệ thống (FFmpeg, NVENC, CUDA, OCR, Speakers, Separator, Offline AI).
        - `voices`: Liệt kê giọng đọc Edge TTS và VieNeu TTS.
        - `studio`: Khởi chạy Web Server + giao diện phòng thu (`cmd_studio`).
     4. Khi không truyền tham số dòng lệnh nào (`args.cmd is None`), mặc định gắn `args.cmd = "studio"`, `args.host = "127.0.0.1"`, `args.port = 8765`, `args.no_browser = False`, `args.app = False`.

#### 1.2. Trình tự Khởi động Chế độ Studio (`cmd_studio` -> `appwin.py` -> `web/server.py`)
Khi chạy `icontent studio` (có hoặc không có `--app`):
1. **Nạp cấu hình (`load_config`)**: Đọc `config.yaml` và hợp nhất đệ quy (`_deep_merge`) với `DEFAULTS` trong [icontent/config.py](file:///C:/iContent/icontent/config.py).
2. **Nếu có cờ `--app`** ([icontent/appwin.py](file:///C:/iContent/icontent/appwin.py) -> `run_app(cfg, host="127.0.0.1", port=8765)`):
   - Gọi `_redirect_stdio_if_windowless()`: nếu chạy bằng `pythonw.exe` (`sys.stdout` hoặc `sys.stderr` là `None` hoặc không có `fileno`), chuyển hướng stdout/stderr vào `%LOCALAPPDATA%\iContent\studio.log` (xoay vòng sang `studio.prev.log` nếu vượt quá `2_000_000` bytes).
   - **Kiểm tra Single-Instance (`_existing_studio_alive`)**: Gửi `GET http://127.0.0.1:{port}/api/status` (timeout `0.8s`). Nếu server đã chạy và phản hồi JSON có key `"ffmpeg"`, mở cửa sổ trình duyệt trỏ thẳng vào `http://127.0.0.1:{port}` rồi kết thúc tiến trình mới (`return`).
   - **Chọn cổng rảnh (`_pick_port`)**: Thử `bind(("127.0.0.1", 8765))`. Nếu cổng `8765` bận bởi ứng dụng khác, gọi `s.bind(("127.0.0.1", 0))` để hệ điều hành cấp cổng ngẫu nhiên.
   - **Hiển thị Splash Screen ngay lập tức**: Dò tìm trình duyệt Chromium cục bộ (`msedge.exe`, `chrome.exe`, `brave.exe`) qua Registry `HKCU`/`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\` và các thư mục `Program Files`, `Program Files (x86)`, `%LOCALAPPDATA%`. Tạo bản tạm của [icontent/web/static/splash.html](file:///C:/iContent/icontent/web/static/splash.html) tại `%LOCALAPPDATA%\iContent\Runtime\splash.html`, thay thế `http://127.0.0.1:8765` bằng URL thực tế `http://{host}:{port}`, và mở cửa sổ `--app=<file:///.../splash.html>` với profile riêng tại `%LOCALAPPDATA%\iContent\AppWindow` (`--user-data-dir=... --window-size=1440,900 --no-first-run --no-default-browser-check --disable-features=Translate`).
   - `splash.html` poll `http://{host}:{port}/api/status` mỗi `180ms`; ngay khi nhận được HTTP 200 (`r.ok`), tự động chuyển hướng `location.replace(target)` vào giao diện chính.
   - **Khởi tạo FastAPI App (`create_app(cfg, auto_exit=True)`)**:
     - Tạo đối tượng `Studio(cfg)`:
       - Nạp lại `keys_mod.export_to_env()`.
       - Khởi tạo `self.items: dict[str, QueueItem] = {}`, `self.lock = threading.Lock()`, `self._work = threading.Event()`.
       - Khởi tạo các kho lưu trữ singleton:
         - `self.trends = Trends(cfg)` ([icontent/trends.py](file:///C:/iContent/icontent/trends.py))
         - `self.title_tr = TitleTranslator(cfg)` ([icontent/trends.py](file:///C:/iContent/icontent/trends.py))
         - `self.stories = StoryStore(cfg)` ([icontent/story.py](file:///C:/iContent/icontent/story.py))
         - `self.workflows = WorkflowStore(cfg)` ([icontent/workflow.py](file:///C:/iContent/icontent/workflow.py))
         - `self.merges = MergeStore(cfg)` ([icontent/montage.py](file:///C:/iContent/icontent/montage.py))
       - Khởi chạy luồng nền `threading.Thread(target=self._worker, daemon=True, name="icontent-worker")`.
     - Đăng ký HTTP Middleware `same_origin_only(request, call_next)`:
       1. Kiểm tra `Host` header (khi `app.state.check_host == True`): hostname phải thuộc `("127.0.0.1", "localhost", "::1", "editor.localhost")`, nếu khác trả về `403 Forbidden`.
       2. Phân tách cô lập cho `editor.localhost` (`editor.is_editor_host(host)`):
          - Nếu path không bắt đầu bằng `/api/`: phục vụ tài nguyên tĩnh từ `icontent/web/editor/` kèm cặp header cô lập bộ nhớ bắt buộc cho WebCodecs/SharedArrayBuffer: `Cross-Origin-Opener-Policy: same-origin` và `Cross-Origin-Embedder-Policy: credentialless`.
          - Nếu path bắt đầu bằng `/api/` nhưng không bắt đầu bằng `/api/editor/`: trả về `403 Forbidden`.
       3. Cập nhật `app.state.last_seen = time.time()` cho mọi request `/api/*` (ngoại trừ `/api/ui/bye`).
       4. Kiểm tra khóa bản quyền (`license_mod.locked()`): Nếu request vào `/api/*` (trừ `/api/license`, `/api/about`, `/api/ui/ping`, `/api/ui/bye`) và bản quyền bị khóa, trả về `403` kèm payload `{"detail": ..., "license": license_mod.public_state()}`.
       5. Kiểm tra chống CSRF qua `Origin` header cho các phương thức ngoài `("GET", "HEAD", "OPTIONS")`: chỉ cho phép khi `Origin` cùng `Host` hoặc có hostname thuộc `("127.0.0.1", "localhost", "::1")`.
     - Đăng ký các nhóm route bổ trợ:
       - `register_content_routes(app, st)` từ [icontent/web/content_api.py](file:///C:/iContent/icontent/web/content_api.py).
       - `register_fixes_routes(app, st)` từ [icontent/web/fixes_api.py](file:///C:/iContent/icontent/web/fixes_api.py).
       - `register_localai_routes(app, st)` từ [icontent/web/localai_api.py](file:///C:/iContent/icontent/web/localai_api.py).
     - Mount thư mục static `/static` trỏ tới `icontent/web/static`.
   - **Cơ chế Tự thoát khi đóng cửa sổ (`_watch_close` trong `appwin.py`)**:
     - Luồng daemon `icontent-autoclose` kiểm tra mỗi `1.0s` sau thời gian ân hạn khởi động `startup_grace = 45.0s`.
     - Trong khi có việc đang chạy (`_busy()` trả về `True` khi `studio` có item `queued`/`running`, hoặc `content_tasks` có task `running`, hoặc `offline.STATE["running"] == True`, hoặc `localai.any_running() == True`, hoặc cửa sổ FreeCut Editor có heartbeat dưới `15s`), giữ server sống và đặt lại `bye_at = None`.
     - Khi hết bận: nếu trình duyệt gửi beacon `/api/ui/bye` và không có `/api/ui/ping` mới sau đó trong `4.0s` (`close_grace = 4.0`), hoặc không thấy bất kỳ ping nào trong `75.0s` (`idle_timeout = 75.0`), đặt `server.should_exit = True` để dừng `uvicorn` êm ái.

---

### 2. Các Biến Môi Trường (.env / Environment Variables) và Cấu Hình (`config.yaml`)

#### 2.1. Danh sách Biến Môi Trường Hệ Thống Phụ Thuộc
Ứng dụng không dùng file `.env` mà lưu khóa trong `keys.json` (quản lý bởi [icontent/keys.py](file:///C:/iContent/icontent/keys.py)) và xuất vào `os.environ` khi khởi động:

| Tên biến môi trường | Ý nghĩa & Module sử dụng | Giá trị mặc định / Cơ chế nạp |
| :--- | :--- | :--- |
| `ANTHROPIC_API_KEY` | Khóa API Claude dùng trong `translate.py`, `story.py`, `trends.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `OPENAI_API_KEY` | Khóa API OpenAI dùng trong `translate.py`, `imagegen.py`, `story.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `GEMINI_API_KEY` | Khóa API Google Gemini dùng trong `translate.py`, `imagegen.py`, `story.py`, `trends.py`, `thumbs.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `DEEPSEEK_API_KEY` | Khóa API DeepSeek dùng trong `translate.py`, `story.py`, `trends.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `CLOUDFLARE_API_TOKEN` | Token Workers AI của Cloudflare dùng vẽ ảnh FLUX.1 trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `CLOUDFLARE_ACCOUNT_ID` | Account ID Cloudflare đi kèm `CLOUDFLARE_API_TOKEN` trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `TOGETHER_API_KEY` | Khóa API Together AI dùng vẽ ảnh FLUX.1 trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `FAL_KEY` | Khóa API fal.ai dùng vẽ ảnh FLUX.1 và giữ mặt पुLab trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `REPLICATE_API_TOKEN` | Token Replicate dùng vẽ ảnh FLUX.1 trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `HF_TOKEN` | Token Hugging Face Inference API dùng vẽ ảnh FLUX.1 trong `imagegen.py` | Đọc từ `os.environ` hoặc `keys.json` |
| `ICONTENT_LICENSE_URL` | URL máy chủ kích hoạt bản quyền trong `license.py` | Chuỗi rỗng `""` (nếu có sẽ ghi đè `server_url` trong `_build_info.py`) |
| `ICONTENT_PUBLIC_KEY` | Khóa công khai Ed25519 (64 ký tự hex) xác thực chữ ký bản quyền trong `license.py` | Chuỗi rỗng `""` (ghi đè `PUBLIC_KEY_HEX` trong `license.py`) |
| `ICONTENT_EDITION` | Phiên bản phân phối (`"dev"`, `"trial"`, `"activated"`, `"pro"`) trong `license.py` | Nếu không đặt thì đọc từ `_build_info.py` (`EDITION = "dev"`) |
| `ICONTENT_HOME` | Thư mục gốc của ứng dụng (dùng trong `fixes.py` khi tìm script cài đặt) | Thư mục cha của package `icontent` |
| `LOCALAPPDATA` | Thư mục dữ liệu cục bộ của user Windows (`C:\Users\<user>\AppData\Local`) | Biến chuẩn của Windows |
| `OLLAMA_MODELS` | Thư mục chứa blobs/manifests của Ollama (dùng trong `localai.py` để tái sử dụng model GGUF đã có) | `%USERPROFILE%\.ollama\models` |
| `PHONEMIZER_ESPEAK_LIBRARY` | Đường dẫn tới `libespeak-ng.dll` được `tts.py` tự động gán khi khởi tạo VieNeu-TTS | Tự động dò trong `C:\Program Files\eSpeak NG\libespeak-ng.dll` hoặc `%LOCALAPPDATA%\Programs\eSpeak NG\libespeak-ng.dll` |

#### 2.2. Toàn bộ Schema Cấu hình Mặc định (`DEFAULTS` trong [icontent/config.py](file:///C:/iContent/icontent/config.py))
File `config.yaml` được hợp nhất sâu (`_deep_merge`) với từ điển `DEFAULTS` sau:

- **`workspace_dir`**: `"./workspace"` (Thư mục lưu các job video, câu chuyện, quy trình, lịch sử ghép).
- **`output_dir`**: `"./output"` (Thư mục chứa kết quả xuất ra).
- **`cookies_from_browser`**: `""` (Tên trình duyệt để `yt-dlp` trích xuất cookie trực tiếp: `""`, `"edge"`, `"chrome"`, `"firefox"`, `"brave"`).
- **`cookies_file`**: `""` (Đường dẫn file `cookies.txt` định dạng Netscape).
- **`download`**:
  - `format`: `"bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]/best"`
  - `timeout`: `300` (giây)
- **`asr`**:
  - `engine`: `"faster-whisper"` (`"faster-whisper"` hoặc `"whisper-cpp"`)
  - `model`: `"large-v3-turbo"` (`"large-v3-turbo"`, `"large-v3"`, `"medium"`, `"small"`)
  - `device`: `"auto"` (`"auto"`, `"cuda"`, `"cpu"`)
  - `compute_type`: `"auto"` (Tự chọn `"float16"` trên CUDA hoặc `"int8"` trên CPU)
  - `language`: `"zh"` (Mã ngôn ngữ gốc hoặc `"auto"`)
  - `vad_filter`: `True`
  - `min_silence_ms`: `350`
  - `word_Align`: `False` (Bật căn chỉnh từng chữ với `stable-ts` trong `align.py`)
  - `ocr_subtitles`: `"auto"` (`"auto"`: dùng OCR khi Whisper nghe ra dưới 3 câu; `"always"`: luôn đọc chữ trên hình và gộp với Whisper; `"off"`: tắt)
  - `ocr_prefer_text`: `True` (Khi câu nghe và câu chữ trên hình trùng mốc giờ, ưu tiên lấy câu chữ OCR vì chính xác hơn)
- **`translate`**:
  - `provider`: `"claude"` (`"claude"`, `"openai"`, `"offline"`, `"google"`)
  - `model`: `"claude-opus-5-5"`
  - `base_url`: `""`
  - `api_key_env`: `""`
  - `style`: `"natural"` (`"natural"`, `"funny"`, `"review"`, `"story"`, `"news"`, `"kids"`, `"short"`)
  - `batch_size`: `25` (Số câu mỗi lô dịch)
  - `glossary`: `{"老铁": "anh em", "家人们": "mọi người ơi", "卧槽": "trời đất", "牛逼": "đỉnh thật", "绝了": "quá đỉnh", "小姐姐": "cô gái", "小哥哥": "anh chàng", "宝宝们": "các bạn ơi", "双击": "thả tim", "关注": "theo dõi"}`
  - `vision_context`: `False` (Đính kèm ảnh khung hình vào prompt dịch)
  - `vision_frames`: `4` (Số khung hình gửi kèm, từ 2 đến 8)
  - `hanviet_detect`: `True` (Tự động phát hiện tên riêng chữ Hán lặp lại từ 2 lần trở lên và phiên âm Hán-Việt qua bảng UniHan `hanviet.py`)
- **`tts`**:
  - `engine`: `"vieneu"` (`"vieneu"`, `"vox"`, `"edge"`)
  - `language`: `"vi"`
  - `voice`: `"Binh"`
  - `voice_male`: `"Binh"`
  - `voice_female`: `"Ngoc"`
  - `rate`: `"+8%"`
  - `pitch`: `"+0Hz"`
  - `max_speedup`: `1.35` (Hệ số tua nhanh tối đa cho câu lồng tiếng dài hơn mốc thời gian gốc)
  - `min_gap_sec`: `0.06` (Khoảng nghỉ tối thiểu giữa 2 câu lồng tiếng liên tiếp)
  - `voice_match`: `"fixed"` (`"fixed"`: 1 giọng cố định; `"auto"`: đo cao độ F0 qua bộ lọc thông dải 70–450Hz để chọn giọng nam/nữ; `"multi"`: phân cụm người nói bằng `sherpa-onnx` hoặc spectral embedding 15 chiều và gán giọng riêng cho từng người)
  - `prosody_transfer`: `False` (Đo âm lượng RMS dB và cao độ F0 của từng câu gốc để truyền thành tham số `rate`, `pitch`, `volume` của Edge TTS)
  - `breath_pause_ms`: `90` (Chèn khoảng nghỉ lấy hơi đầu câu mới sau khoảng lặng `>= 0.55s`)
  - `vieneu`:
    - `backbone`: `"pnnbao-ump/VieNeu-TTS-0.3B-q4-gguf"`
    - `codec`: `"neuphonic/distill-neucodec"`
    - `device`: `"auto"`
- **`audio`**:
  - `separate_vocals`: `True` (Tách giọng nói gốc khỏi nhạc nền bằng `audio-separator` / UVR-MDX-NET Inst HQ 3, hoặc fallback bằng bộ lọc FFmpeg `pan=stereo|c0=c0-0.85*c1|c1=c1-0.85*c0,highpass=f=50,lowpass=f=14000, extrastereo=m=1.2`)
  - `separation_model`: `"UVR-MDX-NET-Inst_HQ_3.onnx"`
  - `original_volume`: `0.08` (Âm lượng tiếng gốc giữ lại khi không tách nhạc)
  - `bgm_volume`: `0.38` (Âm lượng nhạc nền sau khi đã tách bỏ giọng gốc)
  - `dub_volume`: `1.15` (Âm lượng giọng lồng tiếng mới)
  - `sidechain_duck`: `True` (Tự động dìm nhạc nền mỗi khi có giọng đọc bằng bộ lọc `sidechaincompress=threshold=0.025:ratio=6:attack=25:release=280:makeup=1`)
  - `loudness_target_lufs`: `-14.0` (Chuẩn hóa âm lượng đầu ra theo chuẩn TikTok/YouTube/Reels bằng `loudnorm=I=-14.0:TP=-1.0:LRA=9:linear=true`)
- **`hardsub`**:
  - `clean`: `True` (Xóa phụ đề cứng chìm trong video gốc)
  - `mode`: `"auto"` (`"auto"`: dò vị trí chữ bằng RapidOCR; `"fixed"`: dùng khung `fixed_box` cố định; `"off"`: tắt)
  - `method`: `"delogo"` (`"delogo"`: nội suy viền bằng FFmpeg delogo; `"inpaint"`: xóa từng khung hình bằng OpenCV Telea inpainting `cv2.INPAINT_TELEA` với bán kính `5px` ở nửa độ phân giải rồi ghép feather `7px`; `"blur"`: dải mờ tối chồng lên vùng sub)
  - `fixed_box`: `[0.06, 0.76, 0.88, 0.16]` (Tỷ lệ `[x, y, w, h]` từ `0.0` đến `1.0`)
  - `blur_sigma`: `22`
- **`subtitles`**:
  - `burn`: `True` (Đốt phụ đề vào hình)
  - `style`: `"box"` (`"box"`: nền mờ bo góc dễ đọc; `"karaoke"`: chữ nổi màu từng cụm từ theo nhịp đọc bằng thẻ `{\kf}`; `"outline"`: chữ viền đậm truyền thống)
  - `font`: `"Be Vietnam Pro"`
  - `font_size`: `54`
  - `primary_color`: `"&H00FFFFFF"` (Định dạng màu ASS `&HAABBGGRR` — Trắng)
  - `highlight_color`: `"&H0032B4FF"` (Vàng hổ phách `#FFB432` ở hệ BGR)
  - `outline_color`: `"&H00101012"` (Đen tuyền)
  - `box_color`: `"&H8808080A"` (Đen bán trong suốt)
  - `outline`: `4`
  - `shadow`: `2`
  - `margin_v`: `150`
  - `max_chars_per_line`: `26`
  - `bilingual`: `False` (Hiện thêm dòng chữ gốc nhỏ phía trên câu dịch)
- **`render`**:
  - `aspect`: `"original"` (`"original"`, `"9:16"`, `"16:9"`, `"1:1"`)
  - `fit`: `"blur"` (`"blur"`: nền mờ lấy từ chính video; `"crop"`: cắt đầy khung; `"pad"`: viền đen; `"reframe"`: máy quay thông minh tự lia theo khuôn mặt/chuyển động qua `vision.py`)
  - `resolution`: `1080`
  - `fps`: `0` (`0` = giữ nguyên FPS gốc)
  - `codec`: `"auto"` (Tự chọn `h264_nvenc` nếu card NVIDIA hoạt động, ngược lại dùng `libx264`)
  - `crf`: `20`
  - `preset`: `"medium"`
  - `mirror`: `False` (`hflip`)
  - `speed`: `1.0` (`0.85` – `1.20`)
  - `color_boost`: `True` (`contrast=1.03:saturation=1.06`)
  - `look`: `"none"` (`"none"`, `"warm"`, `"cinema"`, `" crisp"`, `"vivid"`, `"vintage"`, `"bw"`)
  - `vignette`: `False` (`vignette=PI/6`)
  - `sharpen`: `False` (`unsharp=5:5:0.45:5:5:0.0`)
  - `auto_zoom`: `False` (Zoom nhẹ `4%` ở đầu mỗi cảnh cắt)
  - ` trim_silence`: `False` (Tự động cắt bỏ các khoảng chết không có thoại và nhạc nhỏ)
  - `silence_min_sec`: `1.1`
  - `silence_keep_sec`: `0.22`
  - `cover_ burn`: `False` (Chèn ảnh bìa có tiêu đề vào `0.25s` đầu video)
  - `cover_duration`: `0.25`
  - `watermark_text`: `""`
  - `watermark_position`: `"top-right"` (`"top-right"`, `"top-left"`, `"bottom-right"`, `"bottom-left"`)
  - `logo_path`: `""`
  - `logo_size`: `0.12` (`0.04` – `0.35` chiều rộng khung hình)
  - `logo_opacity`: `0.9`
  - `music_path`: `""`
  - `music_volume`: `0.18`
  - `hook_first`: `False` (Trích đoạn cao trào lên 3 giây đầu làm Hook mở màn)
  - `hook_seconds`: `3.5`

---

### 3. Kiến Trúc Tổng Thể & Sơ Đồ Cây Thư Mục Hoàn Chỉnh

#### 3.1. Mô Hình Kiến Trúc
iContent được thiết kế theo mô hình **Local-First Modular Monolith kết hợp Desktop App Shell & Multi-Origin Web Worker Studio**:
1. **Tầng Giao diện (Vanilla ES Modules SPA + Dual-Origin Sandbox)**:
   - Giao diện chính chạy tại `http://127.0.0.1:8765` được viết hoàn toàn bằng Vanilla JavaScript chuẩn ES Modules (28 tệp `.js`), không dùng bất kỳ framework trung gian hay trình đóng gói (bundler) nào, thao tác DOM trực tiếp thông qua helper `el()` trong `core.js`.
   - Giao diện chỉnh sửa ảnh chuyên sâu nhúng `miniPaint` trong `<iframe>` với lớp dịch thuật runtime `MutationObserver` (`icontent-vi.js`).
   - Giao diện dựng phim đa làn (Multi-track NLE) dựa trên **FreeCut** được phục vụ trên một hostname riêng biệt (`http://editor.localhost:8765`) trên cùng một tiến trình FastAPI nhằm kích hoạt chế độ cô lập bộ nhớ `COOP/COEP` cho `WebGPU` + `WebCodecs` mà không làm hỏng việc nạp ảnh/video ngoại lai ở giao diện chính.
2. **Tầng Điều phối & API (FastAPI + Dual Background Task Queues)**:
   - Một hàng đợi tuần tự nặng (`Studio` trong `server.py`, chạy trên thread `icontent-worker`) chuyên xử lý các tác vụ tốn tài nguyên GPU/CPU (`video`, `story`, `merge`, `prefetch`).
   - Một bộ chạy tác vụ tương tác nhanh (`Tasks` trong `content_api.py`, chạy các thread `ui-task-*`) phục vụ tách cảnh AI, viết kịch bản, đọc văn bản TTS, vẽ từng ảnh lẻ, và thực thi sơ đồ quy trình (`Workflow`).
3. **Tầng Động cơ Xử lý Đa phương tiện & AI Nội bộ (Media & AI Engine)**:
   - Xử lý âm thanh/hình ảnh qua `FFmpeg`, `OpenCV`, `Pillow`, `faster-whisper`, `RapidOCR`, `sherpa-onnx`, `audio-separator`, `VieNeu-TTS` (GGUF + NeuCodec), `Qwen3-TTS` (`voxtts.py`), và `stable-diffusion.cpp` (`sd.exe` Vulkan/CPU) kết hợp `llama-server.exe` (`Qwen2.5-3B-Instruct` GGUF).

```mermaid
flowchart TB
    subgraph Frontend["Tầng Giao diện (Browser App Window)"]
        SPA["SPA Chính (http://127.0.0.1:8765)<br/>28 ES Modules + style.css"]
        MP["miniPaint Iframe + icontent-vi.js<br/>(/static/vendor/minipaint/)"]
        FC["FreeCut Multi-track Editor<br/>(http://editor.localhost:8765)"]
    end

    subgraph Backend["Tầng Điều phối FastAPI (icontent/web/)"]
        MW["Middleware: same_origin_only<br/>Host Check + License Lock + COOP/COEP + CSRF"]
        SRV["server.py (Studio Queue & Video API)"]
        CAPI["content_api.py (Tasks, Story, Workflow, Speech, Thumbs, Library)"]
        FAPI["fixes_api.py (Diagnose, Cookies, Repair)"]
        LAPI["localai_api.py (AI Packs Manager)"]
    end

    subgraph Core["Tầng Nghiệp vụ & AI Engine (icontent/*.py)"]
        PIPE["pipeline.py (5-Stage Video Pipeline)"]
        STORY["story.py + imagegen.py (AI Storyboard & Character Refs)"]
        FLOW["workflow.py (13-Node Pipeline Graph)"]
        MEDIA["render.py + clean.py + editing.py + vision.py + hardsub.py"]
        AUDIO["asr.py + align.py + tts.py + voxtts.py + myvoice.py + separate.py + speakers.py"]
        LOCALAI["localai.py + offline.py (llama.cpp + sd.exe + Qwen3-TTS)"]
    end

    subgraph Storage["Tầng Lưu trữ Đĩa (Disk Persistence)"]
        WS["./workspace/ (Jobs, Stories, Flows, Merges)"]
        OUT["./output/ (Exported Videos, giong_doc, Stories)"]
        APPDATA["%LOCALAPPDATA%\\iContent\\ (ai/, license.json, cookies/, assets/, voices/)"]
        CFG["config.yaml + keys.json + presets.json + trends_saved.json"]
    end

    SPA -->|REST JSON / Binary PUT| MW
    MP -->|parent.IContentPaintBridge| SPA
    FC -->|/api/editor/*| MW
    MW --> SRV & CAPI & FAPI & LAPI
    SRV --> PIPE & MEDIA & AUDIO
    CAPI --> STORY & FLOW & AUDIO & MEDIA
    LAPI --> LOCALAI
    PIPE & STORY & FLOW --> WS & OUT
    LOCALAI & FAPI --> APPDATA & CFG
```

#### 3.2. Sơ Đồ Cây Thư Mục Hoàn Chỉnh & Chức Trách Từng Tệp Tin

```text
C:\iContent\
├── Cai dat iContent.cmd                 # Script Windows khởi chạy trình cài đặt setup.ps1
├── iContent Studio.cmd                  # Script khởi động nhanh iContent ở chế độ cửa sổ ứng dụng (--app)
├── icontent.cmd                         # Script CLI wrapper gọi python -m icontent
├── setup.ps1                            # PowerShell installer tự cài Python 3.11, FFmpeg, PyTorch CUDA, VieNeu, eSpeak NG
├── config.example.yaml                  # Bản mẫu cấu hình toàn hệ thống kèm chú thích tiếng Việt
├── requirements.txt                     # Danh sách thư viện Python cốt lõi (yt-dlp, faster-whisper, edge-tts, fastapi, opencv...)
├── constraints.txt                      # Ràng buộc phiên bản numpy>=1.26.0,<2.0.0 để tương thích onnxruntime/opencv
├── icontent\                            # Gói mã nguồn Python chính của ứng dụng
│   ├── __init__.py                      # Khai báo hằng số __version__ = "0.1.0"
│   ├── __main__.py                      # Điểm vào khi chạy python -m icontent (gọi cli.main())
│   ├── _build_info.py                   # Metadata bản dựng (EDITION="dev", VERSION="0.1.0", BUILT_AT="")
│   ├── _ed25519.py                      # Thuật toán chữ ký số Ed25519 thuần Python (RFC 8032) không phụ thuộc thư viện C
│   ├── about.py                         # Thông tin giới thiệu sản phẩm, tác giả và cấu hình hộp thoại mời cà phê (VietQR)
│   ├── align.py                         # Căn chỉnh mốc thời gian từng từ (word-level alignment) bằng stable-ts
│   ├── appwin.py                        # Quản lý cửa sổ Desktop App (Chromium --app), splash screen, single-instance, auto-exit
│   ├── asr.py                           # Nhận dạng giọng nói Faster-Whisper + đọc phụ đề hình OCR + gộp kết quả thông minh
│   ├── bundle.py                        # Đóng gói thư mục xuất bản (video.mp4, cover.jpg, subtitle.vi.srt, post_info.txt, info.json)
│   ├── clean.py                         # Xóa phụ đề gốc bằng FFmpeg delogo hoặc OpenCV Telea Inpainting (clean_band.mp4)
│   ├── cli.py                           # Bộ phân tích tham số dòng lệnh (run, batch, resume, jobs, doctor, voices, studio)
│   ├── config.py                        # Định nghĩa DEFAULTS, đọc/ghi config.yaml, deep merge cấu hình
│   ├── cover.py                         # Chấm điểm chọn khung hình đẹp và vẽ ảnh bìa 9:16 kèm dải chữ nổi bằng Pillow
│   ├── download.py                      # Tải video qua yt-dlp, hỗ trợ cookie trình duyệt/file, xoay vòng client khi lỗi 403
│   ├── editing.py                       # Phát hiện cảnh cắt (scdet), tìm khoảng lặng (silencedetect), tính dựng cắt (keep_intervals)
│   ├── editor.py                        # Cầu nối tích hợp trình dựng đa làn FreeCut trên miền phụ editor.localhost
│   ├── fixes.py                         # Bộ chẩn đoán mã lỗi tự động (diagnose), quản lý cookie, sửa model hỏng, cập nhật yt-dlp
│   ├── hanviet.py                       # Bảng tra cứu 9.900+ chữ Hán sang âm Hán-Việt (UniHan) và phát hiện tên riêng trong thoại
│   ├── hardsub.py                       # Dò tọa độ hộp phụ đề cứng và trích xuất dòng chữ bằng RapidOCR + OpenCV MSER/Sobel
│   ├── highlights.py                    # Chấm điểm chọn các đoạn cao trào (30-60s) bằng Claude/OpenAI hoặc heuristic mật độ thoại
│   ├── imagegen.py                      # Động cơ vẽ ảnh AI đa nguồn (Offline SD-Turbo/FLUX, Cloudflare, Gemini, OpenAI, Together, fal, Replicate, HF)
│   ├── keys.py                          # Lưu trữ khóa API cục bộ trong keys.json và xuất ra os.environ
│   ├── langs.py                         # Danh mục 12 ngôn ngữ nguồn và 10 ngôn ngữ đích kèm mẫu câu thử giọng
│   ├── library.py                       # Hợp nhất danh mục Thư viện, thống kê dung lượng ổ đĩa và dọn file tạm an toàn
│   ├── license.py                       # Quản lý dùng thử 7 ngày, mã máy (Machine ID SHA-256), xác thực khóa Ed25519 offline/online
│   ├── localai.py                       # Trình quản lý tải về (HTTP Range resume), kiểm tra và chạy 3 gói AI offline (translate, image, voices)
│   ├── models.py                        # Định nghĩa cấu trúc dữ liệu Segment, JobMeta, hàm chia cụm phụ đề và xuất SRT/ASS
│   ├── montage.py                       # Ghép nhiều video/ảnh thành một video kèm 13 hiệu ứng chuyển cảnh FFmpeg xfade
│   ├── myvoice.py                       # Thu/tải giọng mẫu người dùng, lọc tiếng ồn, chọn 8s rõ nhất, phiên âm làm mẫu nhái giọng (Voice Cloning)
│   ├── offline.py                       # Máy chủ dịch thuật nội bộ dùng llama-server.exe + Qwen2.5-3B-Instruct GGUF
│   ├── onboard.py                       # Kiểm tra điều kiện hiện hộp thoại hướng dẫn lần đầu và kết nối nhanh Gemini 1 bước
│   ├── pipeline.py                      # Điều phối 5 bước xử lý video (Download -> ASR -> Translate -> TTS -> Render)
│   ├── profiles.py                      # Định nghĩa 6 cấu hình nền tảng đăng (TikTok, Douyin, Reels, Shorts, YouTube 16:9, Facebook 1:1)
│   ├── qc.py                            # Kiểm định chất lượng tự động (đo LUFS/TruePeak, tràn chữ, tốc độ đọc, trùng lắp, lệch thời lượng)
│   ├── release.py                       # Chuẩn bị bản phát hành sạch (xóa dữ liệu cá nhân, kiểm tra đồng bộ phiên bản)
│   ├── render.py                        # Tổng hợp filtergraph FFmpeg phức hợp (xóa sub, reframe, chỉnh màu, trộn nhạc ducking, đốt ASS)
│   ├── separate.py                      # Tách giọng nói và nhạc nền bằng UVR-MDX-NET (audio-separator) hoặc bộ lọc khử trung tâm FFmpeg
│   ├── speakers.py                      # Phân cụm nhiều người nói bằng sherpa-onnx (3dspeaker) hoặc đặc trưng phổ 15 chiều
│   ├── speech.py                        # Đọc văn bản dài thành file MP3 + phụ đề SRT khớp từng đoạn (tối đa 30.000 ký tự)
│   ├── story.py                         # Động cơ Kể chuyện AI (viết kịch bản, chia cảnh, giữ mặt nhân vật, chuyển động Ken Burns, dựng phim)
│   ├── thumbs.py                        # Quản lý dự án Thumbnail, 8 mẫu bố cục và gợi ý chữ giật tít bằng AI
│   ├── translate.py                     # Dịch phụ đề theo lô với ngữ cảnh, từ điển cố định, gợi ý tiêu đề/hashtag, tự xoay vòng Gemini models
│   ├── trends.py                        # Khám phá video đang thịnh hành trên Bilibili & Douyin, dịch tiêu đề hàng loạt có bộ nhớ đệm
│   ├── tts.py                           # Tổng hợp tiếng nói đa động cơ (VieNeu-TTS GGUF/PyTorch, Qwen3-TTS, Microsoft Edge TTS) + Prosody Transfer
│   ├── util.py                          # Các hàm tiện ích hệ thống (chạy tiến trình ẩn cửa sổ console Windows, ffprobe, tạo WAV, đường dẫn dữ liệu)
│   ├── vision.py                        # Trích xuất khung hình ngữ cảnh và tính đường lia máy thông minh (Smart Reframe Haar Cascade + Motion)
│   ├── voice.py                         # Phân tích tần số cơ bản F0 (autocorrelation) và năng lượng RMS dB để nhận diện giới tính & cảm xúc
│   ├── voxtts.py                        # Bộ đọc đa ngôn ngữ (10 thứ tiếng) và nhái giọng bằng Qwen3-TTS-12Hz-0.6B-Base
│   ├── workflow.py                      # Động cơ thực thi sơ đồ quy trình tự động 13 loại khối (Nodes) từ ý tưởng đến xuất bản
│   └── web\                             # Tầng máy chủ Web FastAPI và giao diện người dùng
│       ├── __init__.py                  # Khởi tạo module web
│       ├── server.py                    # Máy chủ FastAPI chính, hàng đợi Studio, middleware bảo mật, 65+ endpoints xử lý video/cài đặt
│       ├── content_api.py               # 45+ endpoints cho Đọc văn bản, Giọng của tôi, Kể chuyện, Quy trình, Thumbnail, Thư viện, Trang chủ
│       ├── fixes_api.py                 # 9 endpoints tự động chẩn đoán và khắc phục sự cố tải video/mô hình
│       ├── localai_api.py               # 7 endpoints quản lý tải về và chạy thử các gói Mô-đun AI miễn phí
│       ├── editor\                      # Bản build đóng gói của trình dựng đa làn FreeCut (phục vụ trên editor.localhost)
│       │   ├── index.html               # Trang khung của FreeCut Editor
│       │   ├── THIRD_PARTY_NOTICES.txt  # Thông báo bản quyền MIT của FreeCut và các thư viện phụ thuộc
│       │   └── assets\                  # Các gói JS/CSS/WASM đã biên dịch của FreeCut (main, app-shell, media-bunny, opfs-workspace...)
│       └── static\                      # Toàn bộ tài nguyên giao diện người dùng chính của iContent
│           ├── index.html               # Khung HTML duy nhất của SPA (Sidebar, Topbar, View container, Toast root, Modal root, SVG Filters)
│           ├── splash.html              # Màn hình chờ khởi động tức thì khi mở ứng dụng Desktop
│           ├── style.css                # Hệ thống thiết kế CSS toàn cục (2.400+ dòng, Dark Studio Theme, Responsive rules)
│           ├── icon.svg                 # Biểu tượng vector chính thức của iContent
│           ├── icon.ico                 # Biểu tượng ứng dụng Windows
│           ├── fonts\                   # Bộ phông chữ đóng gói sẵn chạy 100% offline
│           │   ├── BeVietnamPro-400-vn.woff2
│           │   ├── BeVietnamPro-400-ext.woff2
│           │   ├── BeVietnamPro-400.woff2
│           │   ├── BeVietnamPro-700-vn.woff2
│           │   ├── BeVietnamPro-700-ext.woff2
│           │   ├── BeVietnamPro-700.woff2
│           │   ├── JetBrainsMono-400-vn.woff2
│           │   ├── JetBrainsMono-400.woff2
│           │   └── JetBrainsMono-600.woff2
│           ├── vendor\
│           │   └── minipaint\           # Bộ công cụ chỉnh sửa ảnh nhiều lớp miniPaint nhúng nội bộ
│           │       ├── index.html       # Trang nhúng miniPaint kèm cầu nối window.IContentPaintBridge
│           │       ├── bundle.js        # Mã nguồn đóng gói của miniPaint
│           │       ├── icontent-vi.js   # Lớp dịch giao diện tiếng Việt thời gian thực bằng MutationObserver
│           │       └── images\          # Biểu tượng công cụ của miniPaint
│           └── js\                      # 28 module ES6 tạo nên toàn bộ ứng dụng SPA
│               ├── main.js              # Điểm khởi đầu JS, bộ định tuyến Hash Router 14 trang, Command Palette (Ctrl+K), phím tắt
│               ├── core.js              # Trạng thái toàn cục S, hàm gọi API, tạo DOM el(), SVG icons, Toast, Modal, PopMenu, Audio/Video helpers
│               ├── conn.js              # Theo dõi kết nối máy chủ, tự động nạp lại trang khi máy chủ khởi động lại hoặc cập nhật bản mới
│               ├── keepalive.js         # Nhịp tim 5s (/api/ui/ping) và tín hiệu đóng cửa sổ (/api/ui/bye) cho chế độ Desktop App
│               ├── license.js           # Hộp thoại kích hoạt bản quyền, thanh đếm ngược dùng thử, khóa màn hình khi hết hạn
│               ├── onboard.js           # Hộp thoại chào mừng lần đầu (3 bước kết nối Gemini miễn phí) và thông báo có gì mới
│               ├── coffee.js            # Trang Giới thiệu & Mời cà phê tác giả (mã QR chuyển khoản VietQR)
│               ├── home.js              # Trang chủ (#/home): lối tắt 9 công cụ, danh sách làm dở và việc gần đây
│               ├── dashboard.js         # Trang Tạo video (#/new): dán link/tải file, chọn cấu hình, theo dõi hàng đợi trực tiếp
│               ├── discover.js          # Trang Khám phá (#/discover): duyệt xu hướng Bilibili/Douyin, bộ lọc thời lượng/khung hình, lưu để làm sau
│               ├── studio.js            # Trang Phòng thu (#/studio): bố cục 3 cột chỉnh sửa phụ đề, nghe/thu âm từng câu, dựng lại & xuất bản
│               ├── player.js            # Trình phát video thời gian thực trong Studio (3 chế độ: Xem thử lập tức, Bản đã dựng, So sánh Trước/Sau)
│               ├── timeline.js          # Timeline đa làn trên Canvas 2D (Làn Cắt bỏ, Phụ đề, Tiếng nói, Tiếng gốc, kéo thả biên câu, Undo/Redo 80 bước)
│               ├── inspector.js         # Khung thuộc tính bên phải Studio (4 tab: Câu đang chọn, Tùy chọn dựng, Nền tảng & Cắt cảnh, Kiểm định & Xuất)
│               ├── options.js           # Bộ sinh biểu mẫu cài đặt tự động (OptionsForm) và quản lý cấu hình mẫu (Presets)
│               ├── qa.js                # Khung chọn ảnh bìa tự động và thiết kế ảnh bìa trực quan trên Canvas 2D
│               ├── fixes.js             # Khung tự động chẩn đoán lỗi tiếng Việt và nút bấm tự sửa 1 chạm
│               ├── story.js             # Trang Kể chuyện (#/story): quản lý dự án truyện, chia cảnh, nhân vật mẫu, vẽ ảnh AI và dựng thành phim
│               ├── workflow.js          # Trang Quy trình (#/flow): trình thiết kế và chạy dây chuyền tự động 13 loại bước (Nodes)
│               ├── thumbnail.js         # Trang Thumbnail (#/thumb): trình thiết kế ảnh bìa đa lớp trên Canvas (8 mẫu, tách nền, gợi ý chữ AI, xem thử cỡ nhỏ)
│               ├── imagelab.js          # Trang Chỉnh sửa ảnh (#/image): quản lý kho ảnh và điều khiển miniPaint qua IContentPaintBridge
│               ├── voiceover.js         # Trang Đọc văn bản (#/voice): chuyển văn bản dài thành MP3 + phụ đề SRT
│               ├── myvoices.js          # Hộp thoại Giọng của tôi: thu âm trực tiếp qua WebAudio/MediaRecorder hoặc tải file mẫu để nhái giọng
│               ├── editor.js            # Trang Trình dựng (#/editor): kiểm tra phần cứng WebGPU/WebCodecs và mở FreeCut Editor
│               ├── merge.js             # Trang Ghép video (#/merge): kéo thả sắp xếp nhiều video/ảnh, cắt đầu cuối, chọn chuyển cảnh và ghép
│               ├── library.js           # Trang Thư viện (#/library): quản lý mọi sản phẩm, biểu đồ dung lượng ổ đĩa và dọn file tạm an toàn
│               ├── settings.js          # Trang Cài đặt (#/settings): quản lý API keys, gói AI offline, tạo ảnh AI, kiểm tra sức khỏe máy, cookie
│               └── localai.js           # Thành phần thẻ tải về, tạm dừng/tiếp tục và chạy thử các gói Mô-đun AI miễn phí
```

---

## PHẦN 2: BẢN ĐỒ ĐIỀU HƯỚNG & CẤU TRÚC GIAO DIỆN (UI/UX BLUEPRINT)

### 1. Routing & Navigation Hierarchy

Hệ thống định tuyến phía Client trong [icontent/web/static/js/main.js](file:///C:/iContent/icontent/web/static/js/main.js) hoạt động theo cơ chế **Hash-based SPA Router** (`window.addEventListener('hashchange', renderRoute)`). Khi hash trống hoặc không khớp, ứng dụng mặc định dùng route `/home`.

#### Bảng Ánh Xạ Toàn Bộ Routes Giao Diện

| Route / Path (Hash) | File Component & Hàm View | Layout Kế Thừa | Điều Kiện Truy Cập & Navigation Guards | Tham Số Params / Query |
| :--- | :--- | :--- | :--- | :--- |
| `#/home` | [home.js](file:///C:/iContent/icontent/web/static/js/home.js) -> `viewHome(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` | Kiểm tra `license.locked` (nếu khóa chỉ cho vào `/settings` hoặc `/about`). Kiểm tra `S.studio.dirty > 0` khi rời `/studio`. | Không có |
| `#/new` | [dashboard.js](file:///C:/iContent/icontent/web/static/js/dashboard.js) -> `viewDashboard(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | Đọc `S.prefillUrl` và `S.prefillTitle` (khi chuyển từ `#/discover` sang). |
| `#/discover` | [discover.js](file:///C:/iContent/icontent/web/static/js/discover.js) -> `viewDiscover(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | Lưu/đọc bộ lọc qua `localStorage` (`ic.disc.*`). |
| `#/library` | [library.js](file:///C:/iContent/icontent/web/static/js/library.js) -> `viewLibrary(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | Lưu/đọc tab và thứ tự sắp xếp qua `sessionStorage` (`ic.lib.kind`, `ic.lib.sort`). |
| `#/image` | [imagelab.js](file:///C:/iContent/icontent/web/static/js/imagelab.js) -> `viewImageLab(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-image` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. Cảnh báo `confirmDialog` nếu đổi ảnh khi `dirty == true`. | Không có |
| `#/thumb` | [thumbnail.js](file:///C:/iContent/icontent/web/static/js/thumbnail.js) -> `viewThumbnail(main, alive, sub)` | `.app` -> `.main-wrap` -> `main#view.view.view-thumb` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. Bắt sự kiện `beforeunload` khi `dirty == true`. | `sub` = `""` (màn hình chọn nguồn) hoặc `"{kind}/{tid}"` với `kind` $\in$ `{"job", "story", "scratch"}` và `tid` là mã định danh. |
| `#/flow` | [workflow.js](file:///C:/iContent/icontent/web/static/js/workflow.js) -> `viewWorkflow(main, alive, sub)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` (danh sách) hoặc `.view-flow-edit` (sơ đồ) | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | `sub` = `""` (danh sách quy trình) hoặc `"{wid}"` (mã quy trình 10 ký tự). |
| `#/editor` | [editor.js](file:///C:/iContent/icontent/web/static/js/editor.js) -> `viewEditor(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. Tự chạy `editorSupport()` kiểm tra `showDirectoryPicker`, `VideoEncoder`, `navigator.gpu`. | Không có (khi mở cửa sổ dựng thực tế sẽ mở `http://editor.localhost:{port}/?icontent_job={jid}` hoặc `?icontent_story={sid}`). |
| `#/story` | [story.js](file:///C:/iContent/icontent/web/static/js/story.js) -> `viewStory(main, alive, sub)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` (danh sách) hoặc `.view-story-edit` (chi tiết) | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. Khi rời trang tự động gọi `saveNow()` lưu ngay thay đổi đang debounce. | `sub` = `""` (danh sách truyện) hoặc `"{sid}"` (mã câu chuyện). |
| `#/voice` | [voiceover.js](file:///C:/iContent/icontent/web/static/js/voiceover.js) -> `viewVoiceover(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | Lưu bản nháp văn bản và tùy chọn trong `localStorage` (`ic.voice.*`). |
| `#/merge` | [merge.js](file:///C:/iContent/icontent/web/static/js/merge.js) -> `viewMerge(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view` | Guard bản quyền + Guard thay đổi chưa lưu từ Studio. | Lưu tùy chọn ghép trong `localStorage` (`ic.merge.*`). |
| `#/studio` | [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js) -> `viewStudio(main, alive, jobId)` | `.app` -> `.main-wrap` -> `main#view.view` -> `.studio` | Guard bản quyền. Khi rời trang nếu `S.studio.dirty > 0` hiện hộp thoại `confirmDialog("Rời Studio khi chưa lưu?", ...)`. | `sub` = `"{jobId}"`. Nếu truy cập `#/studio` không có `jobId`, tự lấy `S.lastStudio` (`localStorage['ic.lastStudio']`) hoặc job mới nhất từ `GET /api/jobs`. |
| `#/settings` | [settings.js](file:///C:/iContent/icontent/web/static/js/settings.js) -> `viewSettings(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view` | Truy cập tự do kể cả khi bản quyền bị khóa (`license.locked == true`). | Đọc `sessionStorage['ic.settings.focus']` (ví dụ `'mo-dun-ai'`, `'ban-quyen'`, `'cookie'`, `'sua-loi'`) để tự cuộn mượt tới phần đó sau `80ms`. |
| `#/about` | [coffee.js](file:///C:/iContent/icontent/web/static/js/coffee.js) -> `viewAbout(main, alive)` | `.app` -> `.main-wrap` -> `main#view.view.view-pad` | Truy cập tự do kể cả khi bản quyền bị khóa. | Không có |

---

### 2. Cấu Trúc Component, Cây DOM & Cờ Trạng Thái Giao Diện (UI State Flags)

#### 2.1. Khung Shell Toàn Cục ([icontent/web/static/index.html](file:///C:/iContent/icontent/web/static/index.html))
- `div.app` (Grid 2 cột: `var(--sidebar-w) 1fr`, chiều cao `100vh`):
  - `aside.sidebar`:
    - `a.brand`: Logo `.brand-mark` + `.brand-name` ("iContent") + `.brand-tag` ("Studio").
    - `nav.nav`: 4 nhóm điều hướng (`.nav-group-label`):
      - **Bắt đầu**: `Trang chủ` (`#/home`), `Khám phá` (`#/discover`), `Thư viện` (`#/library`, kèm badge `span#nav-lib-badge.nav-badge`).
      - **Sáng tạo**: `Tạo video` (`#/new`), `Kể chuyện` (`#/story`), `Đọc văn bản` (`#/voice`), `Ghép video` (`#/merge`), `Chỉnh sửa ảnh` (`#/image`), `Thumbnail` (`#/thumb`), `Quy trình` (`#/flow`).
      - **Dựng & hoàn thiện**: `Studio` (`#/studio`, kèm chấm trạng thái `span#nav-studio-dot.nav-dot`), `Trình dựng` (`#/editor`).
      - **Hệ thống**: `Cài đặt` (`#/settings`), `Giới thiệu & Cà phê` (`#/about`).
    - `div.sidebar-foot`:
      - `div#sys-pills.sys-pills`: Hiển thị 4 thẻ trạng thái phần cứng (`FFmpeg`, `NVENC`/`x264`, `CUDA`/`CPU`, và tên AI dịch hoặc nút mở gói AI offline).
      - `button#cmd-open.cmd-trigger`: Mở bảng lệnh nhanh `Ctrl+K`.
  - `div.main-wrap`:
    - `header.topbar`:
      - `div#crumbs.crumbs`: Breadcrumb động cập nhật qua `setCrumbs(parts)`.
      - `div.topbar-right`:
        - `div#queue-pill.queue-pill[hidden]`: Hiện số tác vụ đang chạy (`span#queue-pill-text`) kèm chấm nhấp nháy `.pulse`.
        - `div#top-actions.top-actions`: Vùng chứa các nút hành động ngữ cảnh của từng màn hình (cập nhật qua `setTopActions(nodes)`).
    - `main#view.view`: Container gắn kết màn hình hiện hành.
- Các vùng phủ toàn cục ngoài `.app`:
  - `div#toast-root.toast-root`: Chứa các thông báo nổi (`toast()`), tự đóng sau `timeout` (mặc định `4200ms`, lỗi `7000ms`).
  - `div#modal-root.modal-root[hidden]`: Chứa hộp thoại (`openModal()`), khóa phím `Tab` (focus trap) bên trong hộp thoại và đóng khi nhấn `Escape` hoặc click nền.
  - `svg` ẩn chứa 2 bộ lọc SVG (`#ic-look-warm` và `#ic-look-vintage`) dùng cho xem trước màu video thời gian thực.

#### 2.2. Chi Tiết Cây Component & Cờ Trạng Thái Từng Màn Hình Chính

1. **Màn hình Trang Chủ (`#/home` — [home.js](file:///C:/iContent/icontent/web/static/js/home.js))**:
   - **Cây DOM**:
     - `.hm-hero`: Tiêu đề lớn + khung dán link nhanh (`.hm-quick` gồm `input` + `button.btn-primary` "Làm ngay").
     - `div#offline-hint` (nếu chưa cấu hình AI dịch): Hộp gợi ý bật Mô-đun AI miễn phí hoặc kết nối Gemini, có nút ẩn lưu vào `localStorage['ic.hide.offlinehint'] = '1'`.
     - `.hm-tools`: Lưới 9 thẻ công cụ (`TOOLS`: Dịch & lồng tiếng, Khám phá xu hướng, Kể chuyện bằng AI, Quy trình tự động, Làm thumbnail, Chỉnh sửa ảnh, Đọc văn bản, Ghép nhiều video, Trình dựng tự do).
     - `section.hm-sec` ("Làm tiếp việc đang dở"): Hiển thị `data.continue` (tối đa 4 việc chưa xuất video).
     - `section.hm-sec` ("Gần đây"): Hiển thị `data.recent` (tối đa 8 việc mới nhất) kèm liên kết sang `#/library`.
   - **Cờ trạng thái UI**:
     - Loading skeleton: Tạo 3 khối `.skel` cao `180px` trước khi `GET /api/home` trả về.
     - Error state: Nếu `GET /api/home` lỗi, hiển thị `errorState(e.message, load)` có nút "Thử lại".

2. **Màn hình Tạo Video & Hàng Đợi (`#/new` — [dashboard.js](file:///C:/iContent/icontent/web/static/js/dashboard.js))**:
   - **Cây DOM**:
     - `.intake.panel`:
       - `.intake-main`: `textarea.intake-urls` (nhập nhiều URL hoặc đường dẫn file), nút "Tải file lên" (`uploadFile('video', f)`), vùng kéo thả file (`dragover`/`drop`), thanh chọn cấu hình mẫu (`presetBar`), nút "Tùy chỉnh chi tiết" (đóng/mở `.intake-drawer` chứa `OptionsForm`), nút `.btn-primary` "Bắt đầu làm video".
     - `.dash-cols` (2 cột):
       - Cột trái `.panel` ("Tiến độ xử lý"): Danh sách các mục trong `S.queue` (`.q-item`). Mỗi mục có thanh tiến trình 5 bước (`Tải video` -> `Nghe thoại` -> `Dịch thuật` -> `Lồng tiếng` -> `Dựng video`), nút xem nhật ký (`details.q-logs`), nút "Hủy" (khi `queued`/`running`), nút "Thử lại" + bảng `fixCard(item)` (khi `error`), hoặc nút "Mở trong Studio" (khi `done`).
       - Cột phải `.panel` ("Video đã làm"): Lưới `.job-card` từ `GET /api/jobs` kèm ô tìm kiếm và lọc trạng thái (`all`, `done`, `draft`).

3. **Màn hình Phòng Thu Video (`#/studio/{jobId}` — [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js), [player.js](file:///C:/iContent/icontent/web/static/js/player.js), [timeline.js](file:///C:/iContent/icontent/web/static/js/timeline.js), [inspector.js](file:///C:/iContent/icontent/web/static/js/inspector.js))**:
   - **Cây DOM (`.studio` — CSS Grid 3 cột × 2 hàng)**:
     - **Cột 1 (`section.st-left` — Danh sách câu thoại)**:
       - `.st-left-head`: Ô tìm kiếm câu thoại (`input`), bộ lọc câu (`Tất cả`, `Cần xem lại` khi chữ dài >84 ký tự hoặc tốc độ đọc >17 ký tự/s, `Đã thu âm riêng`), nút "Gợi ý tiêu đề & hashtag" (mở modal sao chép tiêu đề/mô tả/hashtag từ `meta.post`), nút "Người nói" (mở modal nhận diện và gán giọng cho từng người nói).
       - `.seg-list`: Danh sách thẻ `.seg-card` ứng với từng `Segment`. Mỗi thẻ có: số thứ tự `#id`, nhãn mốc giờ (`fmtTime(start) -> fmtTime(end)`), nhãn người nói (`.spk-chip`), câu gốc `.seg-orig`, ô `textarea.seg-vi` sửa bản dịch tiếng Việt (tự tính CPS ký tự/giây và đổi màu cảnh báo `.warn` khi `cps > 15`, `.bad` khi `cps > 18`), cùng các nút nghe thử tiếng gốc, nghe câu lồng, dịch lại câu này (`POST /api/jobs/{jid}/lines/{sid}/retranslate`), thu âm giọng thật đè lên câu này.
     - **Cột 2 (`section.st-center` — Trình phát Video `Player`)**:
       - `.pl-head`: Bộ chuyển 3 chế độ xem (`Xem thử lập tức`, `Bản đã dựng`, `So sánh Trước / Sau`), nút bật/tắt khung an toàn TikTok/Reels (`safeGuide`), nút bật/tắt kéo khung dọc (`reframeToggle`).
       - `.pl-stage`:
         - `.pl-frame`: Chứa `<video class="pl-video">` (`source.mp4`), `<video class="pl-band">` (`clean_band.mp4` đặt đè đúng tọa độ `hardsub_box`), `<video class="pl-after">` (`final.mp4` cắt lớp bằng `clip-path: inset(0 0 0 X%)` khi ở chế độ `compare`), lớp phủ hộp phụ đề gốc `.pl-clean-box` (cho phép kéo 4 góc để chỉnh tay `fixed_box`), lớp khung cắt dọc `.rf-overlay` + `.rf-window` (cho phép kéo ngang để ghim tâm khung hình cho từng cảnh cắt), lớp xem trước chữ đóng dấu `.pl-wm`, lớp xem trước logo `.pl-logo`, lớp phụ đề DOM trực tiếp `.pl-sub` (tính toán trọng số từng từ và hiệu ứng tô màu karaoke y hệt `models.py`), và lớp phủ ảnh bìa đầu video `.pl-cover`.
       - `.pl-ctrl`: Nút Play/Pause (`Space`), Lùi/Tiến 1 câu (`J`/`L`), thanh tua thời gian `.pl-scrub` (vẽ các vạch câu thoại và vùng cắt bỏ), đồng hồ timecode `fmtTime(t) / fmtTime(dur)`, nút chỉnh âm lượng.
     - **Cột 3 (`aside.st-right` — Khung Thuộc tính `Inspector` 4 Tabs)**:
       - Tab `line` (**Câu đang chọn**): Chỉnh mốc bắt đầu/kết thúc (`step=0.05s`), tách câu tại con trỏ hoặc ghép với câu sau, chọn người nói và giọng đọc riêng cho câu đó, thu âm trực tiếp qua micro hoặc tải file âm thanh lẻ (`PUT /api/jobs/{jid}/lines/{sid}/audio`).
       - Tab `options` (**Tùy chọn dựng**): Chứa `OptionsForm` cho phép chỉnh toàn bộ thông số giọng đọc, kiểu phụ đề, màu sắc, xóa sub gốc, khung hình, màu phim, nhạc nền, logo ngay trong Studio và xem kết quả tức thì trên `Player` mà chưa cần render lại.
       - Tab `tools` (**Nền tảng & Cắt cảnh**): Chọn cấu hình nền tảng 1 chạm (`profiles`: TikTok, Douyin, Reels, Shorts, YouTube, Facebook), công cụ "Cắt khoảng lặng tự động" (`POST /api/jobs/{jid}/silence`), công cụ "Chuyển sang khung dọc thông minh (Auto-Reframe)" (`POST /api/jobs/{jid}/reframe`), công cụ "Chọn đoạn hay nhất (Highlights)" (`POST /api/jobs/{jid}/highlights`), và công cụ thiết kế ảnh bìa (`coverDesigner` trong `qa.js`).
       - Tab `qc` (**Kiểm định & Xuất**): Hiển thị bảng điểm Kiểm định chất lượng (`qcPanel` từ `GET /api/jobs/{jid}/qc` với thang điểm 100, các chỉ số LUFS, True Peak, tốc độ đọc, tràn dòng), nút "Dựng lại video" (`POST /api/jobs/{jid}/run`), nút "Đóng gói thư mục đăng" (`POST /api/jobs/{jid}/bundle`), nút "Xuất phụ đề (.srt / .ass / .txt)", và danh sách các bản dựng từ Trình dựng tự do FreeCut (`editedBox`).
     - **Hàng 2 (`section.st-bottom` — `Timeline` đa làn trên Canvas 2D)**:
       - Thanh kéo đổi chiều cao `.tl-resizer` (`140px` – `460px`, lưu vào `localStorage['ic.tlH']`).
       - Thanh công cụ `.tl-bar`: Nút Undo (`Ctrl+Z`), Redo (`Ctrl+Y`, lưu tối đa `MAX_HIST = 80` bước), Cắt tại kim (`S` / `B`), Xóa đoạn tại kim (`Delete`), Khôi phục vùng cắt, Phóng to/Thu nhỏ timeline (`zoom` từ `1x` đến `40x`), trượt ngang.
       - `canvas.tl-canvas`: Vẽ thước thời gian (Ruler), làn **Cắt bỏ** (vùng gạch chéo đỏ bị nhảy qua khi phát và bị loại bỏ khi render), làn **Phụ đề** (các khối câu thoại cho phép kéo dịch chuyển hoặc kéo 2 đầu đổi thời lượng, tự đẩy câu kế tiếp nếu giữ `Shift`), làn **Tiếng nói** (sóng âm `peaks/dub` màu vàng hổ phách), và làn **Tiếng gốc** (sóng âm `peaks/source` màu xanh lục).

4. **Màn hình Kể Chuyện Bằng AI (`#/story` & `#/story/{sid}` — [story.js](file:///C:/iContent/icontent/web/static/js/story.js))**:
   - **Màn hình danh sách (`#/story`)**:
     - Hộp tạo nhanh `.sy-create`: Chọn cách tạo (`Viết sẵn kịch bản`, `Chỉ có ý tưởng để AI viết`, `Từ bộ ảnh có sẵn`), nhập tiêu đề, nội dung/ý tưởng, chọn khung hình (`9:16`, `16:9`, `1:1`), phong cách tranh (8 phong cách trong `STYLES`), giọng đọc.
     - Lưới `.sy-grid` hiển thị các câu chuyện đã tạo.
   - **Màn hình chỉnh sửa câu chuyện (`#/story/{sid}`)**:
     - Thanh đầu `.sy-head`: Tên truyện, khung hình, phong cách tranh, nguồn vẽ ảnh (`image_provider`), ước tính thời lượng (`total()`), nút "Vẽ tất cả cảnh chưa có ảnh", nút "Mở trong trình dựng", nút "Dựng thành video".
     - Cột trái `.sy-scenes`: Danh sách thẻ cảnh `.sy-card`. Mỗi cảnh có khung ảnh xem trước (nút Vẽ lại bằng AI, Tải ảnh lên, Chọn từ kho ảnh, Sửa ảnh trong miniPaint, Chọn lại ảnh từ lịch sử `history`), ô sửa lời dẫn (`s.text`), ô sửa mô tả tranh vẽ (`s.prompt`), danh sách nhân vật xuất hiện trong cảnh (`s.characters`), chọn góc máy chuyển động Ken Burns (`zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `pan_up`, `drift`, `still`), chọn kiểu chuyển cảnh riêng và nút nghe thử giọng đọc của cảnh.
     - Cột phải `.sy-side`: Khung Kết quả video, Khung Nhân vật (mỗi nhân vật lưu tối đa 4 ảnh mẫu `refs` để giữ đồng nhất khuôn mặt), Khung Chuyển cảnh & Thẻ Mở đầu/Kết thúc (`intro`/`outro`), Khung Phong cách ảnh, Khung Giọng đọc, Khung Phụ đề & Nhạc nền.

5. **Màn hình Quy Trình Tự Động (`#/flow` & `#/flow/{wid}` — [workflow.js](file:///C:/iContent/icontent/web/static/js/workflow.js))**:
   - **Màn hình danh sách (`#/flow`)**: Lưới 5 mẫu quy trình dựng sẵn (`TEMPLATES` từ `/api/workflow/nodes`) + nút tạo quy trình trống + danh sách các quy trình đã lưu.
   - **Màn hình thiết kế quy trình (`#/flow/{wid}`)**:
     - Bố cục 3 cột (`.wf-body`):
       - Cột trái `.wf-palette`: Thư viện 13 loại khối chia làm 4 nhóm (`Đầu vào`: Ý tưởng, Kịch bản có sẵn, Bộ ảnh có sẵn; `Nội dung & hình ảnh`: AI viết kịch bản, Chia thành các cảnh, Vẽ mẫu nhân vật, Vẽ ảnh các cảnh; `Âm thanh`: Đọc lời dẫn, Nhạc nền; `Dựng & hoàn thiện`: Dựng thành video, Tạo thumbnail, Mở trình dựng, Xuất thành phẩm).
       - Cột giữa `.wf-chain`: Chuỗi các khối nối tiếp nhau bằng mũi tên. Mỗi khối hiện trạng thái trực tiếp (`idle`, `running`, `done`, `error`), thông điệp kết quả, nút chạy từ bước này (`runFrom(node.id)`), nút di chuyển lên/xuống và nút xóa bước.
       - Cột phải `.wf-insp`: Biểu mẫu chỉnh thông số chi tiết của khối đang chọn + danh sách sản phẩm đầu ra (Xem video, Xem thumbnail, Mở câu chuyện, Mở thư mục).

6. **Màn hình Thiết Kế Thumbnail (`#/thumb` & `#/thumb/{kind}/{tid}` — [thumbnail.js](file:///C:/iContent/icontent/web/static/js/thumbnail.js))**:
   - **Cây DOM (`.th-body` — 3 cột)**:
     - Cột trái `.th-left`: Chọn khung hình (`16:9` 1280×720, `9:16` 1080×1920, `1:1` 1080×1080), danh sách khung hình trích xuất từ video/câu chuyện + tải ảnh nền riêng, công cụ chỉnh nền (Làm tối nền, Tối viền Vignette, Làm mờ nền, Nhuộm màu nền) và danh sách các lớp (`doc.layers`) hỗ trợ ẩn/hiện, khóa, đổi thứ tự.
     - Cột giữa `.th-center`: Thanh công cụ thêm lớp (`Thêm chữ`, `Thêm ảnh / tách nền`, `Mũi tên`, `Khung chữ nhật`, `Vòng tròn`, `Tem nổ (Badge)`, `Emoji`, `Undo`, `Redo`), bàn vẽ `canvas.th-canvas` hỗ trợ kéo thả, co giãn 8 nút neo và căn chỉnh đường gióng tự động, cùng hộp xem thử kích thước thật trên điện thoại `.th-minirow` (`canvas` thu nhỏ 168px).
     - Cột phải `.th-right`: Lưới 8 mẫu bố cục nhanh (`TEMPLATES`), công cụ "AI gợi ý chữ giật tít" (`POST /api/thumbs/{kind}/{tid}/suggest`), và bảng thuộc tính chi tiết của lớp đang chọn (nội dung chữ, cỡ chữ, phông chữ, màu chữ, màu viền, đổ bóng, nền hộp, góc xoay, hoặc công cụ **Tách nền tự động** bằng thuật toán Flood-Fill khoảng cách màu từ 4 góc ảnh).

---

### 3. Design System, CSS Tokens & UI Helpers

#### 3.1. Hệ Thống Thiết Kế CSS ([icontent/web/static/style.css](file:///C:/iContent/icontent/web/static/style.css))
- **Bảng màu chủ đạo (`:root` CSS Variables — Phong cách "Phòng Thu Tối Ấm / Broadcast Dark")**:
  - Nền: `--bg: #0b0a09`, `--bg-elev: #121110`, `--panel: #171513`, `--panel-2: #1e1b18`, `--panel-3: #26221e`, `--panel-hi: #2f2a25`.
  - Đường viền: `--border: #2a2622`, `--border-hi: #3c3630`, `--border-focus: #ffb432`.
  - Văn bản: `--text: #f3efe9`, `--text-dim: #a89f93`, `--text-mute: #6e665c`.
  - Màu nhấn thương hiệu (Amber): `--amber: #ffb432`, `--amber-hi: #ffc759`, `--amber-lo: #3a2a10`, `--amber-glow: rgba(255, 180, 50, 0.18)`.
  - Màu tín hiệu phòng thu: `--live: #ff5a3c` (Đỏ cam), `--ok: #3ecf8e` (Xanh lá đạt chuẩn), `--info: #56b4ff` (Xanh dương), `--warn: #ffb432` (Vàng cảnh báo), `--err: #ff5a52` (Đỏ lỗi).
- **Typography & Phông chữ Offline**:
  - `--font-sans: 'Be Vietnam Pro', 'Segoe UI', system-ui, -apple-system, sans-serif` (nạp từ 6 file `.woff2` nội bộ trong `/static/fonts/`).
  - `--font-mono: 'JetBrains Mono', 'Cascadia Mono', Consolas, monospace` (nạp từ 3 file `.woff2` nội bộ, bật `font-variant-numeric: tabular-nums` cho mọi bộ đếm thời gian và dung lượng).
- **Kích thước & Bo góc**:
  - `--sidebar-w: 228px`, `--topbar-h: 54px`, `--radius-sm: 6px`, `--radius: 10px`, `--radius-lg: 14px`.
- **Responsive Breakpoints**:
  - `@media (max-width: 1400px)`: Thu hẹp bảng điều khiển phải của Kể chuyện và Quy trình.
  - `@media (max-width: 1300px)`: Thu hẹp bố cục 3 cột của Studio xuống `280px 1fr 310px`.
  - `@media (max-width: 1250px)`: Chuyển lưới Tạo video (`.dash-cols`) và Cài đặt (`.set-grid`) về 1 cột dọc.
  - `@media (max-width: 900px)`: Thu gọn Sidebar từ `228px` xuống `64px` (chỉ hiện icon, ẩn nhãn chữ `.nav-item span` và `.sidebar-foot`).
  - `@media (max-width: 640px)`: Đưa các lưới thẻ về 1 cột đơn.

#### 3.2. Các UI Helpers & Custom Primitives Tái Sử Dụng Nhiều Nhất ([icontent/web/static/js/core.js](file:///C:/iContent/icontent/web/static/js/core.js))
1. **`el(tag, attrs, ...children)`**: Hàm khởi tạo phần tử DOM thuần túy thay thế JSX. Tự động gắn `className`, `style` (dạng chuỗi hoặc object), thuộc tính `dataset`, sự kiện `on*` (`onclick`, `oninput`...), thuộc tính boolean (`disabled`, `checked`, `hidden`, `selected`), và gắn đệ quy mảng con.
2. **`icon(name)`**: Sinh phần tử `<svg class="ico">` từ từ điển 52 biểu tượng vector đường nét (`ICONS`).
3. **`api(method, path, body, raw)`**: Hàm gọi REST API trung tâm. Nếu `res.status === 403` và payload có trường `detail.license`, tự động gọi `notifyLicenseLocked(detail.license)` để bật màn hình khóa bản quyền. Tự bóc tách thông báo lỗi tiếng Việt từ `detail` và ném `Error(msg)`.
4. **`busy(btn, fn)`**: Vô hiệu hóa nút bấm (`btn.disabled = true`, thêm class `.is-busy`), thực thi hàm bất đồng bộ `fn()`, tự bắt lỗi đẩy ra `toast(e.message, 'error')` và khôi phục nút trong khối `finally`.
5. **`openModal(contentNode, opts)`**: Hiển thị hộp thoại có `role="dialog"`, `aria-modal="true"`, tự động bẫy phím `Tab` / `Shift+Tab` trong danh sách phần tử khả tiêu (`FOCUSABLE`), bắt phím `Escape` và trả về đối tượng `{ close, root, box }` để đóng hộp thoại và trả lại tiêu điểm (`prevFocus.focus()`).
6. **`confirmDialog(title, message, { okText, cancelText, danger })`**: Trả về `Promise<boolean>` cho các thao tác cần xác nhận (xóa dữ liệu, rời trang chưa lưu).
7. **`popMenu(anchor, items)`**: Hiển thị menu ngữ cảnh nổi định vị thông minh theo `getBoundingClientRect()` của nút bấm, hỗ trợ điều hướng bằng phím mũi tên `ArrowDown`/`ArrowUp`/`Home`/`End`/`Escape`.
8. **`toast(msg, kind, opts)`**: Hiển thị thông báo góc dưới bên phải kèm nút hành động tùy chọn (`opts.actions`) và tự thu hồi sau `timeout`.
9. **`chimeOk()`**: Tổng hợp âm thanh chuông báo hoàn thành 2 nốt nhạc (`587.33 Hz` D5 và `880 Hz` A5) bằng `AudioContext` Oscillator mà không cần file âm thanh rời.

---

## PHẦN 3: STATE MANAGEMENT & DATA LIFECYCLE

### 1. Kiến Trúc Quản Lý Trạng Thái (Global Stores & Contexts)

#### 1.1. Frontend Global State (`S` trong [icontent/web/static/js/core.js](file:///C:/iContent/icontent/web/static/js/core.js))
Ứng dụng SPA quản lý trạng thái dùng chung qua singleton `S` kết hợp cơ chế Observer (`queueListeners`, `voiceHooks`, `licenseListeners`):

- **State Schema của `S`**:
  - `S.status`: `Object | null` — Kết quả từ `GET /api/status` (`version`, `ffmpeg`, `nvenc`, `cuda`, `ocr`, `speakers`, `separator`, `offline`, `ai: {translate, image, voices}`, `translator: {provider, model, ready, chosen_ready, label, hint}`, `tts_engine`, `vieneu_ready`).
  - `S.cfg`: `Object | null` — Cấu hình hợp nhất hiện hành (`config.yaml` + `DEFAULTS`).
  - `S.defaults`: `Object | null` — Bản gốc `DEFAULTS` từ `config.py`.
  - `S.userCfg`: `Object | null` — Phần cấu hình do người dùng ghi đè trong `config.yaml`.
  - `S.cfgPath`: `string` — Đường dẫn tuyệt đối tới `config.yaml`.
  - `S.voices`: `{ edge: Array, vieneu: Array, vox: Array, vox_ready: boolean, mine: Array }` — Danh sách giọng đọc các bộ.
  - `S.langs`: `Array<{code, name, flag, tts}>` — 10 ngôn ngữ đích.
  - `S.srcLangs`: `Array<{code, name}>` — 12 ngôn ngữ nguồn.
  - `S.fonts`: `Array<{name, label, installed, recommended}>` — Danh sách phông chữ kiểm tra trên Windows.
  - `S.presets`: `Array<{id, name, desc, builtin, overrides}>` — Danh sách cấu hình mẫu.
  - `S.profiles`: `Array<{id, name, sub, desc, overrides, checks}>` — 6 cấu hình nền tảng đăng.
  - `S.queue`: `Array<QueueItem>` — Danh sách hàng đợi xử lý đồng bộ mỗi `1.2s` (khi có tác vụ đang chạy) hoặc `4.5s` (khi rảnh).
  - `S.chime`: `boolean` — Bật/tắt âm báo hoàn thành (`localStorage['ic.chime'] !== '0'`).
  - `S.lastStudio`: `string` — Mã `jobId` mở gần nhất trong Studio (`localStorage['ic.lastStudio']`).
  - `S.prefillUrl`: `string` — URL chuyển tiếp từ `#/discover` hoặc `#/home` sang `#/new`.
  - `S.prefillTitle`: `string` — Tiêu đề chuyển tiếp sang `#/new`.
  - `S.studio`: `Object | null` — Trạng thái phiên làm việc Studio đang mở:
    - `jobId`: `string`
    - `job`: `Object` (chi tiết từ `GET /api/jobs/{jid}`)
    - `segments`: `Array<Segment>` (danh sách câu thoại đang chỉnh sửa trên RAM)
    - `cuts`: `Array<[number, number]>` (danh sách các khoảng thời gian bị cắt bỏ `[start, end]`)
    - `overrides`: `Object` (các tùy chọn dựng riêng của job này)
    - `selectedId`: `number | null` (ID câu thoại đang chọn)
    - `dirty`: `number` (bộ đếm số thay đổi chưa lưu lên đĩa)
    - `saving`: `boolean` (cờ đang ghi xuống API)

- **Các Actions / Mutations trên `S`**:
  - `loadStatus()`: Gọi `GET /api/status`, cập nhật `S.status` và gọi `renderSysPills()` cập nhật các thẻ phần cứng ở chân Sidebar.
  - `loadConfig()` / `ensureConfig()`: Gọi `GET /api/config`, nạp `S.cfg`, `S.defaults`, `S.userCfg`, `S.langs`, `S.srcLangs`.
  - `loadVoices()`: Gọi `GET /api/voices`, cập nhật `S.voices` và kích hoạt mọi callback trong `voiceHooks`.
  - `startQueuePolling()` / `pollSoon()`: Vòng lặp bất đồng bộ gọi `GET /api/queue`. So sánh `prevStates: Map<qid, state>` với kết quả mới: nếu một mục chuyển từ `"running"` sang `"done"`, phát chuông `chimeOk()` và hiện `toast("Hoàn tất: ...", "success")` kèm nút "Mở trong Studio"; nếu chuyển sang `"error"`, hiện `toast` lỗi kèm nút mở `#/new`. Kích hoạt mọi listener trong `queueListeners`.

#### 1.2. Backend In-Memory & Persistent Stores

1. **`Studio` Queue Store ([icontent/web/server.py](file:///C:/iContent/icontent/web/server.py))**:
   - **Schema `QueueItem`**: `qid` (8 ký tự hex), `source` (URL/path), `kind` (`"video" | "story" | "merge" | "prefetch"`), `title`, `options` (`dict`), `from_stage` (`str | None`), `state` (`"queued" | "running" | "done" | "error" | "Canceled"`), `stage` (`str`), `message` (`str`), `progress` (`float | None`), `job_id` (`str`), `output` (`str`), `error` (`str`), `created` (`float`), `started` (`float`), `finished` (`float`), `logs` (`list[str]`, giới hạn tối đa 300 dòng, mỗi dòng cắt ở 240 ký tự), `cancel` (`threading.Event`).
   - **Mutations**:
     - `enqueue(sources, options, from_stage, titles)`: Tạo `QueueItem` với `kind="video"`, cắt danh sách `self.items` nếu vượt quá `150` mục (xóa các mục đã kết thúc cũ nhất), đánh thức `self._work.set()`.
     - `enqueue_story(sid, title)`: Nếu câu chuyện `sid` đã có trong hàng đợi ở trạng thái `queued`/`running` thì trả về mục đó (chống bấm đúp), ngược lại thêm mục `kind="story"`.
     - `enqueue_merge(spec)`: Tạo bản ghi trong `MergeStore` và xếp hàng `kind="merge"`.
     - `enqueue_prefetch()`: Xếp hàng tải trước mô hình Whisper và VieNeu (`kind="prefetch"`).
     - `cancel(qid)`: Đặt `it.cancel.set()`; nếu đang `"queued"` thì chuyển ngay sang `"Canceled"`.
     - `retry(qid)`: Tạo mục hàng đợi mới kế thừa `source`, `title`, `options` và tự tính `from_stage` từ bước đã hoàn thành gần nhất trong `meta.json` để không phải chạy lại từ đầu.

2. **`Tasks` Interactive Background Store ([icontent/web/content_api.py](file:///C:/iContent/icontent/web/content_api.py))**:
   - Quản lý các tác vụ bất đồng bộ ngắn hạn (`write`, `split`, `char_gen`, `speech`, `flow:{wid}`).
   - **Schema**: `{ id, kind, running, progress, message, result, error, created }`.
   - **Mutations**: `start(kind, fn)` tạo luồng daemon có tên `ui-task-{kind}` (được `Studio._on_event` bỏ qua để không trộn log vào hàng đợi video), giữ tối đa `200` task gần nhất.

3. **`StoryStore` ([icontent/story.py](file:///C:/iContent/icontent/story.py))**:
   - Quản lý khóa đồng bộ theo từng câu chuyện (`_lock(sid)`) và trạng thái các cảnh đang vẽ (`_drawing: dict[str, set[str]]`, trong đó `"*"` biểu thị đang vẽ hàng loạt).
   - Mỗi câu chuyện lưu tại `workspace/stories/{sid}/story.json` qua cơ chế ghi nguyên tử (`.tmp` -> `os.replace`).

4. **`WorkflowStore` ([icontent/workflow.py](file:///C:/iContent/icontent/workflow.py))**:
   - Quản lý các quy trình tại `workspace/workflows/{wid}/workflow.json` và tập hợp sự kiện dừng `_stops: dict[str, threading.Event]`.

5. **`MergeStore` ([icontent/montage.py](file:///C:/iContent/icontent/montage.py))**:
   - Lưu danh sách các bản ghép video tại `workspace/merges/index.json` (giữ tối đa 100 bản ghi).

6. **`Trends` & `TitleTranslator` Cache ([icontent/trends.py](file:///C:/iContent/icontent/trends.py))**:
   - `Trends._cache`: Bộ nhớ đệm kết quả xu hướng Bilibili/Douyin có `TTL = 600s` (10 phút).
   - `TitleTranslator._mem`: Bộ nhớ đệm bản dịch tiêu đề tiếng Trung -> tiếng Việt lưu bền vững tại `workspace/trends_titles_vi.json` (tối đa `3.000` tiêu đề).

7. **`localai.TASKS` ([icontent/localai.py](file:///C:/iContent/icontent/localai.py))**:
   - Theo dõi tiến độ tải và kiểm thử 3 gói AI offline (`translate`, `image`, `voices`), bao gồm tốc độ tải `speed` (MB/s), thời gian còn lại `eta` (giây), và cờ hủy `cancel`.

---

### 2. Local Storage, Session Storage & Disk Persistence

#### 2.1. Browser Storage (`localStorage` & `sessionStorage`)

| Kho lưu trữ | Key | Kiểu dữ liệu / Giá trị | Mục đích & Vòng đời |
| :--- | :--- | :--- | :--- |
| `localStorage` | `ic.chime` | `'1'` hoặc `'0'` | Bật/tắt chuông báo khi hàng đợi làm xong video. |
| `localStorage` | `ic.lastStudio` | `string` (`jobId`) | Mở lại đúng dự án gần nhất khi bấm vào mục Studio trên thanh bên. |
| `localStorage` | `ic.onboarded` | `'1'` | Đánh dấu đã hoàn thành hoặc bỏ qua hộp thoại hướng dẫn lần đầu. |
| `localStorage` | `ic.version` | `string` (`"0.1.0"`) | So sánh với `status.version` để hiện hộp thoại "Có gì mới" sau khi nâng cấp. |
| `localStorage` | `ic.newOptions` | `JSON Object` | Lưu các tùy chọn ghi đè trên trang `#/new`. |
| `localStorage` | `ic.hide.offlinehint` | `'1'` | Ẩn khung gợi ý tải Mô-đun AI miễn phí trên Trang chủ. |
| `localStorage` | `ic.tlH` | `number` (`140`..`460`) | Chiều cao khung Timeline trong Studio. |
| `localStorage` | `ic.inspTab` | `'line' \| 'options' \| 'tools' \| 'qc'` | Tab đang mở của khung Inspector trong Studio. |
| `localStorage` | `ic.clipProfile` | `string` | Cấu hình nền tảng đang chọn trong Studio. |
| `localStorage` | `ic.grp.<storeKey>.<groupId>` | `'1'` hoặc `'0'` | Trạng thái đóng/mở của từng nhóm cài đặt trong `OptionsForm`. |
| `localStorage` | `ic.disc.tab`, `ic.disc.cat`, `ic.disc.dur`, `ic.disc.orient`, `ic.disc.sort`, `ic.disc.recipe` | `string` | Giữ bộ lọc trên trang Khám phá (`#/discover`). |
| `localStorage` | `ic.voice.text`, `ic.voice.lang`, `ic.voice.engine`, `ic.voice.voice`, `ic.voice.speed` | `string` | Lưu nháp văn bản (tối đa 30.000 ký tự) và cấu hình đọc trên trang `#/voice`. |
| `localStorage` | `ic.merge.name`, `ic.merge.aspect`, `ic.merge.fit`, `ic.merge.trans`, `ic.merge.dur` | `string` | Lưu cấu hình trên trang Ghép video (`#/merge`). |
| `sessionStorage` | `ic.lib.kind`, `ic.lib.sort` | `string` | Giữ bộ lọc loại sản phẩm và thứ tự sắp xếp trong phiên làm việc của `#/library`. |
| `sessionStorage` | `ic.settings.focus` | `string` (`id` phần tử) | Cuộn tự động tới đúng mục khi chuyển hướng sang `#/settings`. |

#### 2.2. Cấu Trúc Lưu Trữ Trên Đĩa Cứng (Disk Persistence)

1. **Thư mục gốc ứng dụng (`C:\iContent\`)**:
   - `config.yaml`: Cấu hình người dùng ghi đè lên `DEFAULTS`.
   - `keys.json`: Các khóa API do người dùng nhập trong Cài đặt.
   - `presets.json`: Các cấu hình mẫu do người dùng tự lưu thêm ngoài 6 mẫu dựng sẵn.
   - `trends_saved.json`: Danh sách các video xu hướng người dùng bấm "Lưu để làm sau".

2. **Thư mục dữ liệu cục bộ của Windows (`%LOCALAPPDATA%\iContent\`)**:
   - `license.json`: Lưu trạng thái dùng thử và khóa bản quyền (`first_seen`, `last_seen`, `key`). Có cơ chế chống quay ngược đồng hồ hệ thống (`now + 3600 < last_seen` -> báo lỗi `"Đồng hồ máy tính đã bị chỉnh lùi"`).
   - `trial.dat`: Bản sao lưu thời điểm kích hoạt dùng thử đầu tiên (`first_seen` + `last_seen`) để giữ nguyên thời hạn dùng thử kể cả khi xóa `license.json`.
   - `cookies/{site}.txt`: Các file cookie định dạng Netscape (`douyin.txt`, `tiktok.txt`, `bilibili.txt`, `youtube.txt`, `facebook.txt`).
   - `assets/{kind}/`: Lưu trữ file người dùng tải lên từ giao diện (`video`, `music`, `logo`, `image`, `thumb_bg`).
   - `voices/index.json` và `voices/{vid}.wav` + `voices/{vid}_raw.*`: Kho mẫu giọng cá nhân ("Giọng của tôi") đã lọc ồn và cắt 8 giây rõ nhất ở tần số `24000 Hz` mono.
   - `ai/`: Chứa các gói Mô-đun AI miễn phí tải về:
     - `ai/llama/`: `llama-server.exe` và các DLL CPU/CUDA.
     - `ai/models/qwen2.5-3b-instruct-q4_k_m.gguf`: Mô hình dịch thuật offline (~1.93 GB).
     - `ai/sd/`: `sd.exe` (Vulkan/CPU) và `sdxl_vae.safetensors` + `sd_turbo.safetensors` (~2.25 GB).
     - `ai/vox/Qwen3-TTS-12Hz-0.6B-Base/`: Mô hình đọc đa ngôn ngữ (~2.41 GB).

3. **Thư mục làm việc (`./workspace/`)**:
   - `workspace/{job_id}/`:
     - `meta.json`: Toàn bộ siêu dữ liệu `JobMeta` (tiêu đề, thời lượng, kích thước, trạng thái 5 bước `stages`, `hardsub_box`, `cuts`, `overrides`, `speaker_map`, `speakers`, `post`, `reframe`).
     - `segments.json`: Danh sách câu thoại `Segment` (`id`, `start`, `end`, `text`, `vi`, `speaker`, `gender`, `audio_path`, `custom_audio`, `words`).
     - `source.mp4`, `audio_16k.wav`, `vocals.wav`, `bgm.wav`, `clean_band.mp4`, `dub.wav`, `sub.vi.srt`, `sub.orig.srt`, `sub.ass`, `cover.jpg`, `cover_project.json`, `thumb_project.json`, `thumbnail.jpg`, `final.mp4`, `peaks_source.json`, `peaks_dub.json`, `tts/seg_0001.wav`, `edited/*.mp4`.
   - `workspace/stories/{sid}/`: `story.json`, `scenes/{scid}.png`, `scenes/{scid}_*.png`, `scenes/{scid}.wav`, `chars/{cid}_*.png`, `music.*`, `sub.ass`, `sub.vi.srt`, `story.mp4`, `thumb_project.json`, `thumbnail.jpg`.
   - `workspace/workflows/{wid}/`: `workflow.json` và `files/*`.
   - `workspace/merges/`: `index.json` và `{mid}_thumb.jpg`.

---

## PHẦN 4: TOÀN BỘ LOGIC NGHIỆP VỤ & KẾT NỐI HỆ THỐNG (BUSINESS LOGIC ENGINE)

### 1. Chi Tiết Từng Luồng Nghiệp Vụ Cốt Lõi (Business Flows)

#### Luồng 1: Pipeline 5 Bước Dịch & Lồng Tiếng Video ([icontent/pipeline.py](file:///C:/iContent/icontent/pipeline.py))
- **Kích hoạt**: Người dùng dán URL/file tại `#/new` -> bấm "Bắt đầu làm video" -> `POST /api/queue` -> `Studio.enqueue` -> luồng `icontent-worker` gọi `run_pipeline(source, cfg, job_id, from_stage, should_cancel)`.
- **Chuẩn bị Job ID**:
  - Nếu `source` là file cục bộ: `job_id = "{stem}_{sha1(resolved_path)[:8]}"`.
  - Nếu `source` là URL: `job_id = "url_{sha1(source)[:10]}"`.
- **Bước 1 — Tải Video (`stage = "download"`, [icontent/download.py](file:///C:/iContent/icontent/download.py))**:
  - Nếu là file cục bộ có đuôi thuộc `{.mp4, .mkv, .mov, .webm, .avi, .flv, .m4v}`: copy vào `workspace/{job_id}/source.mp4` (hoặc remux/transcode sang H.264 `.mp4` nếu khác định dạng).
  - Nếu là URL Douyin rút gọn (`v.douyin.com` hoặc `iesdouyin.com`): gọi `_resolve_douyin()` giải địa chỉ chuyển hướng lấy `modal_id` 19 chữ số, sau đó gọi API `https://www.iesdouyin.com/web/api/v2/aweme/iteminfo/?item_ids={vid}` hoặc phân tích `window._ROUTER_DATA` lấy link phát không watermark (`play_addr` thay `playwm` bằng `play`), tải luồng video với `Referer: https://www.douyin.com/`.
  - Với các trang khác (YouTube, TikTok, Bilibili, Facebook, Xiaohongshu): gọi `python -m yt_dlp --no-playlist --newline --force-overwrites --socket-timeout {timeout} -f "{fmt}" --merge-output-format mp4 --write-info-json --no-write-comments`.
  - **Cơ chế tự phục hồi khi tải lỗi**:
    - Nếu cấu hình `--cookies-from-browser` nhưng trình duyệt đang mở khóa database (lỗi `Could not copy Chrome cookie database` / `Permission denied`): tự động thử lại không dùng cookie trình duyệt.
    - Nếu YouTube/Bilibili trả lỗi `HTTP Error 403`: tự động thử lại lần lượt với `--extractor-args youtube:player_client=ios,web` rồi `android,web` và cuối cùng hạ xuống `-f best`.
  - Sau khi có `source.mp4`: gọi `probe_media(source.mp4)` lấy `duration`, `width`, `height`, `fps` lưu vào `meta.json`.

- **Bước 2 — Nghe Thoại & Đọc Phụ Đề Gốc (`stage = "asr"`, [icontent/asr.py](file:///C:/iContent/icontent/asr.py) & [icontent/hardsub.py](file:///C:/iContent/icontent/hardsub.py))**:
  - Trích xuất âm thanh `audio_16k.wav` (`ffmpeg -vn -ac 1 -ar 16000 -c:a pcm_s16le`).
  - Chạy `faster-whisper` (`WhisperModel(model_name, device, compute_type)`). Nếu đang cấu hình `cuda` mà gặp lỗi thiếu thư viện (`cublas64_12.dll`, `cudnn`, `out of memory`), tự động hạ xuống `device="cpu", compute_type="int8"` và chạy lại.
  - Nếu `asr.word_align == True`: gọi `align.refine_segments()` dùng `stable-ts` căn chỉnh chính xác mốc thời gian từng từ.
  - **Dò và đọc phụ đề cứng trên hình (`hardsub.py`)**:
    - Nếu `hardsub.clean == True` hoặc `ocr_subtitles != "off"`:
      - Gọi `detect_hardsub_box(video_path)`: lấy mẫu tối đa 28 khung hình ở nửa dưới video (`y >= 0.50 * H`), dùng `RapidOCR` (hoặc fallback bằng đạo hàm Sobel dọc + gom vùng MSER). Loại bỏ các hộp chữ góc trên/dưới là logo/handle (`is_corner_badge`: rộng `< 0.30*W`, cao `< 0.08*H`, sát lề). Tính phân vị `percentile(10)` và `percentile(90)` của tọa độ các hộp chữ để đóng khung `hardsub_box = [x, y, w, h]`.
      - Nếu `ocr_mode == "always"` hoặc (`ocr_mode == "auto"` và Whisper nghe ra `< 3` câu): quét OCR tại `hardsub_box` với tốc độ `4.0 fps`, gộp các khung hình liên tiếp có độ tương đồng chuỗi `SequenceMatcher.ratio() >= 0.78` thành các đoạn `Segment` và hợp nhất với kết quả Whisper qua `_merge_asr_and_ocr()`.
  - **Nhận diện nhiều người nói (`speakers.py`)**:
    - Nếu `tts.voice_match == "multi"`: chạy `diarize_segments()` trích xuất vector đặc trưng giọng nói (bằng mô hình `sherpa-onnx` 3dspeaker hoặc vector đặc trưng phổ 15 chiều gồm F0, phương sai F0, độ sáng phổ và 12 dải năng lượng log-mel từ 90Hz đến 4200Hz), phân cụm Agglomerative Cosine Clustering (ngưỡng khoảng cách `0.18`, tối đa `4` người nói), đo F0 từng cụm để gán nhãn `spk_1`, `spk_2` kèm giới tính `male`/`female`.

- **Bước 3 — Dịch Thuật Ngữ Cảnh (`stage = "translate"`, [icontent/translate.py](file:///C:/iContent/icontent/translate.py))**:
  - Tiền xử lý:
    - Nếu `hanviet_detect == True` và ngôn ngữ gốc là tiếng Trung (`zh`): gọi `hanviet.extract_proper_hints()` tìm các cụm 2–3 chữ Hán xuất hiện `>= 2` lần (trừ danh sách từ thông dụng `_COMMON`), tra bảng UniHan chuyển sang âm Hán-Việt viết hoa chữ cái đầu để đưa vào prompt.
    - Nếu `vision_context == True`: gọi `vision.sample_context_frames()` trích xuất `4` khung hình JPEG nén base64 đính kèm vào yêu cầu dịch lô đầu tiên.
  - Chia danh sách câu thoại thành các lô `batch_size = 25` câu. Với mỗi lô, gửi kèm tối đa `3` câu liền trước và `2` câu liền sau làm ngữ cảnh (`context_before`, `context_after`), yêu cầu AI trả về mảng JSON `[{"id": ..., "vi": "..."}]` đảm bảo độ dài câu dịch khớp nhịp thời lượng câu gốc (`dur * 14` ký tự).
  - **Chuỗi dự phòng (Fallback Chain) khi dịch**:
    1. Gọi nhà cung cấp chính (`claude` / `openai` / `gemini` / `deepseek` / `offline`). Với `gemini-auto`, tự động xoay vòng qua danh sách `GEMINI_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-2.0-flash-lite"]` nếu một model bị lỗi `429` / `503` (quá tải hoặc hết hạn mức).
    2. Nếu nhà cung cấp chính thất bại giữa chừng: kiểm tra nếu máy đã tải gói Dịch offline (`offline.is_ready()`), tự động khởi chạy `llama-server.exe` (`Qwen2.5-3B-Instruct`) để dịch tiếp lô đó.
    3. Nếu chưa có gói Dịch offline: tự động chuyển sang `GoogleTranslator` (`deep-translator`) dịch từng khối gộp `<= 3500` ký tự để pipeline không bao giờ bị đứt gãy.
  - Cuối bước dịch: gọi `_generate_post_info()` tạo 3 tiêu đề gợi ý, 1 đoạn mô tả và 8 hashtag lưu vào `meta.post`.

- **Bước 4 — Tổng Hợp Lồng Tiếng (`stage = "tts"`, [icontent/tts.py](file:///C:/iContent/icontent/tts.py))**:
  - Xác định bộ đọc thực tế (`engine`): nếu ngôn ngữ đích khác `"vi"` và đang chọn `"vieneu"`, tự động chuyển sang `"vox"` (nếu đã tải Qwen3-TTS) hoặc `"edge"`.
  - Với từng câu thoại `seg`:
    - Nếu câu đã có bản thu âm riêng của người dùng (`seg.custom_audio == True` và file tồn tại): giữ nguyên file đó.
    - Nếu chưa có: chọn giọng đọc theo `voice_match` (`fixed`, `auto` theo giới tính F0 ngưỡng `165 Hz`, hoặc `multi` theo `speaker_map`).
    - Nếu `prosody_transfer == True`: gọi `voice.analyze_prosody()` đo cao độ F0 và năng lượng RMS dB của câu gốc so với trung vị toàn bài để cộng/trừ `rate` (`-10%` đến `+15%`), `pitch` (`-12Hz` đến `+12Hz`), và `volume` (`-6dB` đến `+6dB`).
    - Sinh file âm thanh `workspace/{job_id}/tts/seg_{id:04d}.wav`.
  - **Căn chỉnh và ghép rãnh âm thanh (`_assemble_dub_track`)**:
    - Với mỗi câu `seg` có khoảng thời gian cho phép `slot = next_seg.start - seg.start - min_gap_sec`:
      - Nếu thời lượng câu đọc `dur_tts > slot`: tính hệ số tua nhanh `speedup = min(dur_tts / slot, max_speedup)` (mặc định tối đa `1.35x`) và áp dụng bộ lọc `atempo={speedup}` của FFmpeg.
      - Nếu sau khi tua nhanh câu đọc vẫn dài hơn `slot`: dịch lùi mốc bắt đầu của câu kế tiếp tối đa `0.35s` để không đè lên nhau.
      - Nếu khoảng nghỉ trước câu này `>= 0.55s` và `breath_pause_ms > 0`: lùi nhẹ điểm vào câu `90ms` tạo nhịp lấy hơi tự nhiên.
    - Ghép toàn bộ các đoạn WAV vào một rãnh âm thanh hoàn chỉnh `workspace/{job_id}/dub.wav` (tần số `44100 Hz`, 16-bit PCM).

- **Bước 5 — Xóa Sub Gốc, Trộn Nhạc & Dựng Video (`stage = "render"`, [icontent/render.py](file:///C:/iContent/icontent/render.py))**:
  - **Tách nhạc nền ([icontent/separate.py](file:///C:/iContent/icontent/separate.py))**:
    - Nếu `audio.separate_vocals == True`: gọi `separate_bgm()` tạo `bgm.wav` (ưu tiên dùng `audio-separator` với model `UVR-MDX-NET-Inst_HQ_3.onnx`; nếu chưa cài thì dùng bộ lọc khử kênh giữa của FFmpeg).
  - **Xóa phụ đề cứng ([icontent/clean.py](file:///C:/iContent/icontent/clean.py))**:
    - Nếu `hardsub.clean == True` và `hardsub.method == "inpaint"` và có `hardsub_box`: gọi `render_inpaint_band()` cắt riêng dải chữ trên `source.mp4`, dùng RapidOCR/MSER tạo mặt nạ chữ nhị phân nở rộng (dilate `9x5`), chạy thuật toán `cv2.inpaint(..., cv2.INPAINT_TELEA)` và xuất ra dải video `clean_band.mp4` kèm biên mờ feather `7px` để ghép đè lên video gốc.
  - **Tính đường lia máy thông minh ([icontent/vision.py](file:///C:/iContent/icontent/vision.py))**:
    - Nếu `render.aspect == "9:16"` và `render.fit == "reframe"`: gọi `compute_reframe_plan()` phát hiện các điểm cắt cảnh (`editing.detect_scenes`), dùng bộ dò khuôn mặt Haar Cascade (`haarcascade_frontalface_default.xml`) kết hợp trọng tâm chuyển động (`cv2.absdiff`) tính vị trí trung tâm ngang `cx` cho từng cảnh cắt và xuất biểu thức `crop_x_expr` mượt mà cho FFmpeg.
  - **Sinh file phụ đề ASS (`models.export_ass`)**:
    - Chia nhỏ câu thoại thành các cụm hiển thị tối đa `2` dòng (`max_chars_per_line = 26`), tính trọng số thời gian từng từ theo độ dài ký tự và dấu câu (dấu `, ; :` cộng `1.8`, dấu `. ! ?` cộng `3.0`) để gắn thẻ karaoke `{\kf<centiseconds>}` khớp khít với câu đọc `dub.wav`.
  - **Tổng hợp lệnh FFmpeg và xuất `final.mp4`**:
    - Xây dựng `-filter_complex` kết hợp: cắt bỏ các đoạn trong `meta.cuts` và khoảng lặng (`trim_silence`), ghép đoạn Hook 3.5s lên đầu (nếu `hook_first == True`), đè dải xóa sub (`clean_band.mp4` hoặc `delogo`), chuyển khung hình (`blur` / `crop` / `pad` / `reframe`), chỉnh màu (`look`, `color_boost`, `vignette`, `sharpen`), hiệu ứng `auto_zoom`, đóng dấu chữ/logo, đốt phụ đề `ass=sub.ass`, trộn âm thanh (`bgm.wav` + `dub.wav` + `music_path` với `sidechaincompress` ducking và chuẩn hóa `loudnorm` `-14 LUFS`), chèn ảnh bìa `0.25s` đầu (nếu `cover_burn == True`), mã hóa bằng `h264_nvenc` (hoặc `libx264`) và chép thành phẩm sang `output/{safe_title}_{job_id}.mp4`.

---

#### Luồng 2: Kể Chuyện Bằng AI & Giữ Đồng Nhất Nhân Vật ([icontent/story.py](file:///C:/iContent/icontent/story.py) & [icontent/imagegen.py](file:///C:/iContent/icontent/imagegen.py))
- **Chia cảnh & Viết kịch bản (`split_script` / `write_story_from_idea`)**:
  - Người dùng nhập ý tưởng hoặc kịch bản -> gửi tới LLM (Claude / Gemini / DeepSeek / Ollama / Dịch Offline Qwen2.5).
  - Prompt yêu cầu LLM trả về JSON gồm:
    1. Danh sách nhân vật `characters`: `[{"id": "char_1", "name": "...", "appearance": "mô tả ngoại hình cố định bằng tiếng Anh (tuổi, kiểu tóc, màu mắt, trang phục)"}]`.
    2. Danh sách cảnh `scenes`: `[{"text": "lời dẫn tiếng Việt (1-2 câu, 20-45 từ)", "prompt": "mô tả khung cảnh bằng tiếng Anh", "characters": ["char_1"], "camera": "zoom_in|zoom_out|pan_left|pan_right|pan_up|drift"}]`.
  - Nếu không có LLM nào hoạt động, fallback sang hàm `_heuristic_split()` tự tách kịch bản theo đoạn xuống dòng hoặc gom 2 câu một cảnh, tự gán luân phiên các góc máy `CAMERAS`.
- **Ghép mô tả ngoại hình và ảnh mẫu nhân vật khi vẽ (`_full_prompt` & `imagegen.generate_image`)**:
  - Khi vẽ cảnh `sc`, hàm `_full_prompt(story, sc)` tự động ghép:
    `"{scene.prompt}, featuring {char.name} ({char.appearance}), {STYLE_PROMPTS[story.style]}, no text, no watermark, no letters, high detail"`.
  - Thu thập tối đa `4` ảnh mẫu (`ref_images`) từ các nhân vật có mặt trong `sc.characters`.
  - **Cơ chế truyền ảnh mẫu theo từng nguồn vẽ (`imagegen.py`)**:
    - `gemini` (`gemini-2.5-flash-image` / `gemini-2.0-flash-exp-image-generation`): Đính kèm trực tiếp các ảnh mẫu dưới dạng `inlineData` (`image/png` base64) vào mảng `contents.parts` cùng lời nhắc `"Keep the exact same face, hair, clothes and art style as the reference character image(s)."`.
    - `openai` (`gpt-image-1` / `dall-e-3`): Nếu có ảnh mẫu, gọi endpoint `/v1/images/edits` (multipart/form-data với `image[]`); nếu không có ảnh mẫu, gọi `/v1/images/generations`.
    - `fal` (`fal.ai`): Nếu có ảnh mẫu, tự động chuyển sang mô hình giữ khuôn mặt `fal-ai/flux-pulid` với trường `reference_image_url` (data URI); nếu không có ảnh mẫu, dùng `fal-ai/flux/schnell`.
    - `local` (`sd.exe` offline): Chạy `sd.exe -m sd_turbo.safetensors --vae sdxl_vae.safetensors --steps 4 --cfg-scale 1.0`. Nếu có ảnh mẫu nhân vật, truyền ảnh mẫu qua `--init-img "{ref_path}" --strength 0.62` để giữ bố cục và tông màu nhân vật.
- **Dựng câu chuyện thành phim (`render_story`)**:
  - Bước 1: Đọc lời dẫn từng cảnh bằng `tts.synthesize_one()` (hỗ trợ VieNeu, Qwen3-TTS, Edge TTS và Giọng của tôi). Thời lượng mỗi cảnh được tính bằng `max(2.5, dur_voice + 0.35)`.
  - Bước 2: Dựng từng cảnh thành đoạn video tạm `clip_{idx:03d}.mp4` ở `25 fps`. Áp dụng bộ lọc `zoompan` của FFmpeg để tạo chuyển động máy quay Ken Burns mượt mà:
    - `zoom_in`: `z='1+0.12*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'`
    - `zoom_out`: `z='1.12-0.12*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'`
    - `pan_left`: `z='1.12':x='(iw-iw/zoom)*(1-on/{frames})':y='(ih-ih/zoom)/2'`
    - `pan_right`: `z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='(ih-ih/zoom)/2'`
    - `pan_up`: `z='1.12':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)*(1-on/{frames})'`
    - `drift`: `z='1+0.07*on/{frames}':x='(iw-iw/zoom)*(on/{frames})':y='(ih-ih/zoom)*0.4'`
  - Bước 3: Nếu bật thẻ mở đầu (`intro.enabled`) hoặc kết thúc (`outro.enabled`), dùng Pillow vẽ thẻ tiêu đề trên nền cảnh đầu/cuối làm mờ tối (`GaussianBlur(28)` + làm tối `38%`) và xuất thành clip `2.8s` / `3.2s`.
  - Bước 4: Nối tất cả các clip cảnh bằng bộ lọc `xfade` (chuyển cảnh hình ảnh) và `acrossfade` (chuyển cảnh âm thanh), đốt phụ đề `sub.ass` và trộn nhạc nền với hiệu ứng tự động dìm nhạc khi có lời dẫn (`sidechaincompress`).

---

#### Luồng 3: Nhái Giọng Cá Nhân ("Giọng Của Tôi" — [icontent/myvoice.py](file:///C:/iContent/icontent/myvoice.py))
- **Kích hoạt**: Người dùng bấm biểu tượng micro cạnh ô chọn giọng -> mở hộp thoại `openMyVoices()` (`myvoices.js`) -> thu âm trực tiếp qua `MediaRecorder` (`audio/webm;codecs=opus`, tối đa `40s`, hiển thị đồng hồ đo mức âm lượng dB thời gian thực) hoặc tải file âm thanh/video lên -> `POST /api/myvoices?name=...&gender=...`.
- **Xử lý chuẩn hóa mẫu giọng (`add_voice`)**:
  1. Dùng FFmpeg chuyển file tải lên sang WAV `24000 Hz`, 1 kênh (mono), 16-bit PCM, kết hợp bộ lọc lọc tiếng ồn phòng và chuẩn hóa âm lượng:
     `highpass=f=75,lowpass=f=11500,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5:LRA=11`.
  2. Kiểm tra độ dài: nếu `< 2.5s`, từ chối với lỗi `"Đoạn thu quá ngắn (dưới 3 giây)"`.
  3. **Thuật toán chọn đoạn 8 giây rõ nhất (`_pick_best_window`)**:
     - Chia tín hiệu thành các khung `50ms`, tính năng lượng RMS từng khung.
     - Xác định ngưỡng có tiếng nói `thr = max(percentile(rms, 25) * 2.2, max_rms * 0.08)`.
     - Trượt cửa sổ dài `target_sec = 8.0s` (bước trượt `0.25s`) qua toàn bộ bản thu, chấm điểm mỗi cửa sổ theo công thức:
       $$\text{score} = \text{active\_ratio} \times \text{mean\_active\_rms} - \text{clip\_ratio} \times 2.0$$
       (ưu tiên đoạn nói liền mạch, rõ tiếng và phạt nặng đoạn bị rè/vỡ tiếng `peak > 32000`).
     - Cắt đúng cửa sổ 8 giây có điểm cao nhất lưu thành `voices/{vid}.wav` và thêm `80ms`淡入/淡出 (`fade in/out`).
  4. **Tự động nhận diện nội dung câu mẫu (`_transcribe_sample`)**:
     - Chạy `faster-whisper` trên mẫu 8 giây vừa cắt để lấy chuỗi văn bản `ref_text` tương ứng với âm thanh trong mẫu (cần thiết cho kiến trúc Zero-Shot Voice Cloning của VieNeu-TTS và Qwen3-TTS).
  5. Khi đọc văn bản bất kỳ bằng giọng `mine:{vid}`:
     - Nếu đọc tiếng Việt (`tts.py`): truyền `ref_audio = voices/{vid}.wav` và `ref_text` vào `vieneu.infer(text=..., ref_audio=..., ref_text=...)`.
     - Nếu đọc 9 ngôn ngữ khác (`voxtts.py`): truyền `ref_audio` và `ref_text` vào `Qwen3TTSModel.generate_voice_clone(text=..., language=..., ref_audio=..., ref_text=...)`.

---

#### Luồng 4: Kiểm Định Chất Lượng Tự Động (QC — [icontent/qc.py](file:///C:/iContent/icontent/qc.py))
- **Kích hoạt**: Mở tab "Kiểm định & Xuất" trong Studio hoặc gọi `GET /api/jobs/{jid}/qc`.
- **Công thức chấm điểm (Thang điểm 100)**:
  1. **Kiểm tra tốc độ đọc (CPS)**: Với mỗi câu có thời lượng $\ge 0.4\text{s}$, tính $\text{cps} = \frac{\text{len(vi)}}{\text{dur}}$.
     - Đếm số câu $\text{cps} > 17$ (`fast_warn`) và $\text{cps} > 22$ (`fast_bad`).
     - Nếu `fast_bad > 0`: trừ $\min(20, \text{fast\_bad} \times 4)$ điểm (`status = "fail"`).
     - Nếu `fast_warn > 0`: trừ $\min(10, \text{fast\_warn} \times 2)$ điểm (`status = "warn"`).
  2. **Kiểm tra độ dài dòng phụ đề**: Với ngưỡng `limit = max_chars_per_line * 2` (mặc định `52` ký tự cho 2 dòng):
     - Nếu có câu vượt quá `limit * 1.25` (`> 65` ký tự): trừ `10` điểm.
     - Nếu có câu vượt quá `limit` (`> 52` ký tự): trừ `5` điểm.
  3. **Kiểm tra câu chưa dịch**: Nếu còn câu có `text` gốc nhưng `vi` rỗng: trừ $\min(25, \text{missing} \times 5)$ điểm (`status = "fail"`).
  4. **Kiểm tra mốc thời gian chồng lấn**: Nếu có câu `seg[i].start < seg[i-1].end - 0.02`: trừ `10` điểm.
  5. **Đo chuẩn âm lượng EBU R128 (`_measure_loudness`)**: Chạy `ffmpeg -af ebur128=peak=true -f null -` trên `final.mp4` để lấy `integrated_lufs`, `true_peak_dbtp`, `lra_lu`:
     - So sánh `diff = abs(integrated_lufs - target_lufs)` (chuẩn `-14.0 LUFS`): nếu `diff > 4.0` trừ `12` điểm (`fail`); nếu `diff > 2.0` trừ `5` điểm (`warn`).
     - Kiểm tra vỡ tiếng (Clipping): nếu `true_peak_dbtp > -0.2 dBTP` trừ `8` điểm (`warn`).
  6. **Kiểm tra thông số kỹ thuật video (`_check_video_specs`)**:
     - So sánh độ lệch thời lượng giữa `final.mp4` và thời lượng dự kiến sau khi trừ các đoạn cắt `cuts`: nếu lệch `> 0.8s` trừ `8` điểm.
     - Kiểm tra có luồng âm thanh (`has_audio`) và khớp tỉ lệ khung hình đích.
- Tổng điểm `score = max(0, 100 - penalty)`, xếp hạng `grade`: `"Tốt"` ($\ge 88$), `"Ổn"` ($70 - 87$), `"Cần xem lại"` ($< 70$).

---

#### Luồng 5: Dây Chuyền Quy Trình Tự Động 13 Bước ([icontent/workflow.py](file:///C:/iContent/icontent/workflow.py))
- **Kích hoạt**: Người dùng bấm "Chạy quy trình" hoặc "Chạy từ bước này" trên `#/flow/{wid}` -> `POST /api/workflows/{wid}/run` (`{from_node}`) -> khởi tạo luồng nền `Tasks.start("flow:{wid}", ...)` gọi `WorkflowStore.run(wid, from_node)`.
- **Cơ chế Ngữ cảnh dùng chung (`ctx`)**:
  - Khi quy trình chạy, một câu chuyện liên kết (`wf.story_id`) được tạo hoặc nạp lại từ `StoryStore`.
  - Hvis `from_node` được chỉ định: các bước nằm trước `from_node` được giữ nguyên trạng thái, quy trình bắt đầu thực thi tuần tự từ `from_node` trở đi.
  - **Logic thực thi từng loại khối (`NODE_TYPES`)**:
    1. `idea`: Đọc `topic`, `audience`, `scenes`, `aspect` ghi vào `story.idea`, `story.scene_target`, `story.aspect`.
    2. `script`: Đọc văn bản kịch bản có sẵn `text` ghi vào `story.script`.
    3. `images`: Lấy danh sách ảnh người dùng tải lên trong `workspace/workflows/{wid}/files/`, tạo mỗi ảnh thành 1 cảnh trong `story.scenes` qua `stories.scenes_from_images()`.
    4. `ai_write`: Gọi `stories.write_from_idea(sid)` nhờ LLM viết kịch bản hoàn chỉnh từ ý tưởng.
    5. `split`: Gọi `stories.split(sid)` chia kịch bản thành các cảnh kèm danh sách nhân vật và lời nhắc vẽ tranh.
    6. `char_refs`: Duyệt từng nhân vật trong `story.characters`; nếu nhân vật chưa đủ số ảnh mẫu `count` (1–4), gọi `stories.generate_character_ref()` vẽ ảnh chân dung mẫu trên nền trung tính.
    7. `draw`: Cập nhật `story.style`, `story.image_provider`, sau đó gọi `stories.generate_all_images(sid, overwrite=...)` vẽ ảnh cho toàn bộ các cảnh.
    8. `voice`: Cập nhật `story.language`, `story.tts_engine`, `story.voice`, `story.speed`, rồi gọi `tts.synthesize_one()` tạo sẵn file `.wav` cho từng cảnh.
    9. `music`: Gán nhạc nền và âm lượng `music_volume` (`0.0` – `0.6`) vào `story`.
    10. `render`: Gán cấu hình chuyển cảnh, phụ đề, thẻ mở đầu/kết thúc rồi gọi `stories.render(sid)` xuất thành video `story.mp4`.
    11. `thumbnail`: Khởi tạo dự án Thumbnail cho câu chuyện (`thumbs.get_project`), nếu chọn `auto_ai` thì gọi `thumbs.suggest_texts()` lấy tiêu đề ngắn từ AI, sau đó dùng Pillow vẽ ảnh bìa `thumbnail.jpg` theo mẫu đã chọn (`tpl`).
    12. `editor`: Gọi `editor.prepare_story_for_editor(story)` chuẩn bị từng cảnh rời và mở cửa sổ trình dựng FreeCut `http://editor.localhost:{port}/?icontent_story={sid}`.
    13. `export`: Sao chép video thành phẩm, phụ đề `.srt`, ảnh `thumbnail.jpg` và ghi file `kich_ban.txt` ra thư mục đích (`output/{safe_name}/` hoặc thư mục tùy chỉnh).

---

#### Luồng 6: Hệ Thống Bản Quyền Ed25519 & Dùng Thử 7 Ngày ([icontent/license.py](file:///C:/iContent/icontent/license.py) & [icontent/_ed25519.py](file:///C:/iContent/icontent/_ed25519.py))
- **Mã máy (Machine ID)**:
  - Đọc `MachineGuid` từ Registry `HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid` (hoặc fallback sang `platform.node() + uuid.getnode()`).
  - Băm `SHA-256("icontent.v1|" + raw)` lấy 16 ký tự hex viết hoa, định dạng thành `XXXX-XXXX-XXXX-XXXX`.
- **Chế độ Phiên bản (`edition()`)**:
  - `"dev"`: Bản phát triển, luôn mở khóa (`locked() == False`), không hiện thông báo bản quyền.
  - `"trial"`: Dùng thử `TRIAL_DAYS = 7` ngày kể từ `first_seen`. Kiểm tra chống chỉnh lùi giờ hệ thống (`now + 3600 < last_seen` -> khóa ngay). Để chống xóa file lách hạn dùng thử, dấu thời gian được ghi đồng thời vào cả `%LOCALAPPDATA%\iContent\license.json` và `%LOCALAPPDATA%\iContent\trial.dat` (luôn lấy `min(first_seen)` và `max(last_seen)` giữa 2 file).
  - `"activated"`: Bắt buộc nhập mã bản quyền ngay từ đầu (`TRIAL_DAYS = 0`).
- **Cấu trúc & Xác thực Mã Bản Quyền (`verify_key`)**:
  - Định dạng khóa: `IC1.<payload_base64url>.<signature_base64url>`.
  - `payload` sau khi giải mã Base64-URL là chuỗi JSON chứa:
    - `plan`: Gói bản quyền (`"pro"`, `"lifetime"`, `"monthly"`, `"yearly"`).
    - `name` / `email` / `id`: Thông tin người sở hữu.
    - `exp`: Thời điểm hết hạn (Unix timestamp hoặc chuỗi `"YYYY-MM-DD"`, rỗng = vĩnh viễn).
    - `machine` hoặc `machines`: Mã máy được cấp phép (nếu có và khác `"*"`, bắt buộc phải khớp với `machine_id()` của máy hiện tại).
  - `signature`: Chữ ký 64 bytes được kiểm tra bằng hàm `_ed25519.verify(pub_bytes, payload_raw, sig_bytes)` (cài đặt thuật toán đường cong Edwards25519 thuần Python theo RFC 8032 trên trường hữu hạn $p = 2^{255} - 19$).
  - Hỗ trợ kích hoạt trực tuyến (`activate(code)`): Nếu người dùng nhập mã ngắn (chưa có tiền tố `IC1.`), gửi `POST {server_url}/api/activate` với `{code, machine_id, version}` để đổi lấy khóa `IC1.<payload>.<sig>` đã ký gắn với mã máy đó.

---

#### Luồng 7: Cầu Nối Trình Dựng Đa Làn FreeCut & Chỉnh Sửa Ảnh miniPaint
1. **Cầu nối FreeCut Editor ([icontent/editor.py](file:///C:/iContent/icontent/editor.py))**:
   - Khi mở một Job video trong FreeCut (`POST /api/editor/open` với `{job: jid}`):
     - Mở trình duyệt Chromium `--app=http://editor.localhost:{port}/?icontent_job={jid}`.
     - Bản FreeCut gọi `POST /api/editor/jobs/{jid}/prepare`. Backend kiểm tra hoặc dựng một bản video sạch không đốt phụ đề (`editor_clean.mp4` trong thư mục job) để người dùng có thể chỉnh sửa lớp phụ đề tiếng Việt tách rời trên track Text của FreeCut.
     - Trả về manifest gồm URL video sạch, thông số `width`, `height`, `fps`, `duration` và danh sách `segments` kèm tọa độ hộp phụ đề.
     - Khi người dùng bấm "Gửi về iContent" trong FreeCut: gửi luồng nhị phân `PUT /api/editor/result?job={jid}&name=...` lưu vào `workspace/{jid}/edited/{name}.mp4` và copy ra `output/`.
2. **Cầu nối miniPaint (`window.IContentPaintBridge` trong [imagelab.js](file:///C:/iContent/icontent/web/static/js/imagelab.js) & [icontent-vi.js](file:///C:/iContent/icontent/web/static/vendor/minipaint/icontent-vi.js))**:
   - Trang `/static/vendor/minipaint/index.html` khởi tạo đối tượng `window.IContentPaintBridge` cung cấp các phương thức điều khiển trực tiếp các lớp nội bộ của miniPaint (`File_open`, `File_save`, `Layers`, `Base_state`, `Tools_translate`):
     - `loadUrl(url, name)`: Xóa các lớp cũ và nạp ảnh từ URL vào canvas.
     - `loadProject(data)` / `exportProject()`: Đọc/xuất toàn bộ cấu trúc đa lớp (`.json` của miniPaint) để lưu kèm ảnh tại `/api/images/{name}/project` hoặc `/api/jobs/{jid}/cover/project`.
     - `exportBlob(type, quality)`: Gộp các lớp hiển thị trên canvas tạm và xuất `Blob` PNG/JPEG.
     - `addCenteredText(text)`: Chèn lớp chữ mới canh giữa khung với phông `Be Vietnam Pro`, viền đen và đổ bóng.
     - `autoLevels()` / `sharpen()`: Tự động cân bằng sáng tối theo phân vị `1%` – `99%` hoặc chạy tích chập làm nét `3x3` trực tiếp trên `ImageData` của lớp đang chọn.

---

#### Luồng 8: Bộ Chẩn Đoán Lỗi Tự Động ([icontent/fixes.py](file:///C:/iContent/icontent/fixes.py))
- Hàm `diagnose(error_text, stage, source)` đối chiếu nội dung lỗi với 15 mẫu biểu thức chính quy (Regex) theo thứ tự ưu tiên để trả về `{ code, title, cause, steps, actions }`:
  1. `cookie_locked`: Trình duyệt đang mở khóa file cookie -> Nút `"Thử lại ngay"` + `"Nạp file cookies.txt"`.
  2. `need_cookie`: Douyin/TikTok/Bilibili/YouTube chặn tải bắt đăng nhập (`Fresh cookies`, `Sign in to confirm you're not a bot`) -> Hiện khung nạp Cookie cho đúng trang đó + nút `"Thử lại sau khi nạp"`.
  3. `rate_limit`: Bị chặn tạm thời (`HTTP Error 429`) -> Khuyên đợi vài phút + nạp Cookie.
  4. `video_unavailable`: Video riêng tư hoặc đã xóa -> Nút `"Mở link gốc trong trình duyệt"`.
  5. `geo_blocked`: Chặn vùng quốc gia.
  6. `network`: Đứt mạng / DNS / SSL timeout (`timed out`, `ConnectionResetError`) -> Nút `"Thử lại"`.
  7. `ytdlp_outdated`: Trang nguồn đổi cấu trúc (`Unable to extract`, `Unsupported URL`) -> Nút `"Cập nhật bộ tải video"` (`POST /api/fixes/update-ytdlp` chạy `pip install -U yt-dlp`).
  8. `no_api_key`: Chưa nhập API key -> Nút `"Bật dịch offline miễn phí"` + `"Lấy Gemini key miễn phí"` + `"Dùng tạm Google dịch"`.
  9. `bad_api_key`: Key sai hoặc hết hạn (`401`, `invalid x-api-key`) -> Nút mở Cài đặt hoặc bật Dịch offline.
  10. `ai_quota`: Hết hạn mức hoặc quá tải (`429`, `503`, `RESOURCE_EXHAUSTED`, `insufficient_quota`) -> Nút `"Tải mô-đun AI miễn phí"` + `"Đổi nhà cung cấp AI"`.
  11. `model_corrupt`: Tải dở mô hình Whisper/VieNeu/HuggingFace (`incompleteread`, `safetensorError`) -> Nút `"Xóa file tải dở và thử lại"` (`POST /api/fixes/repair-models` quét xóa mọi file `.incomplete`, `.lock`, `.part` hoặc `< 64 bytes` trong `.cache/huggingface/hub`).
  12. `disk_full`: Đầy ổ đĩa (`No space left on device`, `Errno 28`).
  13. `gpu_oom`: Tràn bộ nhớ VRAM/RAM (`CUDA out of memory`) -> Nút `"Chuyển sang chế độ nhẹ (CPU)"` (tự động ghi `asr.device="cpu"`, `asr.model="medium"`, `render.codec="libx264"`).
  14. `ffmpeg_missing`: Chưa có FFmpeg -> Nút `"Chạy bộ cài đặt"` (`POST /api/fixes/open` với `target="installer"`).
  15. `bad_media`: File video tải về bị hỏng (`moov atom not found`, `Invalid data found`) -> Nút `"Tải lại từ đầu"` (`POST /api/fixes/redownload` xóa `source.mp4` và xếp hàng lại từ bước `download`).

---

### 2. Ma Trận Toàn Bộ API & Tích Hợp Hệ Thống (API & External Integration Matrix)

#### 2.1. Nhóm API Máy Chủ Chính ([icontent/web/server.py](file:///C:/iContent/icontent/web/server.py))

| HTTP Method | Endpoint / URL | Payload Request | Response Data Schema | Xử lý lỗi & Ràng buộc |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/ui/ping` | Rỗng | `{"ok": true}` | Miễn kiểm tra khóa bản quyền; cập nhật `app.state.last_seen`. |
| `POST` | `/api/ui/bye` | Rỗng (`sendBeacon`) | `{"ok": true}` | Đặt `app.state.bye_at = time.time()` để chuẩn bị tắt server sau `4s` nếu không còn tab nào mở. |
| `GET` | `/` | Rỗng | HTML (`index.html`) | Trả về `Cache-Control: no-cache`. |
| `GET` | `/api/status` | Rỗng | `{version, ffmpeg, nvenc, cuda, ocr, speakers, separator, offline, ai, translator, tts_engine, vieneu_ready, onboarding}` | Kết quả kiểm tra phần cứng được cache trong `_STATUS_CACHE` có `TTL = 30s`. |
| `GET` | `/api/config` | Rỗng | `{config, defaults, user, path, languages, source_languages}` | Luôn trả về cấu hình hợp nhất mới nhất. |
| `PUT` | `/api/config` | `{user: dict} \| dict` | `{ok: true, config: dict}` | Ghi ra `config.yaml`, xóa `_STATUS_CACHE` và gọi `st.reload_config()`. |
| `GET` | `/api/about` | Rỗng | `{app, tagline, version, author, highlights, coffee}` | Miễn kiểm tra khóa bản quyền. |
| `GET` | `/api/fonts` | Rỗng | `{fonts: [{name, label, installed, recommended}]}` | Kiểm tra sự tồn tại của các file `.ttf`/`.ttc` trong `C:\Windows\Fonts` và `%LOCALAPPDATA%\Microsoft\Windows\Fonts`. |
| `GET` | `/api/presets` | Rỗng | `{presets: Array}` | Hợp nhất 6 `BUILTIN_PRESETS` với `presets.json`. |
| `PUT` | `/api/presets` | `{name, desc, overrides}` | `{presets: Array}` | Nếu `name` rỗng trả về `400`. |
| `DELETE` | `/api/presets/{pid}` | Rỗng | `{presets: Array}` | Chỉ xóa được preset do người dùng tạo. |
| `GET` | `/api/keys` | Rỗng | `{keys: {KEY_NAME: {set, source, hint}}}` | Che mật khẩu, chỉ trả về 4 ký tự đầu và 3 ký tự cuối (`hint`). |
| `PUT` | `/api/keys` | `{name: str, value: str}` | `{ok: true, keys: dict}` | Lưu vào `keys.json` và cập nhật `os.environ`. |
| `POST` | `/api/keys/test` | `{provider, model, base_url, api_key_env}` | `{ok: true, sample: str}` | Dịch thử câu `"你好，朋友们"`; nếu lỗi trả về `400` kèm nguyên nhân tiếng Việt. |
| `GET` | `/api/license` | Rỗng | `{edition, status, locked, days_left, trial_days, machine_id, plan, holder, expires_at, message}` | Miễn kiểm tra khóa bản quyền. |
| `POST` | `/api/license` | `{key: str}` | `{ok: true, license: dict}` | Xác thực chữ ký Ed25519 hoặc gọi máy chủ kích hoạt; nếu sai trả về `400`. |
| `POST` | `/api/onboard/gemini` | `{key: str}` | `{ok: true, sample: str, model: str}` | Kiểm tra key Gemini, lưu vào `keys.json` và đổi `config.yaml` sang dùng `gemini-auto`. |
| `POST` | `/api/models/prefetch` | Rỗng | `{ok: true, item: QueueItem}` | Xếp hàng tải trước model Whisper và VieNeu. |
| `GET` | `/api/offline` | Rỗng | `{ready, running, step, progress, message, error, ...}` | Trạng thái mô hình dịch thuật `llama-server`. |
| `POST` | `/api/offline/setup` | Rỗng | `dict` (trạng thái `offline`) | Bắt đầu tải `llama-server` và model GGUF. |
| `POST` | `/api/offline/cancel` | Rỗng | `dict` | Dừng tải gói dịch offline. |
| `GET` | `/api/trends/categories` | Rỗng | `{categories: Array, recipes: Array}` | Danh mục chủ đề và công thức tìm kiếm Douyin/Bilibili. |
| `GET` | `/api/trends/videos` | Query: `cat`, `refresh` | `{items: Array, source: str, warning: str}` | Lấy danh sách xu hướng; dịch sơ bộ tiêu đề qua từ điển nhanh. |
| `GET` | `/api/trends/topics` | Query: `refresh` | `{items: Array, source: str, warning: str}` | Lấy bảng xếp hạng từ khóa nóng Douyin/Bilibili. |
| `POST` | `/api/trends/translate` | `{texts: list[str]}` | `{translations: dict[str, str]}` | Dịch tối đa 60 tiêu đề một lần bằng AI/Google có lưu cache đĩa. |
| `GET` | `/api/trends/search` | Query: `q`, `platform`, `limit` | `{items: Array}` | Tìm video trực tiếp trên Bilibili API hoặc `ytsearch` (timeout `45s`). |
| `GET` | `/api/trends/saved` | Rỗng | `{items: Array}` | Đọc `trends_saved.json`. |
| `PUT` | `/api/trends/saved` | `{items: Array}` | `{ok: true, count: int}` | Lưu tối đa 300 mục vào `trends_saved.json`. |
| `GET` | `/api/images` | Rỗng | `{items: [{name, size, modified, url, has_project}]}` | Liệt kê ảnh trong `%LOCALAPPDATA%\iContent\assets\image`. |
| `PUT` | `/api/images` | Binary body + Query `name` | `{name, size, modified, url, has_project}` | Chỉ nhận `.png, .jpg, .jpeg, .webp`, tối đa `50 MB`. |
| `GET` | `/api/images/{name}` | Rỗng | `FileResponse` | Trả về file ảnh kèm `Cache-Control: no-cache`. |
| `DELETE` | `/api/images/{name}` | Rỗng | `{ok: true}` | Xóa ảnh và file `.json` đi kèm. |
| `GET` | `/api/images/{name}/project` | Rỗng | JSON (dự án nhiều lớp miniPaint) | Trả về `404` nếu ảnh chưa có file dự án `.json`. |
| `PUT` | `/api/images/{name}/project` | JSON body | `{ok: true}` | Giới hạn tối đa `80 MB`. |
| `PUT` | `/api/upload` | Binary body + Query `kind`, `name` | `{ok: true, path: str, name: str, size: int}` | `kind` $\in$ `{"video", "music", "logo", "image", "thumb_bg"}`; tối đa `4 GB` cho video, `80 MB` cho loại khác. |
| `GET` | `/api/voices` | Rỗng | `{edge, vieneu, vox, vox_ready, mine}` | Liệt kê toàn bộ giọng đọc sẵn có. |
| `GET` | `/api/tts/preview` | Query: `engine`, `voice`, `rate`, `pitch`, `lang` | `FileResponse` (`audio/wav`) | Lưu đệm file nghe thử trong `%LOCALAPPDATA%\iContent\voice_previews\`. |
| `GET` | `/api/queue` | Rỗng | `{items: Array<QueueItem>}` | Danh sách hàng đợi sắp xếp mới nhất lên đầu. |
| `POST` | `/api/queue` | `{sources, options, from_stage, titles}` | `{added: Array<QueueItem>}` | Kiểm tra đường dẫn hợp lệ trước khi đưa vào hàng đợi. |
| `POST` | `/api/queue/{qid}/cancel` | Rỗng | `{ok: true}` | Đặt cờ hủy cho tác vụ `qid`. |
| `DELETE` | `/api/queue/{qid}` | Rỗng | `{ok: true}` | Xóa mục đã hoàn tất/lỗi khỏi danh sách hiển thị. |
| `GET` | `/api/jobs` | Rỗng | `{jobs: Array}` | Quét toàn bộ thư mục con trong `workspace/` có `meta.json`. |
| `GET` | `/api/jobs/{jid}` | Rỗng | `{id, meta, segments, files, has_custom_audio}` | Trả về toàn bộ dữ liệu chi tiết của Job cho Studio. |
| `DELETE` | `/api/jobs/{jid}` | Rỗng | `{ok: true}` | Từ chối `409` nếu Job đang chạy trong hàng đợi; thử xóa tối đa 4 lần (tránh khóa file tạm thời của Windows). |
| `PUT` | `/api/jobs/{jid}/segments` | `{segments: Array, cuts: Array}` | `{ok: true, count: int}` | Lưu `segments.json`, `meta.cuts`, và cập nhật lại `sub.vi.srt`, `sub.orig.srt`, `sub.ass`. |
| `PUT` | `/api/jobs/{jid}/lines/{sid}/audio` | Binary body (WAV/WebM/MP3) | `{ok: true, path: str, duration: float}` | Chuẩn hóa bản thu âm câu lẻ về WAV `44100 Hz` mono kèm lọc `highpass=80,lowpass=12000`, đánh dấu `seg.custom_audio = True`. |
| `GET` | `/api/jobs/{jid}/lines/{sid}/audio` | Rỗng | `FileResponse` (`audio/wav`) | Phát lại file âm thanh của câu thoại `sid`. |
| `DELETE` | `/api/jobs/{jid}/lines/{sid}/audio` | Rỗng | `{ok: true}` | Xóa bản thu riêng để dùng lại giọng đọc AI. |
| `POST` | `/api/jobs/{jid}/lines/{sid}/retranslate` | `{style: str, note: str}` | `{ok: true, id: int, vi: str}` | Dịch lại duy nhất câu `sid` có kèm ngữ cảnh 2 câu trước và 2 câu sau. |
| `GET` | `/api/profiles` | Rỗng | `{profiles: Array}` | Trả về 6 cấu hình nền tảng đăng từ `profiles.py`. |
| `POST` | `/api/jobs/{jid}/scenes` | `{threshold: float}` | `{scenes: list[float], count: int}` | Dò điểm chuyển cảnh bằng bộ lọc `scdet` của FFmpeg. |
| `POST` | `/api/jobs/{jid}/reframe` | `{pin_shot: int, cx: float}` | `{reframe: dict}` | Tính toán hoặc ghim tay tọa độ khung dọc `9:16` cho từng cảnh cắt. |
| `POST` | `/api/jobs/{jid}/highlights` | `{count, min_sec, max_sec, mode, create_jobs}` | `{clips: Array, created: Array}` | Tìm các đoạn cao trào 30–60s và có thể cắt thành các Job con độc lập. |
| `GET` | `/api/jobs/{jid}/qc` | Query: `profile` | `{score, grade, checks, metrics}` | Chạy kiểm định chất lượng tự động (cache theo `mtime` của `final.mp4` và `segments.json`). |
| `POST` | `/api/jobs/{jid}/qc` | `{profile: str}` | `{score, grade, checks, metrics}` | Buộc chạy lại kiểm định chất lượng (`force=True`). |
| `POST` | `/api/jobs/{jid}/bundle` | `{title_index, extra_tags, profile}` | `{dir, files, title, hashtags}` | Đóng gói thư mục đăng hoàn chỉnh trong `output/{safe_name}_pack/`. |
| `POST` | `/api/jobs/{jid}/silence` | `{min_silence, keep_pad, noise_db}` | `{cuts: Array, count: int, saved_sec: float}` | Phát hiện các khoảng lặng không trùng câu thoại để đưa vào danh sách cắt bỏ. |
| `POST` | `/api/jobs/{jid}/speakers/detect` | `{max_speakers: int}` | `{speakers: Array, speaker_map: dict, segments: Array}` | Phân cụm người nói và gán giọng tự động. |
| `PUT` | `/api/jobs/{jid}/speakers` | `{speaker_map: dict, speakers: Array}` | `{ok: true, speaker_map: dict}` | Cập nhật giọng đọc cho từng người nói và xóa cache TTS cũ của các câu bị đổi giọng. |
| `PUT` | `/api/jobs/{jid}/options` | `{overrides: dict}` | `{ok: true, overrides: dict}` | Lưu cấu hình dựng riêng của Job vào `meta.overrides`. |
| `POST` | `/api/jobs/{jid}/run` | `{from_stage: str, options: dict}` | `{item: QueueItem}` | Đưa Job vào hàng đợi chạy lại từ bước `from_stage` (`tts` hoặc `render`). |
| `GET` | `/api/jobs/{jid}/export` | Query: `fmt` (`srt\|orig_srt\|ass\|txt`) | `Response` (File tải về) | Xuất file phụ đề theo định dạng yêu cầu. |
| `GET` | `/api/merge/options` | Rỗng | `{transitions: dict}` | Danh sách 13 hiệu ứng chuyển cảnh ghép video. |
| `POST` | `/api/merge` | `{name, items, aspect, fit, transition, trans_dur}` | `{id, qid, item}` | Xếp hàng ghép nhiều video/ảnh. |
| `GET` | `/api/merges` | Rỗng | `{items: Array}` | Lịch sử các bản ghép đã tạo. |
| `GET` | `/api/merges/{mid}/video` | Rỗng | `FileResponse` (`video/mp4`) | Xem hoặc tải bản video đã ghép. |
| `GET` | `/api/merges/{mid}/thumb` | Rỗng | `FileResponse` (`image/jpeg`) | Ảnh thu nhỏ của bản ghép. |
| `DELETE` | `/api/merges/{mid}` | Rỗng | `{ok: true}` | Xóa bản ghép và file video tương ứng. |
| `GET` | `/api/media/info` | Query: `path` | `{path, name, image, duration, width, height}` | Đọc kích thước ảnh hoặc chạy `ffprobe` trên file video thuộc thư mục được phép. |
| `GET` | `/api/jobs/{jid}/file-path` | Query: `name` (`source.mp4\|final.mp4`) | `{path: str}` | Lấy đường dẫn tuyệt đối của video trong Job để đưa sang trang Ghép video. |
| `GET` | `/api/jobs/{jid}/peaks/{name}` | `name` $\in$ `{"source", "dub"}` | `{peaks: list[float], duration: float}` | Trích xuất mảng 1.600 biên độ đỉnh âm thanh chuẩn hóa `0..1` để vẽ sóng âm trên Timeline. |
| `GET` | `/api/jobs/{jid}/cover/candidates` | Query: `count` | `{candidates: [{time, score, url}], current_text, suggested}` | Chấm điểm chọn 6 khung hình đẹp nhất (độ nét Laplacian + độ sáng + khuôn mặt). |
| `POST` | `/api/jobs/{jid}/cover` | `{time, text, burn}` | `{ok: true, time: float, text: str, url: str}` | Tạo ảnh bìa `cover.jpg` tại mốc thời gian `time` kèm chữ tiêu đề. |
| `GET` | `/api/jobs/{jid}/cover.jpg` | Rỗng | `FileResponse` (`image/jpeg`) | Phục vụ ảnh bìa hiện tại của Job. |
| `PUT` | `/api/jobs/{jid}/cover/upload` | Binary body (PNG/JPEG) | `{ok: true, url: str}` | Lưu ảnh bìa đã thiết kế từ Canvas hoặc miniPaint. |
| `PUT` / `GET` | `/api/jobs/{jid}/cover/project` | JSON body / Rỗng | `{ok: true}` / JSON | Lưu/đọc dự án nhiều lớp `cover_project.json`. |
| `POST` | `/api/jobs/{jid}/detect-hardsub` | Rỗng | `{box: [x, y, w, h] \| null}` | Dò tự động khung phụ đề gốc trên `source.mp4`. |
| `GET` | `/api/jobs/{jid}/frame.jpg` | Query: `t`, `w` | `Response` (`image/jpeg`) | Trích xuất khung hình tại giây `t` với chiều rộng `w` (`160..1920`). |
| `GET` | `/api/jobs/{jid}/thumb.jpg` | Rỗng | `FileResponse` (`image/jpeg`) | Tạo và cache ảnh thu nhỏ tại mốc 25% thời lượng video. |
| `GET` | `/api/editor/status` | Rỗng | `{available: bool, url: str}` | Kiểm tra bản build FreeCut trong `icontent/web/editor/index.html`. |
| `POST` | `/api/editor/open` | `{job?: str, story?: str}` | `{ok: true, url: str, already_open: bool}` | Mở cửa sổ trình dựng FreeCut (chống mở trùng nếu heartbeat `< 6s`). |
| `POST` | `/api/editor/heartbeat` | `{job?: str, story?: str}` | `{ok: true}` | Nhịp tim mỗi `3s` từ cửa sổ FreeCut để giữ server không tự tắt. |
| `GET` / `POST` | `/api/editor/jobs/{jid}` & `/prepare` | Rỗng | `{id, title, video_url, width, height, fps, duration, segments, sub_style}` | Chuẩn bị video sạch không phụ đề và dữ liệu các rãnh cho FreeCut. |
| `GET` | `/api/editor/jobs/{jid}/video/{name}` | `name` $\in$ `{"editor_clean.mp4", "source.mp4", "final.mp4"}` | `FileResponse` | Cấp file video cho `editor.localhost`. |
| `PUT` | `/api/editor/result` | Binary body + Query `job`, `story`, `name` | `{ok: true, path: str, output: str, name: str}` | Nhận file MP4 đã xuất từ FreeCut gửi về iContent. |
| `GET` | `/api/jobs/{jid}/edited` | Rỗng | `{items: Array}` | Danh sách các bản video xuất từ trình dựng FreeCut. |
| `GET` / `DELETE` / `POST` | `/api/jobs/{jid}/edited/{name}[/qc\|/reveal]` | Rỗng | JSON / FileResponse | Chạy QC, xem/xóa hoặc mở thư mục chứa bản dựng từ FreeCut. |
| `GET` | `/api/jobs/{jid}/media/{name}` | `name` $\in$ `{"source.mp4", "final.mp4", "dub.wav", "bgm.wav", "vocals.wav", "audio_16k.wav", "clean_band.mp4"}` | `FileResponse` | Phục vụ luồng media có hỗ trợ HTTP Range cho `Player` trong Studio. |
| `GET` | `/api/jobs/{jid}/clip/{sid}` | Rỗng | `FileResponse` (`audio/wav`) | Cắt và trả về đúng đoạn âm thanh gốc của câu thoại `sid` (`tts/orig_{sid:04d}.wav`). |
| `POST` | `/api/jobs/{jid}/reveal` | `{target: "output" \| "workspace"}` | `{ok: true, path: str}` | Mở Windows Explorer (`explorer /select,"..."`) trỏ đúng vào file kết quả. |

#### 2.2. Nhóm API Nội Dung, Kể Chuyện, Quy Trình, Thumbnail & Thư Viện ([icontent/web/content_api.py](file:///C:/iContent/icontent/web/content_api.py))

| HTTP Method | Endpoint / URL | Payload Request | Response Data Schema | Xử lý lỗi & Ràng buộc |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/tasks/{tid}` | Rỗng | `{id, kind, running, progress, message, result, error}` | Poll tiến độ các tác vụ tương tác ngắn hạn (`waitTask` trong `story.js`). |
| `POST` | `/api/speech` | `{text, engine, voice, speed, name}` | `{task: dict}` | Tạo tác vụ nền đọc văn bản dài thành MP3 + SRT (`speech.synthesize_article`). |
| `GET` | `/api/speech` | Rỗng | `{items: Array, dir: str}` | Liệt kê các file MP3 trong `output/giong_doc/`. |
| `GET` / `DELETE` | `/api/speech/file/{name}` | Rỗng | `FileResponse` / `{ok: true}` | Tải/nghe hoặc xóa file MP3 + SRT trong `output/giong_doc/`. |
| `POST` | `/api/speech/reveal` | Rỗng | `{ok: true, path: str}` | Mở thư mục `output/giong_doc/` trong Windows Explorer. |
| `GET` | `/api/myvoices` | Rỗng | `{items: Array}` | Danh sách các mẫu "Giọng của tôi". |
| `POST` | `/api/myvoices` | Binary body + Query `name`, `gender` | `{id, name, gender, dur, ref_text, created, warnings}` | Tối đa `80 MB`; lọc ồn, chọn 8s rõ nhất và nhận diện `ref_text`. |
| `PUT` / `DELETE` | `/api/myvoices/{vid}` | `{name, gender}` / Rỗng | `dict` / `{ok: true}` | Đổi tên/giới tính hoặc xóa mẫu giọng cá nhân. |
| `GET` | `/api/myvoices/{vid}/sample` | Rỗng | `FileResponse` (`audio/wav`) | Nghe lại đoạn mẫu 8 giây đã trích xuất. |
| `GET` | `/api/story/options` | Rỗng | `{styles, cameras, transitions, aspect_ratios, fit_modes, sub_positions, image_providers}` | Toàn bộ danh mục cấu hình cho trang Kể chuyện. |
| `GET` / `POST` | `/api/stories` | Rỗng / `{title, script, idea, aspect, style, voice, tts_engine, language, image_provider, scene_target}` | `{items: Array}` / `Story` | Liệt kê hoặc tạo câu chuyện mới. |
| `GET` / `PUT` / `DELETE` | `/api/stories/{sid}` | `dict` (cập nhật) | `Story` / `{ok: true}` | Đọc, cập nhật hoặc xóa câu chuyện `sid`. |
| `GET` | `/api/stories/{sid}/file/{kind}/{name}` | `kind` $\in$ `{"scenes", "chars", "root"}` | `FileResponse` | Phục vụ ảnh cảnh, ảnh nhân vật, file âm thanh của câu chuyện. |
| `POST` | `/api/stories/{sid}/split` | `{script?, scene_target?}` | `{task: dict}` | Chạy tác vụ nền tách kịch bản thành các cảnh. |
| `POST` | `/api/stories/{sid}/write` | `{idea?, scene_target?, style?}` | `{task: dict}` | Chạy tác vụ nền nhờ AI viết kịch bản rồi tự tách cảnh. |
| `PUT` | `/api/stories/{sid}/scenes/{scid}/image` | Binary body (PNG/JPEG/WebP) | `Story` | Tải ảnh lên cho cảnh `scid` (lưu lịch sử tối đa 8 bản vẽ). |
| `PUT` | `/api/stories/{sid}/scenes-from-image` | Binary body + Query `name` | `{id, image}` | Tạo cảnh mới từ ảnh tải lên hàng loạt. |
| `GET` | `/api/stories/{sid}/scenes/{scid}/prompt` | Rỗng | `{prompt: str, aspect: str, refs: Array}` | Lấy lời nhắc tiếng Anh đầy đủ (kèm mô tả ngoại hình nhân vật) để chép sang công cụ ngoài. |
| `POST` | `/api/stories/{sid}/scenes/{scid}/image/from-library` | `{name: str}` | `Story` | Lấy một ảnh từ kho Chỉnh sửa ảnh gán vào cảnh `scid`. |
| `POST` | `/api/stories/{sid}/scenes/{scid}/image/use` | `{image: str}` | `Story` | Chọn lại một bản vẽ cũ trong `scene.history`. |
| `POST` | `/api/stories/{sid}/scenes/{scid}/generate` | Rỗng | `Story` | Vẽ ảnh AI cho riêng cảnh `scid`. |
| `POST` | `/api/stories/{sid}/generate` | `{overwrite: bool}` | `{task: dict}` | Vẽ hàng loạt mọi cảnh chưa có ảnh (hoặc vẽ đè toàn bộ). |
| `GET` | `/api/stories/{sid}/drawing` | Rỗng | `{scenes: list[str], all: bool}` | Trạng thái các cảnh đang vẽ để giao diện tiếp tục theo dõi khi mở lại trang. |
| `PUT` / `DELETE` | `/api/stories/{sid}/characters/{cid}/ref[/{name}]` | Binary body / Rỗng | `Story` | Thêm (tối đa 4 ảnh) hoặc xóa ảnh mẫu của nhân vật `cid`. |
| `POST` | `/api/stories/{sid}/characters/{cid}/generate` | Rỗng | `{task: dict}` | Dùng AI vẽ thêm 1 ảnh mẫu chân dung cho nhân vật `cid`. |
| `POST` | `/api/stories/{sid}/scenes/{scid}/listen` | Rỗng | `{audio: str, duration: float, story: Story}` | Đọc thử lời dẫn của cảnh `scid`. |
| `POST` | `/api/stories/{sid}/render` | Rỗng | `{item: QueueItem}` | Đưa câu chuyện vào hàng đợi `Studio` để dựng thành video `story.mp4`. |
| `POST` | `/api/stories/{sid}/reveal` | Rỗng | `{ok: true, path: str}` | Mở thư mục chứa video câu chuyện trong Explorer. |
| `GET` | `/api/stories/{sid}/video` | Rỗng | `FileResponse` (`video/mp4`) | Xem hoặc tải video câu chuyện đã dựng. |
| `GET` | `/api/home` | Rỗng | `{continue: Array, recent: Array, counts: dict, total: int}` | Dữ liệu tổng hợp cho Trang chủ. |
| `GET` | `/api/library` | Rỗng | `{items: Array, counts: dict}` | Hợp nhất mọi sản phẩm (`job`, `story`, `flow`, `merge`, `speech`) kèm dung lượng. |
| `GET` | `/api/library/storage` | Rỗng | `{total_bytes, parts, cleanable, disk}` | Thống kê dung lượng từng phần và 5 nhóm file tạm có thể dọn an toàn. |
| `POST` | `/api/library/cleanup` | `{groups: list[str]}` | `{freed: int, deleted: int, failed: int}` | Dọn dẹp an toàn các nhóm file tạm đã chọn (`job_temp`, `story_temp`, `preview`, `editor_clean`, `uploads`). |
| `POST` | `/api/library/delete` | `{items: [{kind, id}], outputs: bool}` | `{deleted: Array, errors: Array, freed: int}` | Xóa hàng loạt sản phẩm khỏi Thư viện (tùy chọn xóa luôn cả file đã xuất trong `output/`). |
| `GET` | `/api/workflow/nodes` | Rỗng | `{node_types: dict, templates: Array}` | Danh mục 13 loại bước và 5 mẫu quy trình dựng sẵn. |
| `GET` / `POST` | `/api/workflows` | Rỗng / `{name, template, nodes}` | `{items: Array}` / `Workflow` | Liệt kê hoặc tạo quy trình mới. |
| `GET` / `PUT` / `DELETE` | `/api/workflows/{wid}` | `dict` / Rỗng | `Workflow` / `{ok: true}` | Đọc, lưu hoặc xóa quy trình `wid`. |
| `POST` / `GET` | `/api/workflows/{wid}/run` | `{from_node: str}` / Rỗng | `{task: dict}` / `{running: bool, workflow: Workflow}` | Chạy quy trình và kiểm tra trạng thái. |
| `POST` | `/api/workflows/{wid}/stop` | Rỗng | `{ok: true}` | Đặt cờ dừng quy trình đang chạy sau bước hiện tại. |
| `PUT` / `GET` | `/api/workflows/{wid}/files[/{name}]` | Binary body / Rỗng | `{name, size, url}` / `FileResponse` | Tải file đính kèm vào quy trình (ảnh, nhạc). |
| `POST` | `/api/workflows/{wid}/nodes/{nid}/reveal` | Rỗng | `{ok: true, path: str}` | Mở thư mục chứa thành phẩm của bước `nid`. |
| `GET` | `/api/thumbs/sources` | Rỗng | `{items: Array}` | Liệt kê mọi video và câu chuyện làm nguồn thiết kế Thumbnail. |
| `GET` / `PUT` | `/api/thumbs/{kind}/{tid}` | `dict` (dự án) | `{project, info}` / `{ok: true}` | Đọc hoặc lưu dự án thiết kế Thumbnail `thumb_project.json`. |
| `PUT` / `GET` | `/api/thumbs/{kind}/{tid}/image` | Binary body (JPEG/PNG) | `{ok: true, path, copy, url}` / `FileResponse` | Lưu ảnh Thumbnail hoàn chỉnh (tự động đặt cùng tên cạnh file video trong `output/`). |
| `POST` | `/api/thumbs/{kind}/{tid}/suggest` | Rỗng | `{items: [{main, sub}]}` | Dùng AI gợi ý 5 cặp chữ giật tít (2–5 từ dòng chính + dòng phụ) cho Thumbnail. |
| `PUT` / `GET` | `/api/thumb-bg[/{name}]` | Binary body / Rỗng | `{name, url}` / `FileResponse` | Tải lên và phục vụ ảnh nền/sticker trong trình thiết kế Thumbnail. |
| `GET` / `POST` | `/api/editor/stories/{sid}[/prepare]` | Rỗng | `{id, title, width, height, fps, scenes, music, intro, outro}` | Chuẩn bị từng cảnh câu chuyện thành clip rời để mở trong trình dựng FreeCut. |

#### 2.3. Nhóm API Chẩn Đoán Sửa Lỗi & Mô-đun AI Miễn Phí ([fixes_api.py](file:///C:/iContent/icontent/web/fixes_api.py) & [localai_api.py](file:///C:/iContent/icontent/web/localai_api.py))

| HTTP Method | Endpoint / URL | Payload Request | Response Data Schema | Xử lý lỗi & Ràng buộc |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/queue/{qid}/retry` | `{options?: dict, from_stage?: str}` | `{item: QueueItem}` | Chạy lại mục lỗi từ bước đã hoàn thành gần nhất. |
| `POST` | `/api/fixes/diagnose` | `{error, stage, source}` | `{code, title, cause, steps, actions}` | Chẩn đoán nguyên nhân lỗi bằng tiếng Việt và trả về danh sách nút khắc phục. |
| `GET` | `/api/fixes/cookies` | Rỗng | `{sites: Array, active_file: str, browser: str}` | Trạng thái nạp cookie của 5 nền tảng (`douyin`, `tiktok`, `bilibili`, `youtube`, `facebook`). |
| `PUT` / `DELETE` | `/api/fixes/cookies/{site}` | `{text: str}` / Rỗng | `{ok, count, path}` / `{ok: true}` | Kiểm tra định dạng Netscape Cookie, lưu vào `%LOCALAPPDATA%\iContent\cookies\{site}.txt` và tự gán vào `config.yaml`. |
| `POST` | `/api/fixes/test-link` | `{url: str}` | `{ok, title, duration, extractor, error, diagnosis}` | Kiểm tra thử khả năng tải 1 URL bằng `yt-dlp --dump-single-json` trong `35s`. |
| `POST` | `/api/fixes/open` | `{target, url}` | `{ok: true}` | Mở link gốc trong trình duyệt hệ thống hoặc mở cửa sổ chạy lại `Cai dat iContent.cmd`. |
| `POST` | `/api/fixes/repair-models` | Rỗng | `{ok, removed, count}` | Quét và xóa các file model tải dở trong `.cache/huggingface/hub`. |
| `POST` | `/api/fixes/redownload` | `{qid: str}` | `{item: QueueItem}` | Xóa `source.mp4` bị hỏng và xếp hàng tải lại từ đầu. |
| `POST` | `/api/fixes/update-ytdlp` | Rỗng | `{ok, message, output}` | Chạy `python -m pip install -U yt-dlp` (timeout `120s`). |
| `GET` | `/api/ai/packs` | Rỗng | `{packs: Array, free_mb: int, devices: Array\|null}` | Trạng thái 3 gói AI offline (`translate`, `image`, `voices`) và dung lượng trống ổ đĩa. |
| `GET` | `/api/ai/devices` | Rỗng | `{devices: [{name, vram_mb, kind}]}` | Liệt kê card đồ họa qua `sd.exe --list-devices` và `nvidia-smi`. |
| `POST` | `/api/ai/packs/{pid}/download` | Rỗng | `dict` (trạng thái task) | Tải gói AI `pid` có hỗ trợ nối tiếp HTTP Range (`206 Partial Content`) khi rớt mạng. |
| `POST` | `/api/ai/packs/{pid}/cancel` | Rỗng | `dict` | Tạm dừng tải gói AI `pid` (giữ nguyên file `.part` để tải tiếp lần sau). |
| `DELETE` | `/api/ai/packs/{pid}` | Rỗng | `{ok: true}` | Dừng tiến trình đang dùng gói đó và xóa file giải phóng ổ đĩa. |
| `POST` | `/api/ai/packs/{pid}/test` | Rỗng | `{ok: true, message: str, image?: str, audio?: str}` | Dịch thử / vẽ thử 1 bức tranh phong cảnh 512×512 / đọc thử 1 câu tiếng Anh bằng gói đã tải. |
| `GET` | `/api/ai/test-image` & `/test-audio` | Rỗng | `FileResponse` | Trả về ảnh vẽ thử (`test_out.png`) hoặc câu đọc thử (`test_voice.wav`). |

---

## PHẦN 5: BẢNG TRUY VẾT TÍNH NĂNG (FEATURE TRACEABILITY MATRIX)

| ID | Tên chức năng | File Giao diện (UI) | File Logic / Service | File State / Store | Luồng kích hoạt & Xử lý chính | Trạng thái |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **F01** | Khởi động Desktop App, Splash Screen & Tự tắt khi đóng cửa sổ | [splash.html](file:///C:/iContent/icontent/web/static/splash.html), [keepalive.js](file:///C:/iContent/icontent/web/static/js/keepalive.js), [conn.js](file:///C:/iContent/icontent/web/static/js/conn.js) | [appwin.py](file:///C:/iContent/icontent/appwin.py), [cli.py](file:///C:/iContent/icontent/cli.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `app.state.last_seen`, `app.state.bye_at` | Chạy `iContent Studio.cmd` -> `appwin.run_app()` -> kiểm tra single-instance -> mở Chromium `--app` với `splash.html` -> khởi chạy `uvicorn` -> `keepalive.js` gửi `/api/ui/ping` mỗi `5s` và `/api/ui/bye` khi đóng cửa sổ -> `_watch_close()` tắt server sau `4s` nếu không còn tác vụ bận. | Hoàn thiện |
| **F02** | Kiểm soát Bản quyền Ed25519 & Dùng thử 7 ngày | [license.js](file:///C:/iContent/icontent/web/static/js/license.js), [settings.js](file:///C:/iContent/icontent/web/static/js/settings.js) | [license.py](file:///C:/iContent/icontent/license.py), [_ed25519.py](file:///C:/iContent/icontent/_ed25519.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `%LOCALAPPDATA%\iContent\license.json`, `trial.dat` | Middleware `same_origin_only` kiểm tra `license.locked()` trên mọi request `/api/*` -> xác thực chữ ký số Ed25519 (`IC1.<payload>.<sig>`) gắn với `MachineGuid` hoặc đếm ngược 7 ngày dùng thử có chống chỉnh lùi đồng hồ. | Hoàn thiện |
| **F03** | Hướng dẫn lần đầu (Onboarding) & Kết nối nhanh Gemini | [onboard.js](file:///C:/iContent/icontent/web/static/js/onboard.js) | [onboard.py](file:///C:/iContent/icontent/onboard.py), [keys.py](file:///C:/iContent/icontent/keys.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `localStorage['ic.onboarded']`, `keys.json`, `config.yaml` | Khi mở app lần đầu chưa có key AI -> bật modal `maybeShowOnboarding()` -> người dùng dán `GEMINI_API_KEY` -> `POST /api/onboard/gemini` dịch thử câu mẫu, lưu key và cấu hình `gemini-auto`. | Hoàn thiện |
| **F04** | Trang chủ Tổng quan & Dán link làm ngay | [home.js](file:///C:/iContent/icontent/web/static/js/home.js) | [content_api.py](file:///C:/iContent/icontent/web/content_api.py), [library.py](file:///C:/iContent/icontent/library.py) | `S.prefillUrl` ([core.js](file:///C:/iContent/icontent/web/static/js/core.js)) | Mở `#/home` -> gọi `GET /api/home` lấy danh sách việc đang làm dở (`continue`) và việc gần đây (`recent`) + dán link chuyển thẳng sang `#/new`. | Hoàn thiện |
| **F05** | Khám phá Xu hướng Bilibili / Douyin & Dịch tiêu đề hàng loạt | [discover.js](file:///C:/iContent/icontent/web/static/js/discover.js) | [trends.py](file:///C:/iContent/icontent/trends.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `Trends._cache`, `trends_titles_vi.json`, `trends_saved.json` | Mở `#/discover` -> gọi `/api/trends/videos` hoặc `/api/trends/search` -> lọc theo thời lượng/khung hình -> gọi `/api/trends/translate` dịch tiêu đề sang tiếng Việt -> bấm "Đưa vào làm" hoặc "Lưu để làm sau". | Hoàn thiện |
| **F06** | Tiếp nhận Video, Tải video đa nền tảng & Xoay vòng chống chặn | [dashboard.js](file:///C:/iContent/icontent/web/static/js/dashboard.js), [options.js](file:///C:/iContent/icontent/web/static/js/options.js) | [download.py](file:///C:/iContent/icontent/download.py), [pipeline.py](file:///C:/iContent/icontent/pipeline.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `Studio.items` (`server.py`), `workspace/{jid}/meta.json` | Dán nhiều link hoặc kéo thả file vào `#/new` -> `POST /api/queue` -> `download_video()` giải link Douyin không logo hoặc gọi `yt-dlp` kèm xoay vòng `player_client` khi gặp lỗi 403. | Hoàn thiện |
| **F07** | Nhận dạng giọng nói (Whisper), Đọc chữ trên hình (OCR) & Căn chỉnh từng từ | [dashboard.js](file:///C:/iContent/icontent/web/static/js/dashboard.js), [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js) | [asr.py](file:///C:/iContent/icontent/asr.py), [hardsub.py](file:///C:/iContent/icontent/hardsub.py), [align.py](file:///C:/iContent/icontent/align.py) | `workspace/{jid}/segments.json`, `meta.hardsub_box` | Bước `asr` chạy `faster-whisper` (tự fallback CPU nếu lỗi CUDA) + `detect_hardsub_box()` & `ocr_subtitle_track()` bằng RapidOCR + hợp nhất câu thoại và căn chỉnh từ qua `stable-ts`. | Hoàn thiện |
| **F08** | Phân cụm nhiều người nói (Speaker Diarization) & Tự chọn giọng Nam/Nữ | [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js), [inspector.js](file:///C:/iContent/icontent/web/static/js/inspector.js) | [speakers.py](file:///C:/iContent/icontent/speakers.py), [voice.py](file:///C:/iContent/icontent/voice.py) | `meta.speakers`, `meta.speaker_map`, `segments.json` | Trích xuất embedding giọng nói bằng `sherpa-onnx` hoặc phổ 15 chiều -> phân cụm Cosine Clustering -> đo cao độ F0 (ngưỡng `165 Hz`) gán nhãn Nam/Nữ và cho phép gán giọng riêng trong Studio. | Hoàn thiện |
| **F09** | Dịch thuật Ngữ cảnh AI, Phiên âm Hán-Việt & Chuỗi dự phòng 3 tầng | [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js), [settings.js](file:///C:/iContent/icontent/web/static/js/settings.js) | [translate.py](file:///C:/iContent/icontent/translate.py), [hanviet.py](file:///C:/iContent/icontent/hanviet.py), [offline.py](file:///C:/iContent/icontent/offline.py) | `segments.json`, `meta.post` | Phát hiện tên riêng Hán-Việt (`hanviet.py`) + đính kèm ảnh ngữ cảnh (`vision.py`) -> dịch theo lô 25 câu qua Claude/Gemini/DeepSeek -> nếu lỗi tự chuyển sang Dịch Offline (`llama-server` Qwen2.5-3B) -> Google Translate. | Hoàn thiện |
| **F10** | Tổng hợp Lồng tiếng Đa động cơ (VieNeu, Qwen3-TTS, Edge TTS) & Prosody Transfer | [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js), [options.js](file:///C:/iContent/icontent/web/static/js/options.js) | [tts.py](file:///C:/iContent/icontent/tts.py), [voxtts.py](file:///C:/iContent/icontent/voxtts.py), [voice.py](file:///C:/iContent/icontent/voice.py) | `workspace/{jid}/tts/*.wav`, `dub.wav` | Tổng hợp từng câu thoại, đo cảm xúc gốc (`analyze_prosody`), tự co giãn tốc độ đọc `atempo` tối đa `1.35x`, chèn nhịp lấy hơi `90ms` và ghép thành `dub.wav`. | Hoàn thiện |
| **F11** | Nhái giọng cá nhân ("Giọng của tôi" — Zero-Shot Voice Cloning) | [myvoices.js](file:///C:/iContent/icontent/web/static/js/myvoices.js) | [myvoice.py](file:///C:/iContent/icontent/myvoice.py), [tts.py](file:///C:/iContent/icontent/tts.py), [voxtts.py](file:///C:/iContent/icontent/voxtts.py) | `%LOCALAPPDATA%\iContent\voices\index.json`, `voices/*.wav` | Thu âm qua micro hoặc tải file -> lọc ồn FFmpeg -> trượt cửa sổ chọn 8 giây rõ nhất -> Whisper phiên âm câu mẫu -> VieNeu / Qwen3-TTS đọc mọi văn bản bằng giọng người dùng. | Hoàn thiện |
| **F12** | Tách nhạc nền, Xóa phụ đề cứng (Inpaint/Delogo), Smart Reframe & Dựng phim | [player.js](file:///C:/iContent/icontent/web/static/js/player.js), [inspector.js](file:///C:/iContent/icontent/web/static/js/inspector.js) | [separate.py](file:///C:/iContent/icontent/separate.py), [clean.py](file:///C:/iContent/icontent/clean.py), [vision.py](file:///C:/iContent/icontent/vision.py), [render.py](file:///C:/iContent/icontent/render.py) | `bgm.wav`, `clean_band.mp4`, `sub.ass`, `final.mp4` | Tách nhạc nền UVR-MDX-NET -> xóa sub bằng OpenCV Telea Inpainting -> tính đường lia máy 9:16 theo khuôn mặt -> trộn nhạc `sidechaincompress` ducking, chuẩn hóa `-14 LUFS` và đốt phụ đề karaoke ASS. | Hoàn thiện |
| **F13** | Phòng thu Studio: Xem thử tức thì, Timeline đa làn Canvas & Thu âm từng câu | [studio.js](file:///C:/iContent/icontent/web/static/js/studio.js), [player.js](file:///C:/iContent/icontent/web/static/js/player.js), [timeline.js](file:///C:/iContent/icontent/web/static/js/timeline.js), [inspector.js](file:///C:/iContent/icontent/web/static/js/inspector.js) | [server.py](file:///C:/iContent/icontent/web/server.py), [editing.py](file:///C:/iContent/icontent/editing.py), [highlights.py](file:///C:/iContent/icontent/highlights.py) | `S.studio`, `segments.json`, `meta.json` | Đồng bộ `<video>` gốc + dải xóa sub + `<audio>` lồng tiếng + phụ đề DOM thời gian thực; kéo thả biên câu và cắt bỏ đoạn thừa trên Canvas Timeline (Undo/Redo 80 bước); cắt khoảng lặng & trích đoạn cao trào. | Hoàn thiện |
| **F14** | Kiểm định chất lượng tự động (QC) & Đóng gói thư mục xuất bản | [inspector.js](file:///C:/iContent/icontent/web/static/js/inspector.js), [qa.js](file:///C:/iContent/icontent/web/static/js/qa.js) | [qc.py](file:///C:/iContent/icontent/qc.py), [bundle.py](file:///C:/iContent/icontent/bundle.py), [cover.py](file:///C:/iContent/icontent/cover.py), [profiles.py](file:///C:/iContent/icontent/profiles.py) | `meta.json`, `output/{name}_pack/` | Đo chuẩn âm lượng EBU R128 (`LUFS`, `True Peak`), tốc độ đọc CPS, độ dài dòng, lệch thời lượng -> chấm điểm trên thang 100 -> xuất gói đăng gồm `video.mp4`, `cover.jpg`, `subtitle.vi.srt`, `post_info.txt`. | Hoàn thiện |
| **F15** | Kể chuyện bằng AI (AI Storyboard) & Giữ đồng nhất khuôn mặt nhân vật | [story.js](file:///C:/iContent/icontent/web/static/js/story.js) | [story.py](file:///C:/iContent/icontent/story.py), [imagegen.py](file:///C:/iContent/icontent/imagegen.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `StoryStore`, `workspace/stories/{sid}/story.json` | Viết kịch bản từ ý tưởng -> chia cảnh & trích xuất ngoại hình nhân vật -> vẽ ảnh qua 8 nguồn AI kèm tối đa 4 ảnh mẫu nhân vật -> đọc lời dẫn từng cảnh -> dựng video Ken Burns `zoompan` + chuyển cảnh `xfade`. | Hoàn thiện |
| **F16** | Dây chuyền Quy trình tự động 13 loại bước (Workflow Builder) | [workflow.js](file:///C:/iContent/icontent/web/static/js/workflow.js) | [workflow.py](file:///C:/iContent/icontent/workflow.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `WorkflowStore`, `workspace/workflows/{wid}/workflow.json` | Lắp ghép chuỗi bước từ 5 mẫu dựng sẵn hoặc tự chọn trong 13 loại khối -> chạy tự động xuyên suốt từ ý tưởng tới xuất thành phẩm hoặc chạy lại từ một bước bất kỳ giữa chừng. | Hoàn thiện |
| **F17** | Thiết kế Thumbnail đa lớp, Tự tách nền & AI gợi ý chữ giật tít | [thumbnail.js](file:///C:/iContent/icontent/web/static/js/thumbnail.js) | [thumbs.py](file:///C:/iContent/icontent/thumbs.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `thumb_project.json`, `thumbnail.jpg` | Trích xuất khung hình đẹp từ video/truyện -> chọn 8 mẫu bố cục -> AI gợi ý 5 cặp chữ giật tít -> tách nền ảnh người/vật thể bằng Flood-Fill khoảng cách màu -> xem thử cỡ nhỏ 168px và lưu cạnh file video. | Hoàn thiện |
| **F18** | Phòng Chỉnh sửa ảnh nhiều lớp (miniPaint tiếng Việt) | [imagelab.js](file:///C:/iContent/icontent/web/static/js/imagelab.js), [icontent-vi.js](file:///C:/iContent/icontent/web/static/vendor/minipaint/icontent-vi.js) | [server.py](file:///C:/iContent/icontent/web/server.py) | `%LOCALAPPDATA%\iContent\assets\image\` | Nhúng miniPaint với lớp dịch thuật DOM thời gian thực `MutationObserver` + cầu nối `IContentPaintBridge` hỗ trợ lưu/mở dự án nhiều lớp `.json`, cân bằng sáng tự động và làm nét 1 chạm. | Hoàn thiện |
| **F19** | Đọc văn bản dài thành MP3 kèm phụ đề SRT | [voiceover.js](file:///C:/iContent/icontent/web/static/js/voiceover.js) | [speech.py](file:///C:/iContent/icontent/speech.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `localStorage['ic.voice.*']`, `output/giong_doc/` | Nhập văn bản tối đa 30.000 ký tự -> chia đoạn thông minh tối đa 260 ký tự -> tổng hợp giọng đọc (VieNeu / Qwen3-TTS / Edge / Giọng của tôi) -> xuất file `.mp3` kèm `.srt` và `.txt` cùng tên. | Hoàn thiện |
| **F20** | Ghép nhiều video & ảnh kèm hiệu ứng chuyển cảnh | [merge.js](file:///C:/iContent/icontent/web/static/js/merge.js) | [montage.py](file:///C:/iContent/icontent/montage.py), [server.py](file:///C:/iContent/icontent/web/server.py) | `MergeStore`, `workspace/merges/index.json` | Chọn video từ thư viện hoặc tải file lẻ -> kéo thả sắp thứ tự, cắt đầu cuối từng đoạn -> chuẩn hóa về cùng khung hình (`blur`/`black`/`crop`), tần số 25fps và nối bằng 13 hiệu ứng `xfade`/`acrossfade`. | Hoàn thiện |
| **F21** | Trình dựng đa làn tự do (FreeCut Multi-track Editor) | [editor.js](file:///C:/iContent/icontent/web/static/js/editor.js), [editor/index.html](file:///C:/iContent/icontent/web/editor/index.html) | [editor.py](file:///C:/iContent/icontent/editor.py), [server.py](file:///C:/iContent/icontent/web/server.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `workspace/{jid}/editor_clean.mp4`, `edited/*.mp4` | Kiểm tra WebGPU/WebCodecs -> mở miền phụ cô lập `http://editor.localhost:{port}` với header `COOP/COEP` -> nạp bản video không phụ đề + rãnh chữ tiếng Việt rời -> xuất MP4 gửi ngược về iContent để chạy QC. | Hoàn thiện |
| **F22** | Thư viện Tổng hợp, Thống kê Dung lượng & Dọn file tạm an toàn | [library.js](file:///C:/iContent/icontent/web/static/js/library.js) | [library.py](file:///C:/iContent/icontent/library.py), [content_api.py](file:///C:/iContent/icontent/web/content_api.py) | `sessionStorage['ic.lib.*']`, `workspace/`, `output/` | Gom toàn bộ 5 loại sản phẩm về một lưới duy nhất, vẽ biểu đồ phân bổ dung lượng ổ đĩa, xóa nhiều mục một lúc và dọn sạch 5 nhóm file trung gian mà không làm mất bất kỳ thành phẩm nào. | Hoàn thiện |
| **F23** | Quản lý Mô-đun AI Miễn phí Offline & Tự chẩn đoán sửa lỗi | [localai.js](file:///C:/iContent/icontent/web/static/js/localai.js), [fixes.js](file:///C:/iContent/icontent/web/static/js/fixes.js), [settings.js](file:///C:/iContent/icontent/web/static/js/settings.js) | [localai.py](file:///C:/iContent/icontent/localai.py), [fixes.py](file:///C:/iContent/icontent/fixes.py), [localai_api.py](file:///C:/iContent/icontent/web/localai_api.py), [fixes_api.py](file:///C:/iContent/icontent/web/fixes_api.py) | `localai.TASKS`, `%LOCALAPPDATA%\iContent\ai\`, `cookies/*.txt` | Tải về có hỗ trợ nối tiếp (`HTTP Range`) và chạy thử 3 gói AI chạy trên máy (Dịch Qwen2.5-3B, Vẽ ảnh SD-Turbo, Đọc 10 thứ tiếng Qwen3-TTS); tự bắt 15 mã lỗi phổ biến và cung cấp nút bấm tự sửa 1 chạm. | Hoàn thiện |
