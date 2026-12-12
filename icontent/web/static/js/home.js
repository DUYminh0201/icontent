/* Trang Tạo video: dán link / kéo thả file, chọn công thức, theo dõi hàng đợi. */
import {
  S, STAGE_LABEL, STATE_LABEL, Tape, api, busy, clone, confirmDialog, countLeaves, deepMerge, detectPlatform, diff, effEngine, el, elapsed,
  enc, ensureConfig, fillVoiceSelect, fmtAgo, fmtDur, getPath, icon, langName, loadStatus, mineFits, modalHead, openModal, platformBadge, pollSoon, previewVoice, promptDialog, queueListeners, reveal,
  runJob, same, setPath, shortSrc, toast, uploadFile, videoModal, voiceHooks,
} from './core.js';
import { HelpPanel } from './fixes.js';
import { openAiPack } from './localai.js';
import { myVoiceButton } from './myvoices.js';
import { OptionsForm } from './options.js';

export const RECIPES = [
  {
    id: 'tiktok', name: 'TikTok dọc', desc: 'Khung 9:16 theo nhân vật, chữ nhấn từng âm tiết', icon: 'phone',
    options: { edit: { aspect: '9:16', fit: 'track', sub_style: 'tiktok' } },
  },
  {
    id: 'pop', name: 'Review sôi động', desc: 'Chữ hoa cỡ lớn, phóng to theo lời', icon: 'spark',
    options: { edit: { sub_style: 'pop' } },
  },
  {
    id: 'drama', name: 'Phim ngắn', desc: 'Mỗi nhân vật một giọng riêng, phụ đề kiểu phim', icon: 'film',
    options: { tts: { voice_mode: 'auto' }, edit: { sub_style: 'cinema' } },
  },
  {
    id: 'youtube', name: 'YouTube ngang', desc: 'Khung 16:9, phụ đề nền hộp', icon: 'monitor',
    options: { edit: { aspect: '16:9', fit: 'blur', sub_style: 'box' } },
  },
  {
    id: 'subs', name: 'Chỉ phụ đề', desc: 'Giữ tiếng gốc, không lồng tiếng', icon: 'sub',
    options: { tts: { enabled: false } },
  },
];

function summaryOf(v) {
  const style = { classic: 'Cổ điển', cinema: 'Phim', box: 'Nền hộp', tiktok: 'TikTok', karaoke: 'Karaoke', pop: 'Pop' }[getPath(v, 'edit.sub_style')] || 'Cổ điển';
  const mode = { inpaint: 'xóa sạch', propainter: 'xóa video AI (ProPainter)', lama: 'xóa video AI (ProPainter)', blur: 'làm mờ', band: 'dải tối' }[getPath(v, 'edit.hardsub_mode')] || 'xóa sạch';
  const hs = getPath(v, 'edit.blur_hardsub');
  const tts = getPath(v, 'tts.enabled') === false ? 'Không lồng tiếng'
    : { auto: 'Mỗi người một giọng', per_line: 'Giọng theo từng câu', fixed: 'Một giọng cố định', clone: 'Bắt chước giọng gốc' }[getPath(v, 'tts.voice_mode')] || 'Giọng tự chọn';
  const aspect = getPath(v, 'edit.aspect');
  const lang = getPath(v, 'translate.target_lang') || 'vi';
  const splitMode = String(getPath(v, 'split.mode') || 'NONE').toUpperCase();
  const splitTarget = getPath(v, 'split.target_minutes') || 10;
  const splitTol = getPath(v, 'split.tolerance_minutes') || 1.5;
  const splitLabel = splitMode === 'FIXED' ? `Cắt đều ${splitTarget}p`
    : splitMode === 'AI_SMART' ? `AI cắt ${splitTarget}p (±${splitTol}p)`
    : 'Không cắt';
  return [
    ...(lang !== 'vi' ? [['globe', langName(lang)]] : []),
    ['scissors', splitLabel],
    ['mic', tts], ['sub', 'Phụ đề ' + style],
    ['scan', hs === false || hs === 'false' ? 'Giữ sub gốc' : 'Sub gốc: ' + mode],
    ['crop', aspect && aspect !== 'keep' ? 'Khung ' + aspect : 'Giữ khung gốc'],
  ];
}

