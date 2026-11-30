/* Cách khắc phục: khung chỉ dẫn trên thẻ lỗi, nút sửa ngay, trình hướng dẫn nạp cookie, chép thông tin lỗi gửi tác giả.
   Máy chủ nhận ra lỗi (icontent/fixes.py) và gửi kèm {code, title, why, steps, actions}; file này chỉ vẽ và chạy các nút. */
import {
  S, STAGE_LABEL, api, busy, confirmDialog, el, enc, errorHooks, fmtAgo, icon, modalHead, openModal, pollSoon, toast,
} from './core.js';
import { openAiPack } from './localai.js';

const SITE_NAMES = { douyin: 'Douyin', bilibili: 'Bilibili', kuaishou: 'Kuaishou', xiaohongshu: 'Xiaohongshu' };
const SITE_HOME = { douyin: 'https://www.douyin.com/', bilibili: 'https://www.bilibili.com/', kuaishou: 'https://www.kuaishou.com/', xiaohongshu: 'https://www.xiaohongshu.com/explore' };
const SITE_FILE = { douyin: 'www.douyin.com_cookies.txt', bilibili: 'www.bilibili.com_cookies.txt', kuaishou: 'www.kuaishou.com_cookies.txt', xiaohongshu: 'www.xiaohongshu.com_cookies.txt' };
const EXT = {
  chrome: 'https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc',
  firefox: 'https://addons.mozilla.org/firefox/addon/get-cookies-txt-locally/',
};
// nút cần một mục trong hàng đợi (thử lại đúng video đó); lỗi hiện bằng thông báo nổi thì bỏ
const NEED_ITEM = new Set(['retry', 'pick_file']);

