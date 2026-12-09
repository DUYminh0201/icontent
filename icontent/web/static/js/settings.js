/* Trang Cài đặt: kết nối AI dịch, tình trạng hệ thống, tùy chọn mặc định. */
import {
  S, api, busy, clearPreviewCache, clone, confirmDialog, countLeaves, diff, el, enc, errorState, icon, loadConfig, loadStatus, setPath, toast,
} from './core.js';
import { cookiePanel, toolsPanel } from './fixes.js';
import { aiPacks } from './localai.js';
import { licensePanel } from './license.js';
import { OptionsForm } from './options.js';

const PROVIDERS = [
  { id: 'claude', name: 'Claude', sub: 'Dịch tự nhiên nhất, hiểu ngữ cảnh', key: 'ANTHROPIC_API_KEY', get: 'console.anthropic.com', cfg: { provider: 'claude', model: 'claude-opus-5-5', base_url: '', api_key_env: '' } },
  { id: 'gemini', name: 'Gemini', sub: 'Google, có gói miễn phí', key: 'GEMINI_API_KEY', get: 'aistudio.google.com', cfg: { provider: 'openai', model: 'gemini-auto', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai/', api_key_env: 'GEMINI_API_KEY' } },
  { id: 'deepseek', name: 'DeepSeek', sub: 'Rẻ, giỏi tiếng Trung', key: 'DEEPSEEK_API_KEY', get: 'platform.deepseek.com', cfg: { provider: 'openai', model: 'deepseek-chat', base_url: 'https://api.deepseek.com', api_key_env: 'DEEPSEEK_API_KEY' } },
  { id: 'offline', name: 'Dịch offline', sub: 'Ngay trên máy, không cần key', key: '', get: '', cfg: { provider: 'offline', model: '', base_url: '', api_key_env: '' } },
  { id: 'ollama', name: 'Ollama', sub: 'Tự chọn model AI chạy trên máy', key: '', get: 'ollama.com', cfg: { provider: 'openai', model: 'qwen2.5:3b', base_url: 'http://127.0.0.1:11434/v1', api_key_env: '' } },
  { id: 'google', name: 'Google dịch', sub: 'Miễn phí, kém tự nhiên, dễ bị chặn', key: '', get: '', cfg: { provider: 'google', model: '', base_url: '', api_key_env: '' } },
];

function providerOf(t) {
  if (!t) return 'claude';
  if (t.provider === 'claude') return 'claude';
  if (t.provider === 'google') return 'google';
  if (t.provider === 'offline') return 'offline';
  const u = t.base_url || '';
  if (u.includes('generativelanguage')) return 'gemini';
  if (u.includes('deepseek')) return 'deepseek';
  if (u.includes('localhost') || u.includes('127.0.0.1')) return 'ollama';
  return 'custom';
}

const HEALTH = [
  ['FFmpeg', (s) => s.ffmpeg, 'Bắt buộc. Cài bằng: winget install Gyan.FFmpeg', true],
  ['Dựng video bằng GPU (NVENC)', (s) => s.nvenc, 'Không bắt buộc. Có card NVIDIA sẽ dựng nhanh hơn nhiều'],
  ['Nhận dạng bằng GPU (CUDA)', (s) => s.cuda, 'Không bắt buộc. Không có thì chạy bằng CPU, chậm hơn'],
  ['Đọc và xóa sub gốc (OCR)', (s) => s.ocr, 'Cần để tự dò và xóa sub Trung. Cài: pip install rapidocr'],
  ['Nhận diện người nói', (s) => s.speakers, 'Để mỗi người một giọng. Cài: pip install sherpa-onnx'],
  ['Dịch offline', (s) => s.offline, 'Không bắt buộc. Tải ở mục Mô-đun AI miễn phí phía trên'],
  ['Vẽ ảnh offline', (s) => s.ai && s.ai.image, 'Không bắt buộc. Tải ở mục Mô-đun AI miễn phí phía trên'],
  ['Tách nhạc nền', (s) => s.separator, 'Không bắt buộc. Cài: pip install "audio-separator[gpu]"'],
];

export async function viewSettings(main, alive) {
  const [cfg, status, keys, licState] = await Promise.all([loadConfig(), api('GET', '/api/status').catch(() => null), api('GET', '/api/keys').catch(() => null),
    api('GET', '/api/license').catch(() => null)]);
  if (!alive()) return null;
  const lic = licensePanel(licState);
  S.status = status || S.status;
  const vals = clone(cfg.config) || {};
  const base = cfg.defaults || {};
  let savedSig = JSON.stringify(diff(vals, base) || {});
  let ready = false;

  // ------------------------------------------------ kết nối AI
  let selected = providerOf(vals.translate);
  let keyState = (keys && keys.keys) || {};
  let ollamaSt = null;
  async function refreshOllama(notify = false) {
    try {
      ollamaSt = await api('GET', '/api/ollama/status');
      if (provRow.isConnected) paintProviders();
      if (notify) {
        if (!ollamaSt.running) toast('Ollama chưa bật (127.0.0.1:11434)', 'warn');
        else if (ollamaSt.active_in_config && ollamaSt.model_installed) toast(`Ollama đang dùng: ${ollamaSt.configured_model}`, 'success');
        else if (!ollamaSt.model_installed) toast(`Chưa tải model ${ollamaSt.configured_model || ''}`, 'warn');
        else toast('Ollama đang chạy, bấm "Lưu & dùng model này" để kích hoạt', 'info');
      }
    } catch (e) {
      if (notify) toast('Chưa gọi được API trạng thái Ollama (hãy tắt và mở lại ứng dụng): ' + e.message, 'error');
    }
  }
  refreshOllama();
  const provRow = el('div', { class: 'prov-row', role: 'radiogroup', 'aria-label': 'Nhà cung cấp dịch' });
  const provDetail = el('div', { class: 'prov-detail' });
  function ollamaBadge() {
    if (!ollamaSt) return null;
    if (!ollamaSt.running) return el('span', { class: 'prov-warn' }, icon('alert'), 'Ollama chưa bật');
    if (ollamaSt.active_in_config) {
      if (!ollamaSt.model_installed) return el('span', { class: 'prov-warn' }, icon('alert'), `Chưa tải ${ollamaSt.configured_model || 'model'}`);
      return el('span', { class: 'prov-ok' }, icon('check'),
        `Đang dùng: ${ollamaSt.configured_model}` + (ollamaSt.model_loaded ? ' (đang nạp GPU)' : ''));
    }
    const n = (ollamaSt.installed_models || []).length;
    return el('span', { class: 'dim small' }, n ? `Sẵn sàng (${n} model) · Chưa chọn dùng` : 'Ollama đang chạy · Chưa tải model');
  }
  function paintProviders() {
    provRow.replaceChildren(...PROVIDERS.map((p) => {
      const ks = p.key && keyState[p.key];
      const cnt = (ks && ks.count) || (ks && ks.set ? 1 : 0);
      const badge = p.id === 'ollama'
        ? ollamaBadge()
        : (cnt > 0 ? el('span', { class: 'prov-ok' }, icon('check'), cnt > 1 ? `Đã nạp ${cnt} key (Xoay vòng)` : 'Đã có key') : null);
      return el('button', {
        type: 'button', class: 'prov' + (selected === p.id ? ' active' : ''), role: 'radio', 'aria-checked': selected === p.id ? 'true' : 'false',
        onclick: () => {
          selected = p.id;
          const keepModel = p.id === 'ollama' && vals.translate && vals.translate.model && providerOf(vals.translate) === 'ollama'
            ? vals.translate.model : null;
          for (const [k, v] of Object.entries(p.cfg)) setPath(vals, 'translate.' + k, k === 'model' && keepModel ? keepModel : v);
          form.syncAll();
          paintProviders();
          updDirty();
        },
      }, el('b', { text: p.name }), el('span', { class: 'dim small', text: p.sub }), badge);
    }));
    const p = PROVIDERS.find((x) => x.id === selected);
    if (!p) { provDetail.replaceChildren(el('p', { class: 'muted small', text: 'Đang dùng cấu hình API tùy chỉnh trong config.yaml.' })); return; }
    const out = el('span', { class: 'test-out small' });
    const testBtn = el('button', {
      class: 'btn btn-sm', onclick: () => busy(testBtn, async () => {
        out.className = 'test-out small muted';
        out.textContent = 'Đang dịch thử “你好，朋友们”…';
        try {
          const r = await api('POST', '/api/keys/test', Object.assign({}, p.cfg, { model: (vals.translate && vals.translate.model) || p.cfg.model }));
          const rKeys = await api('GET', '/api/keys').catch(() => null);
          if (rKeys && rKeys.keys) { keyState = rKeys.keys; paintProviders(); }
          out.className = 'test-out small ok';
          out.textContent = `Kết nối tốt. Bản dịch thử: “${r.sample}”`;
        } catch (e) {
          out.className = 'test-out small err';
          out.textContent = e.message;
        }
      }),
    }, icon('send'), 'Dịch thử');
    const kids = [];
    if (p.key) {
      const st = keyState[p.key] || {};
      const items = st.items || [];
      const inp = el('textarea', {
        class: 'input key-multi-input',
        rows: 3,
        autocomplete: 'off',
        spellcheck: 'false',
        placeholder: items.length
          ? `Dán thêm 1 hoặc nhiều API key ${p.name} (mỗi dòng 1 key) để xoay vòng tự động khi hết quota...`
          : `Dán 1 hoặc nhiều API key ${p.name} vào đây (mỗi dòng 1 key)...`,
        'aria-label': `Danh sách API key của ${p.name}`,
      });
      const addKeyBtn = el('button', {
        class: 'btn btn-sm btn-primary', onclick: () => busy(addKeyBtn, async () => {
          const raw = inp.value.trim();
          if (!raw) { toast('Hãy dán ít nhất 1 API key vào ô nhập', 'error'); return; }
          const r = await api('PUT', '/api/keys', { name: p.key, value: raw, mode: 'append' });
          keyState = r.keys;
          inp.value = '';
          const newCount = (keyState[p.key] && keyState[p.key].count) || 0;
          toast(`Đã nạp vào danh sách xoay vòng (tổng ${newCount} key)`, 'success');
          paintProviders();
          loadStatus();
        }),
      }, icon('plus'), items.length ? 'Thêm vào danh sách xoay key' : 'Lưu danh sách Key');

      const checkBtn = items.length > 0 ? el('button', {
        class: 'btn btn-sm', onclick: () => busy(checkBtn, async () => {
          out.className = 'test-out small muted';
          out.textContent = `Đang kiểm tra trạng thái ${items.length} key...`;
          try {
            const r = await api('POST', `/api/keys/${enc(p.key)}/check`, {
              model: (vals.translate && vals.translate.model) || p.cfg.model || '',
              base_url: p.cfg.base_url || '',
            });
            if (r && r.keys) keyState = r.keys;
            const sm = (r && r.summary) || {};
            paintProviders();
            loadStatus();
            const errPart = sm.error ? ` • Lỗi kết nối/HTTP: ${sm.error}` : '';
            toast(`Hoạt động: ${sm.ok || 0} • Đợi hồi: ${sm.cooldown || 0} • Hết hạn mức/Không hợp lệ: ${sm.invalid || 0}${errPart}`, sm.error && !sm.ok ? 'err' : 'info');
          } catch (e) {
            out.className = 'test-out small err';
            out.textContent = e.message;
          }
        }),
      }, icon('refresh'), 'Cập nhật') : null;

      const clearAllBtn = items.length > 0 ? el('button', {
        class: 'btn btn-sm btn-ghost', onclick: async () => {
          const ok = await confirmDialog('Xóa toàn bộ key?', `Xóa tất cả ${items.length} key của ${p.name} đang lưu trên máy?`, { okText: 'Xóa hết' });
          if (!ok) return;
          const r = await api('PUT', '/api/keys', { name: p.key, value: '', mode: 'replace' });
          keyState = r.keys;
          toast('Đã xóa toàn bộ key', 'info');
          paintProviders();
          loadStatus();
        },
      }, icon('trash'), 'Xóa tất cả') : null;

      kids.push(
        el('div', { class: 'key-pool-box' },
          inp,
          el('div', { class: 'key-pool-actions' }, addKeyBtn, checkBtn, clearAllBtn),
        ),
      );

      if (items.length > 0) {
        const poolHeader = el('div', { class: 'key-pool-header' },
          el('span', { class: 'key-pool-title' },
            icon('key'),
            `Danh sách Key xoay vòng (${items.length} key) — Tự động chạy từ Key #1 → #${items.length} rồi quay lại #1. Khi tất cả hết quota sẽ tự đợi hồi lại rồi chạy tiếp.`,
          ),
        );
        const poolList = el('div', { class: 'key-pool-list' }, ...items.map((item) => {
          let badgeText = 'Hoạt động';
          let badgeCls = 'ready';
          if (item.status === 'invalid' || item.status === 'exhausted') {
            badgeText = 'Hết hạn mức';
            badgeCls = 'invalid';
          } else if (item.status === 'cooldown') {
            badgeText = `Hết request đợi hồi (${item.cooldown_left || 0}s)`;
            badgeCls = 'cooldown';
          } else if (item.active) {
            badgeText = 'Hoạt động (Đang dùng)';
            badgeCls = 'active';
          }
          return el('div', { class: 'key-pool-item' + (item.active ? ' is-active' : '') },
            el('span', { class: 'key-pool-idx', text: `#${item.index}` }),
            el('code', { class: 'key-pool-mask', text: item.hint }),
            el('span', { class: `key-pool-badge ${badgeCls}`, text: badgeText }),
            !item.active ? el('button', {
              type: 'button',
              class: 'btn btn-xs btn-ghost key-pool-use',
              title: `Chuyển sang bắt đầu từ Key #${item.index}`,
              onclick: async () => {
                const r = await api('POST', `/api/keys/${p.key}/select`, { index: item.index });
                keyState = r.keys;
                toast(`Đã chọn Key #${item.index} làm key hiện hành`, 'info');
                paintProviders();
              },
            }, 'Dùng ngay') : null,
            el('button', {
              type: 'button',
              class: 'btn btn-xs btn-ghost key-pool-del',
              title: `Xóa Key #${item.index}`,
              onclick: async () => {
                const r = await api('DELETE', `/api/keys/${p.key}/${item.index}`);
                keyState = r.keys;
                toast(`Đã xóa Key #${item.index}`, 'info');
                paintProviders();
                loadStatus();
              },
            }, icon('x')),
          );
        }));
        kids.push(el('div', { class: 'key-pool-panel' }, poolHeader, poolList));
      }

      kids.push(
        el('p', { class: 'dim small' }, 'Lấy key tại ', el('a', { href: 'https://' + p.get, target: '_blank', rel: 'noreferrer', text: p.get }),
          '. Có thể dán nhiều key (mỗi dòng 1 key). Key chỉ lưu cục bộ trong keys.json trên máy bạn.',
          st.source === 'env' ? ' Hiện đang đọc từ biến môi trường.' : ''),
      );
    } else if (p.id === 'offline') {
      kids.push(aiPacks({ only: 'translate', onReady: () => loadStatus() }),
        el('p', { class: 'dim small', text: 'Khi chưa có key, hoặc AI đã chọn lỗi giữa chừng (quá tải, hết hạn mức), iContent tự dịch tiếp bằng cách này thay vì Google.' }));
    } else if (p.id === 'ollama') {
      const mInp = el('input', {
        class: 'input', value: (vals.translate && vals.translate.model) || (cfg.config && cfg.config.translate && cfg.config.translate.model) || 'qwen2.5:3b',
        placeholder: 'Tên model (vd: qwen2.5:3b)', spellcheck: 'false', 'aria-label': 'Model Ollama',
      });
      const saveM = el('button', {
        class: 'btn btn-primary', onclick: () => busy(saveM, async () => {
          const m = mInp.value.trim();
          if (!m) { toast('Hãy nhập tên model Ollama', 'warn'); return; }
          await api('PUT', '/api/config', { values: { translate: { provider: 'openai', model: m, base_url: 'http://127.0.0.1:11434/v1', api_key_env: '' } } });
          await loadConfig();
          cfg = { config: S.config, defaults: S.defaults, user: S.user, path: S.cfgPath };
          setPath(vals, 'translate.provider', 'openai');
          setPath(vals, 'translate.model', m);
          setPath(vals, 'translate.base_url', 'http://127.0.0.1:11434/v1');
          setPath(vals, 'translate.api_key_env', '');
          form.syncAll();
          await refreshOllama();
          toast(`Đã kích hoạt Ollama với model: ${m}`, 'success');
        }),
      }, icon('save'), 'Lưu & dùng model này');
      const refBtn = el('button', {
        class: 'btn btn-sm btn-ghost', title: 'Kiểm tra lại trạng thái Ollama',
        onclick: () => busy(refBtn, () => refreshOllama(true)),
      }, icon('refresh'), 'Kiểm tra trạng thái');
      let stLine = null;
      if (ollamaSt) {
        if (!ollamaSt.running) {
          stLine = el('p', { class: 'small err', text: '✕ Ollama chưa chạy (không kết nối được 127.0.0.1:11434). Hãy mở ứng dụng Ollama trước.' });
        } else if (ollamaSt.active_in_config && ollamaSt.model_installed) {
          stLine = el('p', { class: 'small ok', text: `✓ Đang sử dụng model "${ollamaSt.configured_model}" làm bộ dịch chính` + (ollamaSt.model_loaded ? ' (đang nạp sẵn trên GPU/RAM).' : ' (sẵn sàng, sẽ tự nạp khi dịch).') });
        } else if (ollamaSt.active_in_config && !ollamaSt.model_installed) {
          stLine = el('p', { class: 'small err', text: `⚠ Đã chọn "${ollamaSt.configured_model}" nhưng máy chưa tải model này. Hãy chạy: ollama pull ${ollamaSt.configured_model}` });
        } else {
          stLine = el('p', { class: 'small muted', text: 'Ollama đang chạy nhưng chưa lưu làm bộ dịch chính. Bấm "Lưu & dùng model này" để kích hoạt.' });
        }
      }
      const installed = (ollamaSt && ollamaSt.installed_models) || [];
      const chips = installed.length
        ? el('div', { class: 'btn-row', style: { marginTop: '6px' } },
          el('span', { class: 'dim small', text: 'Model đã tải:' }),
          ...installed.map((m) => el('button', {
            type: 'button', class: 'chip' + (m === mInp.value.trim() ? ' active' : ''),
            onclick: () => { mInp.value = m; },
          }, m)))
        : null;
      kids.push(
        stLine,
        el('div', { class: 'key-row' }, mInp, saveM, testBtn, refBtn),
        chips,
        el('p', { class: 'dim small' }, 'Cài từ ', el('a', { href: 'https://ollama.com', target: '_blank', rel: 'noreferrer', text: 'ollama.com' }), ', chạy: ollama pull qwen2.5:3b (hoặc model bạn muốn). Câu thoại không rời khỏi máy của bạn.'),
      );
    } else {
      kids.push(el('p', { class: 'dim small', text: 'Không cần key. Bản dịch sát chữ hơn, không có xưng hô theo ngữ cảnh và không có gợi ý tiêu đề, hashtag. Google có thể tạm chặn nếu dịch nhiều.' }));
    }
    kids.push(out);
    provDetail.replaceChildren(...kids.filter(Boolean));
  }

  // ------------------------------------------------ tình trạng
  const healthList = el('div', { class: 'health' }, HEALTH.map(([name, test, hint, required]) => {
    const ok = status ? !!test(status) : false;
    return el('div', { class: 'health-item' },
      el('span', { class: 'hi-ico ' + (ok ? 'ok' : required ? 'bad' : 'no') }, icon(ok ? 'check' : required ? 'alert' : 'minus')),
      el('div', {}, el('div', { class: 'hi-name', text: name }), ok ? null : el('div', { class: 'dim small', text: hint })));
  }));

  const ckBox = el('div', { class: 'ck-list' });
  cookiePanel().then((n) => ckBox.replaceWith(n)).catch(() => ckBox.replaceChildren(errorState('Không đọc được cookie đã nạp')));

  // ------------------------------------------------ form
  const msg = el('span', { class: 'msg' });
  const form = OptionsForm({ vals, base, groups: ['translate', 'voice', 'subs', 'picture', 'sound', 'system'], storeKey: 'settings', onChange: () => { if (ready) { updDirty(); selected = providerOf(vals.translate); paintProviders(); } } });
  const saveBtn = el('button', {
    class: 'btn btn-primary', onclick: () => busy(saveBtn, async () => {
      const user = diff(vals, base) || {};
      await api('PUT', '/api/config', { user });
      savedSig = JSON.stringify(user);
      await loadConfig();
      clearPreviewCache();
      loadStatus();
      updDirty();
      toast('Đã lưu cài đặt chung', 'success');
    }),
  }, icon('save'), 'Lưu cài đặt');
  const resetBtn = el('button', {
    class: 'btn btn-ghost', onclick: async () => {
      const ok = await confirmDialog('Khôi phục mặc định?', 'Mọi cài đặt trên form sẽ về giá trị mặc định của iContent (chưa lưu cho tới khi bấm Lưu cài đặt).', { okText: 'Khôi phục' });
      if (ok) { form.reset(); updDirty(); paintProviders(); }
    },
  }, icon('undo'), 'Về mặc định');
  function updDirty() {
    const sig = JSON.stringify(diff(vals, base) || {});
    const dirty = sig !== savedSig;
    msg.className = 'msg' + (dirty ? ' unsaved' : '');
    const n = countLeaves(diff(vals, base) || {});
    msg.textContent = dirty ? 'Có thay đổi chưa lưu' : n ? `${n} mục khác mặc định` : 'Đang dùng giá trị mặc định';
    saveBtn.disabled = !dirty;
  }
  const chime = el('input', { type: 'checkbox', checked: localStorage.getItem('ic.chime') !== '0', onchange: () => localStorage.setItem('ic.chime', chime.checked ? '1' : '0') });

  // ------------------------------------------------ tạo ảnh AI (Kể chuyện): mỗi nguồn một key, chỉ gửi tới đúng nguồn đó
  const KEY_LABEL = { CLOUDFLARE_API_TOKEN: 'API token (quyền Workers AI)', CLOUDFLARE_ACCOUNT_ID: 'Account ID' };
  const imgBox = el('div', { class: 'img-provs' });
  async function paintImageProviders() {
    let provs = [];
    try { provs = (await api('GET', '/api/story/options')).image_providers || []; } catch (_) { /* máy chủ cũ */ }
    imgBox.replaceChildren(...provs.map((p) => {
      if (p.local) {
        return el('div', { class: 'img-prov' + (p.ready ? ' ready' : '') },
          el('div', { class: 'img-prov-head' }, el('b', { text: p.name }), p.ready ? el('span', { class: 'prov-ok' }, icon('check'), 'Đã tải') : null),
          el('p', { class: 'dim small', text: `${p.price}. Giữ nhân vật bằng tối đa ${p.refs} ảnh mẫu. Không cần key.` }),
          p.ready ? null : el('button', { class: 'btn btn-sm', onclick: () => document.getElementById('mo-dun-ai')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }, icon('download'), 'Tải ở mục Mô-đun AI miễn phí'));
      }
      const rows = p.keys.map((k) => {
        const st = keyState[k] || {};
        const inp = el('input', { class: 'input', type: k === 'CLOUDFLARE_ACCOUNT_ID' ? 'text' : 'password', autocomplete: 'off', spellcheck: 'false',
          placeholder: st.set ? `Đang dùng ${st.hint || ''}` : (KEY_LABEL[k] || 'Dán API key vào đây'), 'aria-label': `${KEY_LABEL[k] || 'API key'} của ${p.name}` });
        const save = el('button', {
          class: 'btn btn-sm', onclick: () => busy(save, async () => {
            const removing = !inp.value.trim();
            const r = await api('PUT', '/api/keys', { name: k, value: inp.value });
            keyState = r.keys;
            inp.value = '';
            toast(removing ? 'Đã xóa key này khỏi máy' : 'Đã lưu trên máy này', 'success');
            paintImageProviders();
            paintProviders();
          }),
        }, icon('key'), 'Lưu');
        return el('div', { class: 'key-row' }, inp, save);
      });
      // trạng thái thật của lần vẽ gần nhất: key gói miễn phí của Gemini có key nhưng không vẽ được ảnh nào
      const billing = p.ready && p.status === 'billing';
      const badge = !p.ready ? null : billing ? el('span', { class: 'prov-warn', title: p.status_msg }, icon('alert'), 'Chưa vẽ được')
        : el('span', { class: 'prov-ok' }, icon('check'), p.status === 'ok' ? 'Đã vẽ được' : 'Có key');
      return el('div', { class: 'img-prov' + (p.ready && !billing ? ' ready' : '') + (billing ? ' billing' : '') },
        el('div', { class: 'img-prov-head' }, el('b', { text: p.name }), badge),
        billing ? el('p', { class: 'small prov-warn-msg' }, p.status_msg || 'Lần vẽ gần nhất bị từ chối vì key chưa bật thanh toán.',
          p.id === 'gemini' ? el('a', { href: 'https://aistudio.google.com/usage?tab=billing', target: '_blank', rel: 'noreferrer', text: ' Mở trang Billing' }) : '') : '',
        el('p', { class: 'dim small' }, `${p.price}. ${p.refs ? `Giữ nhân vật bằng tối đa ${p.refs} ảnh mẫu.` : 'Không nhận ảnh mẫu, chỉ giữ nhân vật bằng mô tả.'} Lấy key tại `,
          el('a', { href: 'https://' + p.get, target: '_blank', rel: 'noreferrer', text: p.get }), '.'),
        ...rows);
    }), el('p', { class: 'dim small img-prov-note', text: 'ChatGPT và Copilot bản miễn phí trên web không có API. Ở từng cảnh trong Kể chuyện, bấm Chép lời nhắn, dán sang đó để vẽ, chép ảnh rồi bấm Dán ảnh. Key chỉ lưu trên máy này (keys.json).' }));
  }
  paintImageProviders();

  main.append(
    el('div', { class: 'page-head' }, el('div', { class: 'page-head-text' }, el('div', { class: 'eyebrow', text: 'Cài đặt' }), el('h1', { text: 'Thiết lập iContent' }),
      el('p', { text: 'Áp dụng cho mọi video mới. Từng video vẫn có thể chỉnh riêng trong Studio.' }))),
    el('section', { class: 'panel ai-panel' },
      el('div', { class: 'panel-head' }, icon('key'), el('h3', { text: 'Kết nối AI dịch' }), status && status.translator && status.translator.chosen_ready ? el('span', { class: 'pill ok', text: 'Đã kết nối' }) : status && status.translator && status.translator.ready ? el('span', { class: 'pill ok', text: 'Đang dùng dịch offline' }) : el('span', { class: 'pill warn', text: 'Chưa kết nối' })),
      provRow, provDetail),
    el('section', { class: 'panel ai-panel', id: 'mo-dun-ai' },
      el('div', { class: 'panel-head' }, icon('cpu'), el('h3', { text: 'Mô-đun AI miễn phí (chạy trên máy)' })),
      el('p', { class: 'dim small aip-intro', text: 'Tải một lần, sau đó dịch và vẽ ảnh ngay trên máy: không cần key, không cần mạng, không giới hạn, không tốn tiền. Chạy được cả khi Gemini quá tải hay Google chặn.' }),
      aiPacks({ onReady: () => { loadStatus(); paintImageProviders(); } })),
    el('section', { class: 'panel ai-panel' },
      el('div', { class: 'panel-head' }, icon('image'), el('h3', { text: 'Tạo ảnh AI (Kể chuyện)' })), imgBox),
    el('div', { class: 'set-grid' },
      el('div', { class: 'panel set-form' }, form.root, el('div', { class: 'save-bar' }, msg, resetBtn, saveBtn)),
      el('aside', { class: 'set-side' },
        lic ? el('div', { class: 'panel', id: 'ban-quyen' }, el('div', { class: 'panel-head' }, icon('shield'), el('h3', { text: 'Bản quyền' })), lic) : '',
        el('div', { class: 'panel' }, el('div', { class: 'panel-head' }, icon('cpu'), el('h3', { text: 'Máy của bạn' })), status ? healthList : errorState('Không đọc được tình trạng hệ thống')),
        el('div', { class: 'panel', id: 'cookie' }, el('div', { class: 'panel-head' }, icon('key'), el('h3', { text: 'Cookie tải video' })), ckBox),
        el('div', { class: 'panel', id: 'sua-loi' }, el('div', { class: 'panel-head' }, icon('wand'), el('h3', { text: 'Sửa lỗi nhanh' })), toolsPanel()),
        el('div', { class: 'panel' }, el('div', { class: 'panel-head' }, icon('sliders'), el('h3', { text: 'Khác' })),
          el('div', { class: 'opt-inline' }, el('div', { class: 'opt-label', text: 'Chuông báo khi video xong' }), el('label', { class: 'switch' }, chime, el('span', { class: 'switch-track' }, el('span', { class: 'switch-thumb' })))),
          el('p', { class: 'dim small', style: { marginTop: '12px' } }, 'File cấu hình: ', el('span', { class: 'mono', text: cfg.path || S.cfgPath || 'config.yaml' })),
          el('a', { class: 'btn btn-sm', href: '#/about' }, icon('info'), 'Giới thiệu')))));
  paintProviders();
  ready = true;
  updDirty();
  let focus = '';
  try { focus = sessionStorage.getItem('ic.settings.focus') || ''; sessionStorage.removeItem('ic.settings.focus'); } catch (_) { focus = ''; }
  if (focus) setTimeout(() => document.getElementById(focus)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
  return null;
}