export function QueueCard(it0) {
  const img = el('img', { alt: '' });
  const thumb = el('div', { class: 'q-thumb' }, icon('film', 'q-thumb-ph'), img);
  img.addEventListener('load', () => thumb.classList.add('has-img'));
  img.addEventListener('error', () => thumb.classList.remove('has-img'));
  const orderBtn = el('button', {
    type: 'button',
    class: 'q-order-btn',
    title: 'Bấm để sửa số thứ tự',
    hidden: true,
    onclick: async () => {
      const cur = card.item && card.item.order_num ? String(card.item.order_num) : '';
      const val = await promptDialog('Sửa số thứ tự', 'Nhập số thứ tự cho video này (ví dụ: 1, 2, 3...)', {
        value: cur, placeholder: '1', okText: 'Lưu',
      });
      if (val === null) return;
      const trimmed = val.trim();
      const num = trimmed === '' ? null : parseInt(trimmed, 10);
      if (trimmed !== '' && (!Number.isFinite(num) || num < 1)) {
        toast('Số thứ tự phải là số nguyên >= 1', 'warn');
        return;
      }
      try {
        const r = await api('PATCH', `/api/queue/${enc(card.item.qid)}/order`, { order_num: num });
        card.item.order_num = r.order_num;
        update(card.item);
        pollSoon();
      } catch (e) { toast(e.message, 'error'); }
    },
  });
  const titleText = el('span', { class: 'q-title-text' });
  const title = el('div', { class: 'q-title' }, orderBtn, titleText);
  const sub = el('div', { class: 'q-sub' });
  const badge = el('span', { class: 'state' });
  const time = el('span', { class: 'q-time mono', title: 'Thời gian chạy' });
  const tape = Tape();
  const pct = el('span', { class: 'q-pct mono' });
  const msg = el('div', { class: 'q-msg' });
  const partsBox = el('div', { class: 'q-parts', hidden: true });
  const helpBox = el('div', { class: 'q-help', hidden: true });
  const errPre = el('pre', { class: 'logbox err' });
  const errBox = el('details', { class: 'q-err', hidden: true }, el('summary', {}, 'Chi tiết lỗi'), errPre);
  const logPre = el('pre', { class: 'logbox' });
  const logBox = el('details', { class: 'q-log' }, el('summary', {}, 'Xem nhật ký'), logPre);
  const actions = el('div', { class: 'q-actions' });
  const root = el('div', { class: 'q-card' }, thumb,
    el('div', { class: 'q-main' },
      el('div', { class: 'q-top' }, el('div', { class: 'q-titles' }, title, sub), el('div', { class: 'q-right' }, time, badge)),
      tape.root,
      el('div', { class: 'q-status' }, msg, pct),
      partsBox,
      helpBox,
      errBox,
      el('div', { class: 'q-foot' }, logBox, actions)));
  let lastKey = null, lastThumb = '', lastLog = null, lastHelp = '', lastPartsSig = '';
  const card = { root, item: it0, update };
  // nút trong khung Cách khắc phục luôn dùng bản mới nhất của mục (nhật ký để chép gửi tác giả)
  const helpCtx = { get item() { return card.item; }, retry: () => retryIt(card.item) };

  /** Chạy lại mục lỗi: giữ nguyên thẻ tác vụ và tiếp tục đúng từ bước bị lỗi */
  async function retryIt(it) {
    if (it && it.qid) {
      await api('POST', `/api/queue/${enc(it.qid)}/retry`);
      pollSoon();
    } else if (it && it.job) {
      // lượt xuất thêm phải thử lại đúng lượt đó: chạy lại bản chính sẽ không ra clip nào và làm mất danh sách đã xuất
      const isExport = [it.targets, it.clips, it.profiles].some((x) => x && x.length);
      if (it.editor_base && !isExport) {
        await api('POST', `/api/editor/jobs/${enc(it.job)}/prepare`);
      } else if (isExport) {
        await api('POST', `/api/jobs/${enc(it.job)}/export`, { targets: it.targets || [], clips: it.clips || [], profiles: it.profiles || [], clip_profile: it.clip_profile || '' });
      } else {
        await runJob(it.job, it.from_stage || null);
      }
      pollSoon();
    }
    toast('Đang tiếp tục tác vụ từ bước lỗi', 'success');
  }
  if (it0.kind === 'merge' || it0.kind === 'prefetch') tape.root.hidden = true;

  function renderParts(it) {
    const parts = Array.isArray(it.parts) ? it.parts : [];
    if (parts.length <= 1) {
      partsBox.hidden = true;
      partsBox.replaceChildren();
      return;
    }
    partsBox.hidden = false;
    const rows = parts.map((p) => {
      const pState = p.status === 'done' ? 'Hoàn tất' : p.status === 'running' ? 'Đang lồng tiếng' : 'Đang chờ';
      const acts = [];
      if (p.output_ready && it.project_id) {
        acts.push(el('a', {
          class: 'btn btn-sm btn-primary',
          href: `/api/projects/${enc(it.project_id)}/download/${p.index}`,
          download: '',
        }, icon('download'), 'Tải video về máy'));
      }
      if (p.status === 'done' && p.job_id) {
        acts.push(el('button', {
          class: 'btn btn-sm',
          onclick: () => videoModal(`/api/jobs/${enc(p.job_id)}/media/final.mp4?t=${Date.now()}`, `${it.title || 'Video'} - Phần ${p.index}`),
        }, icon('play'), 'Xem'));
        acts.push(el('a', {
          class: 'btn btn-sm btn-ghost',
          href: '#/studio/' + enc(p.job_id),
        }, icon('sliders'), 'Studio'));
      }
      return el('div', { class: 'q-part-row st-' + (p.status || 'queued') },
        el('div', { class: 'q-part-info' },
          el('span', { class: 'q-part-title', text: `Phần ${p.index}/${parts.length}` }),
          el('span', { class: 'mono small muted', text: `${fmtDur(p.start || 0)} – ${fmtDur(p.end || 0)} (${fmtDur(p.duration || 0)})` }),
          p.reason ? el('span', { class: 'small muted q-part-reason', text: p.reason }) : null),
        el('div', { class: 'q-part-right' },
          el('span', { class: 'state st-' + (p.status || 'queued'), text: pState }),
          ...acts));
    });
    partsBox.replaceChildren(...rows);
  }

  function buildActions(it) {
    const out = [];
    const active = it.state === 'queued' || it.state === 'running';
    if (active) {
      const pb = el('button', {
        class: 'btn btn-sm', onclick: () => busy(pb, async () => {
          await api('POST', `/api/queue/${enc(it.qid)}/pause`);
          toast('Đang tạm dừng và lưu tiến trình...', 'info');
          pollSoon();
        }),
      }, icon('pause'), 'Tạm dừng');
      const b = el('button', {
        class: 'btn btn-sm btn-danger', onclick: () => busy(b, async () => {
          await api('POST', `/api/queue/${enc(it.qid)}/cancel`);
          toast('Đã gửi lệnh hủy', 'info');
          pollSoon();
        }),
      }, icon('x'), 'Hủy');
      out.push(pb, b);
    }
    if (it.state === 'paused') {
      const rb = el('button', {
        class: 'btn btn-sm btn-primary', onclick: () => busy(rb, async () => {
          await api('POST', `/api/queue/${enc(it.qid)}/resume`);
          toast('Đã tiếp tục chạy từ bước dở', 'success');
          pollSoon();
        }),
      }, icon('play'), 'Tiếp tục');
      const cb = el('button', {
        class: 'btn btn-sm btn-danger', onclick: () => busy(cb, async () => {
          await api('POST', `/api/queue/${enc(it.qid)}/cancel`);
          toast('Đã hủy tác vụ', 'info');
          pollSoon();
        }),
      }, icon('x'), 'Hủy');
      out.push(rb, cb);
    }
    if (it.state === 'done' && it.kind === 'merge') out.push(el('a', { class: 'btn btn-sm btn-primary', href: '#/merge' }, icon('merge'), 'Xem bản ghép'));
    if (it.kind === 'story' && it.story) out.push(el('a', { class: 'btn btn-sm' + (it.state === 'done' ? ' btn-primary' : ''), href: '#/story/' + enc(it.story) }, icon('film'), 'Mở câu chuyện'));
    if (it.state === 'done' && it.project_id) {
      if (it.was_split && (it.total_parts || 0) > 1) {
        out.push(el('a', {
          class: 'btn btn-sm btn-primary',
          href: `/api/projects/${enc(it.project_id)}/download-all`,
          download: '',
        }, icon('package'), 'Tải tất cả (.zip)'));
      } else {
        out.push(el('a', {
          class: 'btn btn-sm btn-primary',
          href: `/api/projects/${enc(it.project_id)}/download/1`,
          download: '',
        }, icon('download'), 'Tải video về máy'));
        if (it.job) {
          out.push(el('a', { class: 'btn btn-sm', href: '#/studio/' + enc(it.job) }, icon('sliders'), 'Mở Studio'));
          out.push(el('button', { class: 'btn btn-sm', onclick: () => videoModal(`/api/jobs/${enc(it.job)}/media/final.mp4?t=${Date.now()}`, it.title) }, icon('play'), 'Xem'));
        }
      }
      out.push(el('button', {
        class: 'btn btn-sm btn-ghost',
        onclick: async () => {
          try { await api('POST', `/api/projects/${enc(it.project_id)}/reveal`); } catch (e) { toast(e.message, 'error'); }
        },
      }, icon('folder'), 'Mở thư mục chứa file'));
    } else if (it.state === 'done' && it.job) {
      out.push(el('a', {
        class: 'btn btn-sm btn-primary',
        href: `/api/jobs/${enc(it.job)}/download`,
        download: '',
      }, icon('download'), 'Tải video về máy'));
      out.push(el('a', { class: 'btn btn-sm', href: '#/studio/' + enc(it.job) }, icon('sliders'), 'Mở Studio'));
      out.push(el('button', { class: 'btn btn-sm', onclick: () => videoModal(`/api/jobs/${enc(it.job)}/media/final.mp4?t=${Date.now()}`, it.title) }, icon('play'), 'Xem'));
      out.push(el('button', { class: 'btn btn-sm btn-ghost', onclick: () => reveal(it.job) }, icon('folder'), 'Mở thư mục chứa file'));
    }
    const ended = it.state === 'error' || it.state === 'cancelled';
    // khung Cách khắc phục đã có nút Thử lại thì không lặp lại ở đây
    const helpRetry = it.state === 'error' && it.help && (it.help.actions || []).some((a) => a.id === 'retry');
    if (ended && (it.job || !it.kind || it.kind === 'video' || it.kind === 'project' || it.kind === 'prefetch') && !helpRetry) {
      const b = el('button', { class: 'btn btn-sm', onclick: () => busy(b, () => retryIt(it)) }, icon('refresh'), 'Thử lại');
      out.push(b);
    }
    if (ended && it.job) {
      out.push(el('a', { class: 'btn btn-sm btn-ghost', href: '#/studio/' + enc(it.job) }, icon('sliders'), 'Studio'));
      if (it.state === 'error' && String(it.error || '').includes('Cài đặt')) out.unshift(el('a', { class: 'btn btn-sm btn-primary', href: '#/settings' }, icon('key'), 'Kết nối AI'));
    }
    if (!active) {
      const b = el('button', {
        class: 'btn btn-sm btn-icon btn-ghost', title: 'Xóa khỏi hàng đợi', 'aria-label': 'Xóa khỏi hàng đợi',
        onclick: () => busy(b, async () => { await api('DELETE', `/api/queue/${enc(it.qid)}`); root.remove(); pollSoon(); }),
      }, icon('trash'));
      out.push(b);
    }
    return out;
  }

  function update(it) {
    card.item = it;
    const st = it.state;
    root.dataset.state = st;
    const rawTitle = it.title || shortSrc(it.src) || it.job || 'Video';
    if (it.order_num) {
      orderBtn.textContent = `(#${it.order_num})`;
      orderBtn.hidden = false;
    } else {
      orderBtn.hidden = true;
    }
    titleText.textContent = rawTitle;
    title.title = (it.order_num ? `(#${it.order_num}) ` : '') + (it.title || it.src || '');
    sub.textContent = it.title && it.title !== it.src ? shortSrc(it.src) : '';
    badge.textContent = STATE_LABEL[st] || st;
    badge.className = 'state st-' + st;
    time.textContent = elapsed(it);
    const p = typeof it.progress === 'number' ? it.progress : null;
    tape.set(it.stage, st, p);
    pct.textContent = st === 'running' && p != null ? Math.round(p * 100) + '%' : '';
    if (st === 'error') {
      msg.className = 'q-msg err wrap' + (it.help ? ' q-help-title' : '');
      // nhận ra lỗi thì hiện tên lỗi dễ hiểu, lỗi gốc nằm trong Chi tiết lỗi
      msg.textContent = it.help ? it.help.title : String(it.error || it.message || 'Lỗi không rõ').split('\n')[0];
    } else {
      msg.className = 'q-msg';
      msg.textContent = st === 'queued' ? 'Đang chờ tới lượt…' : st === 'done'
        ? (it.was_split ? `Hoàn tất lồng tiếng (${it.total_parts} phần)` : (it.output ? 'Đã xuất: ' + it.output : 'Hoàn tất'))
        : st === 'cancelled' ? 'Đã hủy' : (it.message || STAGE_LABEL[it.stage] || 'Đang xử lý…');
    }
    msg.title = msg.textContent;
    const psig = JSON.stringify(it.parts || []);
    if (psig !== lastPartsSig) { lastPartsSig = psig; renderParts(it); }
    errBox.hidden = !(st === 'error' && it.error);
    const hk = st === 'error' && it.help ? JSON.stringify(it.help) : '';
    if (hk !== lastHelp) { lastHelp = hk; helpBox.replaceChildren(hk ? HelpPanel(it.help, helpCtx) : ''); helpBox.hidden = !hk; }
    if (st === 'error' && it.error && errPre.textContent !== it.error) errPre.textContent = it.error;
    const ready = it.job && !(st === 'running' && (!it.stage || it.stage === 'download')) && st !== 'queued';
    if (ready) {
      const u = `/api/jobs/${enc(it.job)}/thumb.jpg?s=${st === 'done' ? 'd' : 'r'}`;
      if (u !== lastThumb) { lastThumb = u; img.src = u; }
    }
    const lg = (Array.isArray(it.logs) ? it.logs : []).slice(-200).join('\n');
    if (lg !== lastLog) {
      const atBottom = logPre.scrollTop + logPre.clientHeight >= logPre.scrollHeight - 24;
      logPre.textContent = lg || '(chưa có nhật ký)';
      if (atBottom) logPre.scrollTop = logPre.scrollHeight;
      lastLog = lg;
    }
    const key = [st, it.job || '', it.project_id || '', it.was_split ? '1' : '0', it.completed_parts || 0, it.total_parts || 0, it.help ? it.help.code : ''].join('|');
    if (key !== lastKey) { lastKey = key; actions.replaceChildren(...buildActions(it)); }
  }
  update(it0);
  return card;
}