/** Bỏ tên người dùng Windows và mã bí mật trước khi khách gửi thông tin lỗi cho người khác (giống fixes.anonymize). */
export function anonymize(t) {
  return String(t || '')
    .replace(/([a-z]:[\\/]+users[\\/]+)[^\\/\s"']+/gi, '$1…')
    .replace(/(api[_-]?key|token|sessdata|s_v_web_id|authorization)(["'=: ]+)[^\s"'&]+/gi, '$1$2…');
}

/** Mở trang trên trình duyệt mặc định của khách (có tiện ích và cookie của họ), không phải cửa sổ iContent. */
export async function openExternal(url) {
  try { await api('POST', '/api/fixes/open', { url }); } catch (e) { toast(e.message, 'error'); }
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (_) {
    const ta = el('textarea', { style: { position: 'fixed', opacity: '0' } }, text);
    document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
    ta.remove();
    return ok;
  }
}

export async function copyReport(ctx = {}) {
  const it = ctx.item || {};
  const h = ctx.help || it.help;
  const lines = [
    `iContent ${(S.status && S.status.version) || ''} · ${new Date().toLocaleString('vi-VN')}`,
    h ? `Lỗi: ${h.title}` : '',
    it.src || ctx.src ? `Link: ${it.src || ctx.src}` : '',
    it.stage ? `Bước: ${STAGE_LABEL[it.stage] || it.stage}` : '',
    '', 'Chi tiết:', String(ctx.error || it.error || '').trim(),
  ];
  const logs = Array.isArray(it.logs) ? it.logs.slice(-40) : [];
  if (logs.length) lines.push('', 'Nhật ký (40 dòng cuối):', ...logs);
  const ok = await copyText(anonymize(lines.filter((x, i) => x !== '' || i > 3).join('\n')));
  toast(ok ? 'Đã chép thông tin lỗi (đã bỏ tên máy). Dán vào Zalo/Telegram gửi cho tác giả.' : 'Không chép được, hãy mở Chi tiết lỗi rồi bôi đen để chép', ok ? 'success' : 'warn', { timeout: 6000 });
}

async function retryItem(it) {
  if (!it || !it.qid) return;
  await api('POST', `/api/queue/${enc(it.qid)}/retry`);
  toast('Đang tiếp tục tác vụ từ bước lỗi', 'success');
  pollSoon();
}

/** Chạy một nút trong lời chỉ dẫn. ctx: {item, error, help, close} */
export async function runAction(a, ctx = {}) {
  const it = ctx.item;
  switch (a.id) {
    case 'retry': return ctx.retry ? ctx.retry() : retryItem(it);
    case 'pick_file':
      if (location.hash.startsWith('#/new')) {
        document.querySelector('.drop')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        window.dispatchEvent(new CustomEvent('ic:pick-file'));
      } else {
        location.hash = '#/new';
        toast('Bấm Chọn file (hoặc kéo video vào ô Dán link) để dùng video đã tải sẵn trên máy', 'info', { timeout: 7000 });
      }
      return undefined;
    case 'cookies':
      return cookieWizard(a.site || 'douyin', { url: it && it.src, onDone: it ? () => (ctx.retry ? ctx.retry() : retryItem(it)) : null });
    case 'repair_models': {
      const r = await api('POST', '/api/fixes/repair-models');
      toast(r.message + (it ? '. Bấm Thử lại.' : '. Làm lại thao tác vừa lỗi.'), 'success', { timeout: 7000 });
      return undefined;
    }
    case 'redownload': {
      const name = { tts: 'bộ giọng đọc VieNeu (khoảng 1 GB)', asr: 'mô hình nhận dạng giọng nói', speakers: 'mô hình nhận diện người nói' }[a.model] || 'mô hình';
      const ok = await confirmDialog('Tải lại mô hình?', `iContent xóa bản ${name} đang hỏng trên máy rồi tải lại trong hàng đợi. Cần mạng ổn định. Tải xong bấm Thử lại.`, { okText: 'Tải lại' });
      if (!ok) return undefined;
      await api('POST', '/api/fixes/redownload', { model: a.model || 'tts' });
      toast('Đã thêm việc tải lại vào hàng đợi (xem ở trang Tạo video)', 'success', { timeout: 7000 });
      pollSoon();
      return undefined;
    }
    case 'update_ytdlp': {
      toast('Đang cập nhật bộ tải video, khoảng 10–30 giây…', 'info', { timeout: 30000 });
      const r = await api('POST', '/api/fixes/update-ytdlp');
      toast(r.changed ? `Đã cập nhật bộ tải video ${r.old} → ${r.new}. Bấm Thử lại.` : `Bộ tải video đã là bản mới nhất (${r.new}).`, 'success', { timeout: 8000 });
      return undefined;
    }
    case 'ai_pack':
      if (ctx.close) ctx.close();
      openAiPack(a.pack || 'translate', { onReady: () => toast(it ? 'Đã sẵn sàng. Bấm Thử lại để làm tiếp video.' : 'Đã sẵn sàng. Làm lại thao tác vừa lỗi.', 'success', { timeout: 9000 }) });
      return undefined;
    case 'open':
      if (ctx.close) ctx.close();
      if (a.focus && location.hash === a.href) { document.getElementById(a.focus)?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return undefined; }
      if (a.focus) { try { sessionStorage.setItem('ic.settings.focus', a.focus); } catch (_) { /* vẫn mở trang */ } }
      if (a.href) location.hash = a.href;
      return undefined;
    case 'copy_report': return copyReport(ctx);
    default: return undefined;
  }
}

function actionButtons(h, ctx) {
  const it = ctx.item;
  // câu chuyện, bản ghép: dựng lại ở trang của chúng (máy chủ cũng từ chối thử lại thẳng từ hàng đợi)
  const queueRetry = it && (!it.kind || it.kind === 'video' || it.kind === 'prefetch' || it.job);
  return (h.actions || []).filter((a) => queueRetry || !NEED_ITEM.has(a.id)).map((a) => {
    const b = el('button', {
      class: 'btn btn-sm ' + (a.primary ? 'btn-primary' : a.id === 'copy_report' ? 'btn-ghost' : ''),
      onclick: () => busy(b, () => runAction(a, ctx)),
    }, icon({ retry: 'refresh', cookies: 'key', repair_models: 'wand', redownload: 'download', update_ytdlp: 'refresh', pick_file: 'upload', copy_report: 'copy', open: 'folder', ai_pack: 'download' }[a.id] || 'next'), a.label);
    return b;
  });
}

/** Khung chỉ dẫn gắn trong thẻ lỗi. */
export function HelpPanel(h, ctx = {}) {
  if (!h) return null;
  return el('div', { class: 'fix-box' },
    el('div', { class: 'fix-why', text: h.why }),
    h.steps && h.steps.length ? el('ol', { class: 'fix-steps' }, h.steps.map((s) => el('li', { text: s }))) : null,
    el('div', { class: 'fix-actions' }, actionButtons(h, ctx)));
}

/** Lời chỉ dẫn dạng hộp thoại (cho lỗi hiện bằng thông báo nổi). */
export function openHelp(h, ctx = {}) {
  let m;
  const c = { ...ctx, help: h, close: () => m.close() };
  m = openModal([
    modalHead('alert', h.title, () => m),
    el('div', { class: 'modal-body' }, HelpPanel(h, c),
      ctx.error ? el('details', { class: 'q-err fix-raw' }, el('summary', {}, 'Chi tiết lỗi'), el('pre', { class: 'logbox err', text: ctx.error })) : null),
  ], { cls: 'fix-modal' });
  return m;
}

/** Thông báo lỗi của một mục hàng đợi (Studio, Kể chuyện): có lời chỉ dẫn thì kèm nút Cách khắc phục. */
export function itemErrorToast(prefix, it) {
  if (!it.help) { toast(prefix + String(it.error || it.message || '').split('\n')[0], 'error', { timeout: 9000 }); return; }
  toast(prefix + it.help.title, 'error', { timeout: 16000, actions: [{ label: 'Cách khắc phục', primary: true, onClick: () => openHelp(it.help, { item: it, error: it.error }) }] });
}

// lỗi hiện bằng thông báo nổi (busy(), chờ tác vụ nền...): hỏi máy chủ có nhận ra không, có thì thêm nút Cách khắc phục
errorHooks.push(async (msg, opts) => {
  let h = null;
  try { h = (await api('POST', '/api/fixes/diagnose', { text: msg })).help; } catch (_) { h = null; }
  if (!h) { toast(msg, 'error', opts); return; }
  toast(h.title, 'error', { ...opts, timeout: 16000, actions: [{ label: 'Cách khắc phục', primary: true, onClick: () => openHelp(h, { error: msg }) }] });
});

// ------------------------------------------------------------------ nạp cookie
/** Hướng dẫn từng bước xuất cookie từ trình duyệt rồi kéo thả vào. opts: {url: link vừa lỗi để thử ngay, onDone} */
export function cookieWizard(site = 'douyin', opts = {}) {
  const name = SITE_NAMES[site] || site;
  let m;
  let saved = false;
  const status = el('div', { class: 'cw-status', role: 'status', hidden: true });
  const setStatus = (kind, ...kids) => { status.hidden = false; status.className = 'cw-status ' + kind; status.replaceChildren(icon(kind === 'ok' ? 'check' : kind === 'bad' ? 'alert' : 'clock'), el('div', {}, kids)); };

  const pick = el('input', { type: 'file', accept: '.txt,.json,text/plain,application/json', hidden: true, onchange: () => { if (pick.files[0]) useFile(pick.files[0]); pick.value = ''; } });
  const paste = el('textarea', { class: 'input cw-paste', rows: 3, spellcheck: 'false', placeholder: 'Hoặc dán nội dung cookie vào đây (bấm Copy trong tiện ích rồi Ctrl+V)' });
  const saveBtn = el('button', { class: 'btn btn-primary', onclick: () => busy(saveBtn, () => save(paste.value)) }, icon('save'), 'Lưu cookie');
  const zone = el('div', { class: 'cw-zone', tabindex: '0', role: 'button', 'aria-label': 'Chọn file cookie', onclick: () => pick.click(), onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick.click(); } } },
    icon('upload'), el('div', {}, el('b', { text: 'Thả file cookie vào đây' }), el('div', { class: 'dim small', text: `hoặc bấm để chọn file ${SITE_FILE[site] || 'cookies.txt'} trong thư mục Tải về` })), pick);
  for (const ev of ['dragenter', 'dragover']) zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('over'));
  zone.addEventListener('drop', (e) => { e.preventDefault(); zone.classList.remove('over'); const f = e.dataTransfer.files[0]; if (f) useFile(f); });

  async function useFile(f) {
    if (f.size > 2 * 1024 * 1024) { setStatus('bad', 'File quá lớn, không phải file cookie'); return; }
    await busy(null, async () => save(await f.text()));
  }
  async function save(text) {
    if (!String(text || '').trim()) { setStatus('bad', 'Chưa có nội dung cookie'); return; }
    let r;
    try {
      const res = await fetch(`/api/fixes/cookies/${enc(site)}`, { method: 'PUT', headers: { 'Content-Type': 'text/plain; charset=utf-8' }, body: text });
      const j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof j.detail === 'string' ? j.detail : `Lỗi ${res.status}`);
      r = j;
    } catch (e) { setStatus('bad', e.message); return; }
    saved = true;
    paste.value = '';
    const warn = r.key_ok ? '' : ` Thiếu cookie ${r.key}: có thể trang chưa tải xong lúc xuất. Nếu lát nữa vẫn lỗi, mở lại ${name}, lướt 1–2 video rồi xuất lại.`;
    if (!opts.url) { setStatus(r.key_ok ? 'ok' : 'warn', `Đã lưu ${r.count} cookie ${name}.` + warn); paintFoot(); return; }
    setStatus('wait', `Đã lưu ${r.count} cookie. Đang thử đọc video…`);
    const t = await api('POST', '/api/fixes/test-link', { url: opts.url }).catch((e) => ({ ok: false, error: e.message }));
    if (t.ok) {
      setStatus('ok', el('b', { text: 'Cookie dùng được. ' }), `Đọc được video “${t.title || 'không tên'}”. Đang thử tải lại…`);
      if (opts.onDone) await opts.onDone();
      setTimeout(() => m.close(), 1400);
    } else {
      setStatus('bad', el('b', { text: (t.help && t.help.title) || 'Chưa đọc được video.' }), ' ', (t.help && t.help.why) || String(t.error || '').split('\n')[0], warn);
    }
    paintFoot();
  }

  const step = (n, title, ...body) => el('li', { class: 'cw-step' }, el('span', { class: 'cw-n num', text: String(n) }), el('div', { class: 'cw-body' }, el('div', { class: 'cw-t', text: title }), body));
  const linkBtn = (label, url, ic = 'external') => el('button', { class: 'btn btn-sm', onclick: () => openExternal(url) }, icon(ic), label);
  const foot = el('div', { class: 'modal-foot' });
  async function paintFoot() {
    let st = null;
    try { st = (await api('GET', '/api/fixes/cookies')).sites[site]; } catch (_) { st = null; }
    const del = st && st.has ? el('button', {
      class: 'btn btn-ghost', onclick: async () => {
        if (!await confirmDialog(`Xóa cookie ${name}?`, `Video ${name} sẽ không tải được cho tới khi nạp cookie mới.`, { okText: 'Xóa', danger: true })) return;
        await busy(null, () => api('DELETE', `/api/fixes/cookies/${enc(site)}`));
        status.hidden = true; paintFoot();
      },
    }, icon('trash'), 'Xóa cookie đã lưu') : null;
    const info = st && st.has ? el('span', { class: 'dim small cw-have', text: `Đang có ${st.count} cookie, nạp ${fmtAgo(st.saved * 1000)}` }) : null;
    foot.replaceChildren(del || '', info || '', el('span', { class: 'grow' }), el('button', { class: 'btn btn-ghost', onclick: () => m.close() }, saved ? 'Xong' : 'Đóng'), saveBtn);
  }

  m = openModal([
    modalHead('key', `Thêm cookie ${name}`, () => m),
    el('div', { class: 'modal-body cw' },
      el('p', { class: 'cw-lead' }, `${name} chỉ cho tải video khi có cookie, là mẩu dữ liệu trình duyệt tự lưu khi bạn mở trang. `,
        el('b', { text: 'Không cần đăng nhập, không lộ mật khẩu.' }), ' Làm một lần, dùng được nhiều ngày.'),
      el('ol', { class: 'cw-steps' },
        step(1, 'Cài tiện ích miễn phí “Get cookies.txt LOCALLY” cho trình duyệt bạn hay dùng',
          el('div', { class: 'cw-btns' }, linkBtn('Chrome, Cốc Cốc, Edge', EXT.chrome), linkBtn('Firefox', EXT.firefox)),
          el('div', { class: 'dim small', text: 'Bấm “Thêm vào Chrome” (Edge: “Nhận”, nếu được hỏi thì chọn Cho phép tiện ích từ cửa hàng khác).' })),
        step(2, `Mở ${name} trên chính trình duyệt đó, chờ trang hiện video rồi lướt qua 1–2 video`,
          el('div', { class: 'cw-btns' }, linkBtn(`Mở ${(SITE_HOME[site] || '').replace(/^https:\/\/(www\.)?|\/.*$/g, '')}`, SITE_HOME[site], 'globe')),
          el('div', { class: 'dim small', text: 'Không cần đăng nhập. Có hiện ô xác minh thì làm cho xong.' })),
        step(3, 'Bấm biểu tượng tiện ích trên thanh công cụ, chọn Get cookies.txt LOCALLY, rồi bấm Export',
          el('div', { class: 'dim small', text: `Biểu tượng hình mảnh ghép cạnh thanh địa chỉ. Trình duyệt lưu file ${SITE_FILE[site] || 'cookies.txt'} vào thư mục Tải về (Downloads).` })),
        step(4, 'Kéo file đó thả vào ô bên dưới', zone, paste)),
      status,
      el('p', { class: 'dim small cw-privacy' }, icon('shield'), `Cookie chỉ lưu trên máy này (thư mục cookies của iContent), chỉ giữ cookie của ${name}, không gửi đi đâu.`)),
    foot,
  ], { cls: 'cw-modal' });
  paintFoot();
  return m;
}

/** Ô "Cookie tải video" trong Cài đặt. */
export async function cookiePanel() {
  const list = el('div', { class: 'ck-list' });
  async function paint() {
    let sites = {};
    try { sites = (await api('GET', '/api/fixes/cookies')).sites || {}; } catch (_) { sites = {}; }
    list.replaceChildren(...['douyin', 'bilibili'].map((k) => {
      const s = sites[k] || {};
      return el('div', { class: 'ck-row' },
        el('div', { class: 'ck-name' }, el('b', { text: SITE_NAMES[k] }),
          el('div', { class: 'dim small', text: k === 'douyin' ? 'Bắt buộc để tải video Douyin' : 'Không bắt buộc. Thử khi Bilibili hay chặn (lỗi 403, 503)' })),
        s.has ? el('span', { class: 'pill ok', text: `Đã nạp ${fmtAgo(s.saved * 1000)}` }) : el('span', { class: 'pill', text: 'Chưa có' }),
        el('button', { class: 'btn btn-sm', onclick: () => { const w = cookieWizard(k); const close = w.close; w.close = (r) => { close(r); paint(); }; } }, icon('key'), s.has ? 'Nạp lại' : 'Nạp cookie'));
    }));
  }
  await paint();
  return list;
}

/** Ô "Sửa lỗi nhanh" trong Cài đặt: cùng các nút với thẻ lỗi, để tác giả hướng dẫn khách qua điện thoại. */
export function toolsPanel() {
  const row = (label, desc, a) => {
    const b = el('button', { class: 'btn btn-sm', onclick: () => busy(b, () => runAction(a, {})) }, icon(a.icon), label);
    return el('div', { class: 'ck-row' }, el('div', { class: 'ck-name' }, el('b', { text: label }), el('div', { class: 'dim small', text: desc })), b);
  };
  return el('div', { class: 'ck-list' },
    row('Cập nhật bộ tải video', 'Khi Douyin, Bilibili... đổi trang và link đúng mà vẫn không tải được', { id: 'update_ytdlp', icon: 'refresh' }),
    row('Sửa file mô hình', 'Khi giọng đọc báo lỗi ONNXRuntime, External data path', { id: 'repair_models', icon: 'wand' }),
    row('Tải lại bộ giọng đọc', 'Khi file giọng VieNeu bị hỏng do tải dở (khoảng 1 GB)', { id: 'redownload', model: 'tts', icon: 'download' }));
}