export async function viewNew(main, alive) {
  await ensureConfig();
  if (!alive()) return null;
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem('ic.newOptions') || '{}') || {}; } catch (_) { saved = {}; }
  let userRecipes = [];
  let userProjects = [];
  try {
    const [pr, pj] = await Promise.all([
      api('GET', '/api/presets').catch(() => ({})),
      api('GET', '/api/user-projects').catch(() => ({})),
    ]);
    userRecipes = pr.presets || [];
    userProjects = pj.items || [];
  } catch (_) { /* không có cũng được */ }
  if (!alive()) return null;
  const vals = deepMerge(clone(S.config), saved);
  const overrides = () => diff(vals, S.config) || {};
  let syncVoiceBar = () => {};
  let syncHsPick = () => {};
  const persist = () => {
    localStorage.setItem('ic.newOptions', JSON.stringify(overrides()));
    syncVoiceBar(true);
    syncHsPick();
    paintSummary();
    paintRecipes();
  };

  // ------------------------------------------------ ô nhập
  const ta = el('textarea', {
    class: 'drop-input', rows: 4, spellcheck: 'false', 'aria-label': 'Link video',
    placeholder: 'Dán link YouTube (Video & Shorts) hoặc các nền tảng khác, mỗi dòng một video\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ\nhttps://www.youtube.com/shorts/...\nhttps://www.bilibili.com/video/BV1xx411c7XX',
    oninput: () => updSources(),
    onkeydown: (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); start(); } },
  });
  const detected = el('div', { class: 'detected' });
  const startBtn = el('button', { class: 'btn btn-primary btn-lg', onclick: () => start() }, icon('play'), 'Bắt đầu');
  const pasteBtn = el('button', {
    class: 'btn btn-ghost', title: 'Dán từ clipboard', onclick: async () => {
      try {
        const t = await navigator.clipboard.readText();
        if (t) { ta.value = (ta.value.trim() ? ta.value.trimEnd() + '\n' : '') + t.trim(); updSources(); ta.focus(); }
      } catch (_) { toast('Trình duyệt không cho đọc clipboard, hãy nhấn Ctrl+V vào ô nhập', 'warn'); }
    },
  }, icon('paste'), 'Dán');
  const filePick = el('input', { type: 'file', accept: 'video/*,.mkv,.flv', multiple: true, hidden: true, onchange: () => { addFiles([...filePick.files]); filePick.value = ''; } });
  const fileBtn = el('button', { class: 'btn btn-ghost', title: 'Chọn video trên máy', onclick: () => filePick.click() }, icon('upload'), 'Chọn file');
  // nút "Dùng file video có sẵn" trên thẻ lỗi (fixes.js) mở hộp chọn file của trang này
  const onPick = () => { if (!alive()) { window.removeEventListener('ic:pick-file', onPick); return; } filePick.click(); };
  window.addEventListener('ic:pick-file', onPick);
  const uploads = el('div', { class: 'uploads' });

  // ---- Phần chọn giọng đọc trực tiếp (Cách chọn giọng + Giọng + Nghe thử + Giọng tự thu)
  const curLangOf = () => getPath(vals, 'translate.target_lang') || 'vi';
  const curEngOf = () => effEngine(getPath(vals, 'tts.engine') || 'vieneu', curLangOf());
  const voicePathOf = () => {
    const e = curEngOf();
    return e === 'vieneu' ? 'tts.vieneu_voice' : e === 'gemini' ? 'tts.gemini_voice' : e === 'vox' ? 'tts.vox_voice' : 'tts.voice';
  };
  const VOICE_MODES = [
    ['auto', 'Tự động: mỗi người nói một giọng'],
    ['per_line', 'Đoán nam/nữ theo từng câu'],
    ['fixed', 'Một giọng cố định'],
    ['clone', 'Bắt chước giọng gốc (theo từng nhân vật)'],
    ['off', 'Không lồng tiếng (chỉ xóa sub)'],
  ];
  const modeSel = el('select', {
    class: 'input input-sm voice-mode-pick',
    title: 'Cách chọn giọng',
    'aria-label': 'Cách chọn giọng',
    onchange: () => {
      if (modeSel.value === 'off') {
        setPath(vals, 'tts.enabled', false);
        setPath(vals, 'tts.voice_mode', 'off');
      } else {
        setPath(vals, 'tts.enabled', true);
        setPath(vals, 'tts.voice_mode', modeSel.value);
      }
      persist();
    },
  }, VOICE_MODES.map(([v, l]) => el('option', { value: v }, l)));

  const voiceSel = el('select', {
    class: 'input input-sm voice-fixed-pick',
    title: 'Giọng đọc',
    'aria-label': 'Giọng đọc',
    onchange: () => {
      setPath(vals, voicePathOf(), voiceSel.value);
      persist();
    },
  });
  const playVoiceBtn = el('button', {
    type: 'button',
    class: 'btn btn-sm btn-icon',
    title: 'Nghe thử giọng này',
    'aria-label': 'Nghe thử giọng này',
    onclick: () => previewVoice(curEngOf(), voiceSel.value, playVoiceBtn, curLangOf()),
  }, icon('play'));
  const mineVoiceBtn = myVoiceButton(curEngOf, (id) => {
    setPath(vals, voicePathOf(), id);
    persist();
  });
  mineVoiceBtn.classList.add('btn-sm');

  const fixedVoiceGroup = el('div', { class: 'voice-fixed-inline', hidden: true },
    el('span', { class: 'small muted', text: 'Giọng' }),
    voiceSel,
    playVoiceBtn,
    mineVoiceBtn);

  const voiceInlineBar = el('div', { class: 'voice-inline-bar' },
    el('label', { class: 'lang-wrap' },
      icon('mic'),
      el('span', { class: 'small muted', text: 'Cách chọn giọng' }),
      modeSel),
    fixedVoiceGroup);

  let builtVoiceKey = '';
  syncVoiceBar = (force = false) => {
    const isOff = getPath(vals, 'tts.voice_mode') === 'off' || getPath(vals, 'tts.enabled') === false;
    const vm = isOff ? 'off' : (getPath(vals, 'tts.voice_mode') || 'auto');
    modeSel.value = vm;
    const isFixed = vm === 'fixed';
    fixedVoiceGroup.hidden = !isFixed;
    const e = curEngOf();
    const lg = curLangOf();
    mineVoiceBtn.hidden = !mineFits(e, lg);
    const vPath = voicePathOf();
    const curV = getPath(vals, vPath) || '';
    const k = `${e}|${lg}|${S.voicesVersion}|${curV}`;
    if (force || k !== builtVoiceKey) {
      builtVoiceKey = k;
      fillVoiceSelect(voiceSel, e, { current: curV, defaultLabel: 'Mặc định', lang: lg });
    }
    if (langSel) langSel.value = isOff ? 'none' : lg;
  };
  voiceHooks.add(() => {
    if (!voiceInlineBar.isConnected) return voiceInlineBar.dataset.mounted !== '1' ? true : false;
    voiceInlineBar.dataset.mounted = '1';
    syncVoiceBar(true);
    return true;
  });

  // xóa sub gốc: chọn nhanh ngay tại ô dán link (đồng bộ với edit.blur_hardsub & edit.hardsub_mode)
  const HS_OPTS = [
    ['propainter', 'Xóa video AI (ProPainter)'],
    ['inpaint', 'Xóa sạch'],
    ['blur', 'Làm mờ'],
    ['band', 'Dải tối'],
    ['off', 'Không xóa'],
  ];
  const hsSel = el('select', {
    class: 'input input-sm hs-pick', title: 'Cách xử lý phụ đề gốc có sẵn trong video', 'aria-label': 'Xóa sub gốc',
    onchange: () => {
      if (hsSel.value === 'off') {
        setPath(vals, 'edit.blur_hardsub', false);
      } else {
        const curBlur = getPath(vals, 'edit.blur_hardsub');
        if (curBlur === false || curBlur === 'false') setPath(vals, 'edit.blur_hardsub', 'auto');
        setPath(vals, 'edit.hardsub_mode', hsSel.value);
      }
      persist();
    },
  }, HS_OPTS.map(([v, l]) => el('option', { value: v }, l)));
  syncHsPick = () => {
    const b = getPath(vals, 'edit.blur_hardsub');
    if (b === false || b === 'false') hsSel.value = 'off';
    else {
      const m = getPath(vals, 'edit.hardsub_mode') || 'inpaint';
      hsSel.value = m === 'lama' ? 'propainter' : m;
    }
  };
  syncHsPick();
  const hsPick = el('label', { class: 'lang-wrap' }, icon('scan'), el('span', { class: 'small muted', text: 'Xóa sub' }), hsSel);

  // thị trường: dịch và lồng tiếng sang ngôn ngữ nào (lưu cho các lượt sau như mọi tùy chọn của trang này)
  const langList = [...(S.langs.length ? S.langs : [{ code: 'vi', name: 'Tiếng Việt' }]), { code: 'none', name: 'Không lồng tiếng (chỉ xóa sub)' }];
  const langSel = el('select', {
    class: 'input input-sm lang-pick', title: 'Dịch và lồng tiếng sang', 'aria-label': 'Dịch và lồng tiếng sang',
    onchange: () => {
      if (langSel.value === 'none') {
        setPath(vals, 'tts.enabled', false);
        setPath(vals, 'tts.voice_mode', 'off');
      } else {
        setPath(vals, 'translate.target_lang', langSel.value);
        if (getPath(vals, 'tts.voice_mode') === 'off' || getPath(vals, 'tts.enabled') === false) {
          setPath(vals, 'tts.enabled', true);
          setPath(vals, 'tts.voice_mode', 'auto');
        }
      }
      persist();
    },
  }, langList.map((l) => el('option', { value: l.code }, l.name)));
  langSel.value = (getPath(vals, 'tts.voice_mode') === 'off' || getPath(vals, 'tts.enabled') === false) ? 'none' : (getPath(vals, 'translate.target_lang') || 'vi');
  const langPick = el('label', { class: 'lang-wrap' }, icon('globe'), el('span', { class: 'small muted', text: 'Lồng tiếng sang' }), langSel);

  // project: chọn thư mục dự án để gom video và file xuất ra
  const orderInp = el('input', {
    type: 'number', min: '1', step: '1',
    class: 'input input-sm proj-order-inp',
    title: 'Số thứ tự video tiếp theo (tự nhảy theo Project, có thể sửa)',
    'aria-label': 'Số thứ tự',
  });
  let orderManual = false;
  orderInp.addEventListener('input', () => { orderManual = true; });
  function syncNextOrder(force = false) {
    if (orderManual && !force) return;
    orderManual = false;
    const pid = projSel.value;
    if (pid) {
      const p = userProjects.find((x) => x.id === pid);
      orderInp.value = String((p && p.next_order) ? p.next_order : 1);
      return;
    }
    const q = Array.isArray(S.queue) ? S.queue.filter((i) => i.state !== 'cancelled' && (!i.kind || i.kind === 'video' || i.kind === 'project' || i.kind === 'prefetch')) : [];
    const maxOrd = q.reduce((m, i) => Math.max(m, Number(i.order_num || 0)), 0);
    orderInp.value = String(Math.max(maxOrd, q.length) + 1);
  }
  const projSel = el('select', {
    class: 'input input-sm proj-pick', title: 'Chọn Project lưu video và file xuất ra', 'aria-label': 'Project',
    onchange: () => {
      localStorage.setItem('ic.lastProjectId', projSel.value);
      syncNextOrder(true);
    },
  });
  function fillProjects(selectedId) {
    const want = selectedId !== undefined ? selectedId : (projSel.value || localStorage.getItem('ic.lastProjectId') || '');
    projSel.replaceChildren(
      el('option', { value: '', text: 'Không chọn Project' }),
      ...userProjects.map((p) => el('option', { value: p.id, text: p.video_count ? `${p.name} (${p.video_count})` : p.name })),
    );
    projSel.value = userProjects.some((p) => p.id === want) ? want : '';
    syncNextOrder(true);
  }
  fillProjects(localStorage.getItem('ic.lastProjectId') || '');
  const newProjBtn = el('button', {
    type: 'button', class: 'btn btn-sm btn-ghost', title: 'Tạo Project mới',
    onclick: async () => {
      const name = await promptDialog('Tạo Project mới', 'Tên Project (dùng làm tên thư mục xuất ra)', { placeholder: 'Ví dụ: Cities Skylines', okText: 'Tạo Project' });
      if (!name || !name.trim()) return;
      try {
        const r = await api('POST', '/api/user-projects', { name: name.trim() });
        if (r && r.project) {
          r.project.next_order = 1;
          r.project.video_count = 0;
          userProjects.unshift(r.project);
          localStorage.setItem('ic.lastProjectId', r.project.id);
          fillProjects(r.project.id);
          toast(`Đã tạo Project "${r.project.name}"`, 'success');
        }
      } catch (e) { toast(e.message, 'error'); }
    },
  }, icon('plus'), 'Tạo Project');
  const orderWrap = el('label', { class: 'lang-wrap', title: 'Số thứ tự đánh vào tiêu đề video' },
    el('span', { class: 'small muted', text: '#' }), orderInp);
  const projPick = el('div', { class: 'proj-inline' },
    el('label', { class: 'lang-wrap' }, icon('folder'), el('span', { class: 'small muted', text: 'Project' }), projSel),
    orderWrap,
    newProjBtn);

  const drop = el('div', { class: 'drop' },
    ta, uploads,
    el('div', { class: 'drop-foot' },
      el('div', { class: 'drop-row drop-opts' }, voiceInlineBar, hsPick, langPick),
      el('div', { class: 'drop-row drop-acts' }, projPick, detected, el('span', { class: 'grow' }), filePick, fileBtn, pasteBtn, startBtn)),
    el('div', { class: 'drop-veil' }, icon('upload'), el('span', { text: 'Thả video vào đây' })));
  drop.addEventListener('dragover', (e) => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); drop.classList.add('over'); } });
  drop.addEventListener('dragleave', (e) => { if (!drop.contains(e.relatedTarget)) drop.classList.remove('over'); });
  drop.addEventListener('drop', (e) => {
    drop.classList.remove('over');
    const files = [...e.dataTransfer.files].filter((f) => f.type.startsWith('video/') || /\.(mkv|flv|mov|avi|webm|mp4|m4v)$/i.test(f.name));
    if (e.dataTransfer.files.length) e.preventDefault();
    if (files.length) addFiles(files); else if (e.dataTransfer.files.length) toast('Chỉ nhận file video', 'warn');
  });
  async function addFiles(files) {
    for (const f of files) {
      const bar = el('span', { class: 'up-bar' });
      const row = el('div', { class: 'up-row' }, icon('file'), el('span', { class: 'up-name', text: f.name }), el('span', { class: 'up-track' }, bar));
      uploads.append(row);
      try {
        const r = await uploadFile('video', f, (x) => { bar.style.width = Math.round(x * 100) + '%'; });
        ta.value = (ta.value.trim() ? ta.value.trimEnd() + '\n' : '') + r.path;
        updSources();
      } catch (e) { toast(`${f.name}: ${e.message}`, 'error'); }
      row.remove();
    }
  }
  function sources() { return ta.value.split(/\r?\n/).map((x) => x.trim().replace(/^"(.*)"$/, '$1')).filter(Boolean); }
  function updSources() {
    const src = sources();
    const counts = {};
    for (const s of src) { const p = detectPlatform(s) || 'web'; counts[p] = (counts[p] || 0) + 1; }
    detected.replaceChildren(...Object.entries(counts).map(([p, n]) => el('span', { class: 'det' }, platformBadge(p), n > 1 ? el('span', { class: 'muted small', text: '×' + n }) : null)));
    detected.hidden = !src.length;
    startBtn.replaceChildren(icon('play'), src.length > 1 ? `Bắt đầu ${src.length} video` : 'Bắt đầu');
  }
  async function start() {
    const src = sources();
    if (!src.length) { toast('Hãy dán ít nhất một link hoặc chọn file', 'warn'); ta.focus(); return; }
    const splitCfg = {
      mode: String(getPath(vals, 'split.mode') || 'NONE').toUpperCase(),
      target_minutes: parseFloat(getPath(vals, 'split.target_minutes')) || 10,
      tolerance_minutes: parseFloat(getPath(vals, 'split.tolerance_minutes')) || 1.5,
    };
    await busy(startBtn, async () => {
      const startOrder = parseInt(orderInp.value, 10);
      const r = await api('POST', '/api/jobs/ingest', {
        sources: src,
        options: overrides(),
        split_config: splitCfg,
        project_id: projSel.value || '',
        start_order: Number.isFinite(startOrder) && startOrder >= 1 ? startOrder : undefined,
      });
      toast(`Đã thêm ${(r && r.qids && r.qids.length) || src.length} tác vụ vào hàng đợi`, 'success');
      ta.value = '';
      updSources();
      pollSoon();
      try {
        const pr = await api('GET', '/api/user-projects');
        if (pr && Array.isArray(pr.items)) {
          userProjects.splice(0, userProjects.length, ...pr.items);
          fillProjects(projSel.value);
        }
      } catch (_) {}
      orderManual = false;
      syncNextOrder(true);
    });
    updSources();
  }

  // ------------------------------------------------ công thức
  const recipeRow = el('div', { class: 'recipes' });
  const applied = (r) => {
    const flat = (o, pre = '') => Object.entries(o).flatMap(([k, v]) => (v && typeof v === 'object' && !Array.isArray(v) ? flat(v, pre + k + '.') : [[pre + k, v]]));
    return flat(r.options || {}).every(([k, v]) => same(getPath(vals, k), v));
  };
  function applyRecipe(r) {
    const on = applied(r);
    if (on) {
      const flat = (o, pre = '') => Object.entries(o).flatMap(([k, v]) => (v && typeof v === 'object' && !Array.isArray(v) ? flat(v, pre + k + '.') : [[pre + k, v]]));
      for (const [k] of flat(r.options)) setPath(vals, k, clone(getPath(S.config, k)));
    } else {
      deepMerge(vals, clone(r.options));
    }
    persist();
  }
  function paintRecipes() {
    const card = (r, user) => el('button', { type: 'button', class: 'recipe' + (applied(r) ? ' active' : ''), onclick: () => applyRecipe(r) },
      el('span', { class: 'recipe-top' }, icon(r.icon || 'book'), el('span', { class: 'recipe-name', text: r.name }),
        user ? el('span', {
          class: 'recipe-x', role: 'button', title: 'Xóa công thức này', 'aria-label': 'Xóa công thức này', onclick: async (e) => {
            e.stopPropagation();
            if (!await confirmDialog('Xóa công thức?', `Xóa công thức "${r.name}".`, { okText: 'Xóa', danger: true })) return;
            userRecipes = userRecipes.filter((x) => x !== r);
            busy(null, async () => { await api('PUT', '/api/presets', { presets: userRecipes }); paintRecipes(); });
          },
        }, icon('x')) : null),
      el('span', { class: 'recipe-desc', text: r.desc || 'Công thức của bạn' }));
    recipeRow.replaceChildren(
      ...RECIPES.map((r) => card(r, false)),
      ...userRecipes.map((r) => card(r, true)),
      el('button', {
        type: 'button', class: 'recipe recipe-add', title: 'Lưu tùy chọn hiện tại thành công thức', onclick: async () => {
          const o = overrides();
          if (!countLeaves(o)) { toast('Hãy chọn hoặc tùy chỉnh trước, rồi lưu lại thành công thức', 'info'); return; }
          const name = await promptDialog('Lưu công thức', 'Tên công thức', { placeholder: 'Ví dụ: Kênh review đồ ăn' });
          if (!name) return;
          userRecipes = [...userRecipes.filter((x) => x.name !== name), { name, options: o, icon: 'book' }];
          busy(null, async () => { await api('PUT', '/api/presets', { presets: userRecipes }); paintRecipes(); toast('Đã lưu công thức', 'success'); });
        },
      }, icon('plus'), el('span', { text: 'Lưu công thức' })));
  }
  const summary = el('div', { class: 'summary' });
  function paintSummary() {
    summary.replaceChildren(
      ...summaryOf(vals).map(([ic, t]) => el('span', {
        class: 'sum-chip' + (ic === 'scissors' ? ' sum-chip-clickable' : ''),
        title: ic === 'scissors' ? 'Bấm để chỉnh chế độ Chia nhỏ video tự động' : '',
        onclick: ic === 'scissors' ? openOptions : null,
      }, icon(ic), t)),
      el('button', { type: 'button', class: 'btn btn-sm', onclick: openOptions }, icon('sliders'), 'Tùy chỉnh'));
  }
  function openOptions() {
    const form = OptionsForm({ vals, base: S.config, groups: ['split', 'translate', 'voice', 'subs', 'picture', 'sound'], storeKey: 'new', onChange: persist });
    const m = openModal([
      modalHead('sliders', 'Tùy chỉnh cho lượt này', () => m),
      el('div', { class: 'modal-body' }, el('p', { class: 'muted small', text: 'Chỉ áp dụng cho các video bạn sắp thêm. Muốn đổi lâu dài thì vào Cài đặt.' }), form.root),
      el('div', { class: 'modal-foot' },
        el('div', { class: 'left' }, el('button', { class: 'btn btn-ghost', onclick: () => { form.reset(); persist(); } }, icon('undo'), 'Về cài đặt chung')),
        el('button', { class: 'btn btn-primary', onclick: () => m.close() }, 'Xong')),
    ], { drawer: true });
  }

  // ------------------------------------------------ hàng đợi + gần đây
  const qList = el('div', { class: 'queue-list' });
  const qHead = el('div', { class: 'section-head' }, el('h2', { text: 'Đang xử lý' }), el('span', { class: 'grow' }));
  const pauseAllBtn = el('button', {
    class: 'btn btn-sm', hidden: true, onclick: () => busy(pauseAllBtn, async () => {
      if (S.queuePaused) {
        await api('POST', '/api/queue/resume');
        toast('Đã tiếp tục chạy hàng đợi', 'success');
      } else {
        await api('POST', '/api/queue/pause');
        toast('Đang tạm dừng và lưu tiến trình hàng đợi...', 'info');
      }
      pollSoon();
    }),
  });
  const clearBtn = el('button', {
    class: 'btn btn-sm btn-ghost', hidden: true, onclick: () => busy(clearBtn, async () => {
      const fin = S.queue.filter((i) => ['done', 'error', 'cancelled'].includes(i.state));
      for (const i of fin) { try { await api('DELETE', `/api/queue/${enc(i.qid)}`); } catch (_) { /* bỏ qua */ } }
      pollSoon();
    }),
  }, icon('trash'), 'Dọn mục đã xong');
  qHead.append(pauseAllBtn, clearBtn);
  const qWrap = el('section', { class: 'q-wrap', hidden: true }, qHead, qList);
  const cards = new Map();
  function renderQueue(items) {
    const seen = new Set();
    items.forEach((it, i) => {
      let c = cards.get(it.qid);
      if (!c) { c = QueueCard(it); cards.set(it.qid, c); } else c.update(it);
      seen.add(it.qid);
      if (qList.children[i] !== c.root) qList.insertBefore(c.root, qList.children[i] || null);
    });
    for (const [q, c] of cards) if (!seen.has(q)) { c.root.remove(); cards.delete(q); }
    qWrap.hidden = !items.length;
    const hasPending = items.some((i) => ['queued', 'running', 'paused'].includes(i.state));
    pauseAllBtn.hidden = !hasPending;
    if (hasPending) {
      pauseAllBtn.className = 'btn btn-sm' + (S.queuePaused ? ' btn-primary' : '');
      pauseAllBtn.replaceChildren(icon(S.queuePaused ? 'play' : 'pause'), S.queuePaused ? 'Tiếp tục chạy' : 'Tạm dừng tất cả');
    }
    clearBtn.hidden = !items.some((i) => ['done', 'error', 'cancelled'].includes(i.state));
  }

  const recent = el('section', { class: 'recent', hidden: true });
  async function loadRecent() {
    try {
      const jobs = (await api('GET', '/api/jobs')).jobs || [];
      if (!alive()) return;
      recent.hidden = !jobs.length;
      recent.replaceChildren(
        el('div', { class: 'section-head' }, el('h2', { text: 'Gần đây' }), el('span', { class: 'grow' }), el('a', { class: 'btn btn-sm btn-ghost', href: '#/library' }, 'Xem tất cả', icon('next'))),
        el('div', { class: 'recent-row' }, jobs.slice(0, 6).map((j) => el('a', { class: 'recent-card', href: '#/studio/' + enc(j.id), title: j.title },
          el('span', { class: 'recent-thumb' }, el('img', { alt: '', loading: 'lazy', src: j.thumb }), j.duration ? el('span', { class: 'jc-dur mono', text: fmtDur(j.duration) }) : null),
          el('span', { class: 'recent-title', text: j.title_vi || j.title }),
          el('span', { class: 'dim small', text: fmtAgo(j.created) })))));
    } catch (_) { /* không ảnh hưởng trang */ }
  }

  // ------------------------------------------------ cảnh báo chưa kết nối AI
  const tr = S.status && S.status.translator;
  const offlineBtn = (label) => el('button', { class: 'btn btn-sm btn-primary', onclick: (e) => { e.preventDefault(); openAiPack('translate', { onReady: () => loadStatus() }); } }, icon('download'), label);
  let aiBanner = null;
  if (tr && !tr.ready) {
    aiBanner = el('div', { class: 'banner banner-plain' }, icon('key'),
      el('div', {}, el('b', { text: 'Chưa có cách dịch chắc chắn. ' }), 'Google dịch miễn phí hay chặn. Tải Dịch offline (1,2 GB, không cần key, dịch ngay trên máy), hoặc kết nối AI để dịch tự nhiên, đúng xưng hô nhất.'),
      el('div', { class: 'banner-acts' }, offlineBtn('Tải Dịch offline'), el('a', { class: 'btn btn-sm', href: '#/settings' }, 'Kết nối AI')));
  } else if (tr && tr.chosen_ready && S.status && !S.status.offline && localStorage.getItem('ic.hide.offlinehint') !== '1') {
    const hide = el('button', { class: 'btn btn-xs btn-ghost', title: 'Ẩn gợi ý này', 'aria-label': 'Ẩn gợi ý này', onclick: () => { try { localStorage.setItem('ic.hide.offlinehint', '1'); } catch (_) { /* bỏ qua */ } aiBanner.remove(); } }, icon('x'));
    aiBanner = el('div', { class: 'banner banner-plain' }, icon('globe'),
      el('div', {}, el('b', { text: 'Dự phòng khi AI quá tải. ' }), 'Gemini gói miễn phí hay quá tải hoặc hết lượt trong ngày. Có Dịch offline (1,2 GB) thì iContent tự dịch tiếp ngay trên máy, video không bị dừng.'),
      el('div', { class: 'banner-acts' }, offlineBtn('Tải Dịch offline'), hide));
  }

  const dl = (S.status && S.status.downloads) || [];
  const dlBanner = dl.length ? el('div', { class: 'banner banner-plain' }, icon('download'),
    el('div', {}, el('b', { text: `Lần chạy đầu sẽ tải khoảng ${(dl.reduce((n, x) => n + x.mb, 0) / 1000).toFixed(1).replace('.', ',')} GB mô hình AI. ` }),
      'Chỉ tải một lần, hãy giữ kết nối mạng: ', dl.map((x) => x.name).join(', '), '.')) : null;

  main.append(
    el('div', { class: 'home' },
      el('header', { class: 'hero' },
        el('div', { class: 'eyebrow', text: 'Dịch & lồng tiếng video Trung Quốc' }),
        el('h1', { text: 'Dán link. Phần còn lại để máy lo.' }),
        el('p', { class: 'hero-sub', text: 'Tự tải video, xóa sub Trung, nhận dạng lời thoại, dịch đúng ngữ cảnh, lồng tiếng Việt hoặc tiếng nước ngoài (Anh, Indonesia, Thái...) khớp từng câu và dựng thành video sẵn sàng đăng.' })),
      aiBanner,
      dlBanner,
      drop,
      el('div', { class: 'section-head' }, el('h2', { text: 'Công thức' }), el('span', { class: 'grow' }), summary),
      recipeRow,
      qWrap,
      recent));
  updSources();
  syncVoiceBar(true);
  paintRecipes();
  paintSummary();
  renderQueue(S.queue);
  loadRecent();
  let doneCount = S.queue.filter((i) => i.state === 'done').length;
  const onQ = (items) => {
    renderQueue(items);
    const n = items.filter((i) => i.state === 'done').length;
    if (n !== doneCount) { doneCount = n; loadRecent(); }
  };
  queueListeners.add(onQ);
  setTimeout(() => ta.focus(), 50);
  const tick = setInterval(() => { for (const c of cards.values()) if (c.item.state === 'running') c.update(c.item); }, 1000);
  return () => { queueListeners.delete(onQ); clearInterval(tick); };
}
