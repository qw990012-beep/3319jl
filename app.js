'use strict';
/* 九蓮聖經朗讀（網頁版 / PWA）
 * 與手機 APP 相同的功能：目錄、離線下載、逐句高亮跟讀、語速、字音回報。
 * 資料（index.json、chNNN.json、chNNN.mp3、images/）放在網頁旁邊的 data/ 資料夾。 */
(() => {
const CONFIG = {
  DATA_BASE: new URL('data/', location.href).href, // 與網頁同一個網站
  GITHUB_REPO: 'qw990012-beep/3319jl',             // 字音回報要開在哪個 repo
  DATA_CACHE: 'jiulian-data-v1',
};
const RATES = [0.75, 1, 1.25, 1.5, 2];
const LANGS = { zh: '國語', tw: '台語', bm: '測試版' }; // zh 是正式版；tw、bm 是章節裡的附加版本
const hasCache = typeof caches !== 'undefined';

/* ---------- 小工具 ---------- */
const $ = (s, r = document) => r.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k === 'data') Object.assign(el.dataset, v);
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const fmtDur = (s) => `${Math.floor(s / 60)}分${String(Math.round(s % 60)).padStart(2, '0')}秒`;
const mb = (n) => (n ? `${(n / 1048576).toFixed(1)} MB` : '');
const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 存不了就算了 */ } };

/* ---------- 狀態 ---------- */
const DEFAULTS = { fontSize: 22, rate: 1, rareAsImage: false, theme: 'auto', autoNext: true, lang: 'zh' };
const S = { index: null, offline: false, reason: null, settings: { ...DEFAULTS, ...lsGet('jl.settings', {}) }, busy: {}, bulk: null, stopBulk: false };
const R = { token: 0, base: null, keep: null, meta: null, data: null, flat: [], spans: [], cur: -1, follow: true, blob: null, raf: 0, autoplay: false, wake: null };
const audio = $('#player');
const app = $('#app');

/* 依語音設定取出這一章要用的檔案：台語版／測試版（有的話），否則國語版 */
function V(m) {
  const l = S.settings.lang;
  if (l !== 'zh' && m[l]) return { ...m, ...m[l], lang: l };
  return { ...m, lang: 'zh' };
}

/* ---------- 設定與主題 ---------- */
function saveSettings() { lsSet('jl.settings', S.settings); }
function applyTheme() {
  const t = S.settings.theme;
  const dark = t === 'dark' || (t === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const m = $('meta[name=theme-color]');
  if (m) m.content = dark ? '#15130F' : '#8B2F2F';
}
matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', applyTheme);

/* ---------- 資料層 ---------- */
const issueUrl = (chapter, sentence, speech, lang) => {
  const body = [`品別：${chapter}`, `語言：${LANGS[lang] || LANGS.zh}`, `句子：${sentence}`, `目前朗讀文字：${speech || sentence}`, '', '有問題的字（或詞）：', '正確讀音（注音）：', '補充說明：'].join('\n');
  return `https://github.com/${CONFIG.GITHUB_REPO}/issues/new?title=${encodeURIComponent('字音回報：' + chapter + (lang && lang !== 'zh' ? `（${LANGS[lang]}）` : ''))}&body=${encodeURIComponent(body)}&labels=${encodeURIComponent('字音回報')}`;
};
const dataUrl = (name) => CONFIG.DATA_BASE + name;
const imgUrl = (name) => CONFIG.DATA_BASE + 'images/' + name;
const openCache = () => caches.open(CONFIG.DATA_CACHE);
const revMap = () => lsGet('jl.rev', {});

async function loadIndex() {
  const url = dataUrl('index.json');
  try {
    const r = await fetch(url + '?t=' + Date.now(), { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const text = await r.text();
    const index = JSON.parse(text);
    if (hasCache) (await openCache()).put(url, new Response(text, { headers: { 'Content-Type': 'application/json' } })).catch(() => {});
    return { index, offline: false };
  } catch (e) {
    if (hasCache) {
      const hit = await (await openCache()).match(url);
      if (hit) return { index: await hit.json(), offline: true, reason: String(e) };
    }
    return { index: null, offline: true, reason: String(e) };
  }
}

function chapterState(m) {
  const r = revMap()[m.manifest];
  return !r ? 'none' : r === m.rev ? 'ok' : 'stale';
}

function imagesIn(data) {
  const names = new Set(Object.values(S.index?.rareChars || {}));
  for (const b of data.blocks) {
    if (b.type === 'image') names.add(b.file);
    else for (const s of b.sentences) for (const m of s.text.matchAll(/\[\[IMG:([^\]]+)\]\]/g)) names.add(m[1]);
  }
  return [...names];
}

async function loadChapterData(m) {
  if (hasCache) {
    const hit = await (await openCache()).match(dataUrl(m.manifest));
    if (hit) return hit.json();
  }
  const r = await fetch(dataUrl(m.manifest) + '?v=' + m.rev);
  if (!r.ok) throw new Error('HTTP ' + r.status + '（' + m.manifest + '）');
  return r.json();
}

async function audioSource(m) {
  if (hasCache) {
    const hit = await (await openCache()).match(dataUrl(m.audio));
    if (hit) return { url: URL.createObjectURL(await hit.blob()), local: true };
  }
  return { url: dataUrl(m.audio) + '?v=' + m.rev, local: false };
}

async function downloadChapter(m, onProgress) {
  if (!hasCache) throw new Error('這個瀏覽器不支援離線儲存（需要 https 網址）');
  const cache = await openCache();
  const mr = await fetch(dataUrl(m.manifest) + '?v=' + m.rev, { cache: 'no-store' });
  if (!mr.ok) throw new Error('HTTP ' + mr.status + '（' + m.manifest + '）');
  const mtext = await mr.text();
  const data = JSON.parse(mtext);
  await cache.put(dataUrl(m.manifest), new Response(mtext, { headers: { 'Content-Type': 'application/json' } }));
  for (const name of imagesIn(data)) {
    if (!(await cache.match(imgUrl(name)))) {
      const r = await fetch(imgUrl(name));
      if (r.ok) await cache.put(imgUrl(name), r);
    }
  }
  const ar = await fetch(dataUrl(m.audio) + '?v=' + m.rev, { cache: 'no-store' });
  if (!ar.ok) throw new Error('HTTP ' + ar.status + '（' + m.audio + '）');
  const total = +ar.headers.get('Content-Length') || m.size || 0;
  const reader = ar.body.getReader();
  const chunks = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    got += value.length;
    if (onProgress && total) onProgress(Math.min(1, got / total));
  }
  await cache.put(dataUrl(m.audio), new Response(new Blob(chunks, { type: 'audio/mpeg' }), { headers: { 'Content-Type': 'audio/mpeg' } }));
  const rm = revMap(); rm[m.manifest] = m.rev; lsSet('jl.rev', rm);
}

async function deleteChapter(m) {
  if (hasCache) { const c = await openCache(); await c.delete(dataUrl(m.audio)); await c.delete(dataUrl(m.manifest)); }
  const rm = revMap(); delete rm[m.manifest]; lsSet('jl.rev', rm);
}

async function verifyDownloads() {
  if (!hasCache || !S.index) return;
  const c = await openCache(); const rm = revMap(); let changed = false;
  for (const base of S.index.chapters) for (const m of [base, base.tw && { ...base, ...base.tw }, base.bm && { ...base, ...base.bm }].filter(Boolean)) {
    if (rm[m.manifest] && !(await c.match(dataUrl(m.audio)))) { delete rm[m.manifest]; changed = true; }
  }
  if (changed) { lsSet('jl.rev', rm); if (!location.hash.startsWith('#/ch/')) route(); }
}

/* ---------- 文字切段（與手機 APP 相同） ---------- */
function splitSegments(text, rare, rareAsImage) {
  const out = []; let buf = '';
  const flush = () => { if (buf) out.push({ t: 'text', v: buf }); buf = ''; };
  const pushText = (s) => { for (const ch of s) { if (rareAsImage && rare[ch]) { flush(); out.push({ t: 'img', name: rare[ch] }); } else buf += ch; } };
  let last = 0;
  for (const m of text.matchAll(/\[\[IMG:([^\]]+)\]\]/g)) {
    pushText(text.slice(last, m.index)); flush();
    out.push({ t: 'img', name: m[1] });
    last = m.index + m[0].length;
  }
  pushText(text.slice(last)); flush();
  return out;
}
function appendSegments(el, text) {
  for (const g of splitSegments(text, S.index?.rareChars || {}, S.settings.rareAsImage)) {
    if (g.t === 'text') el.append(document.createTextNode(g.v));
    else el.append(h('img', { class: 'glyph', src: imgUrl(g.name), alt: '', loading: 'lazy' }));
  }
}
const plain = (t) => t.replace(/\[\[IMG:[^\]]+\]\]/g, '□');

/* ---------- 畫面：目錄 ---------- */
function render(node) { app.replaceChildren(node); window.scrollTo(0, 0); }

function tagText(m) {
  const b = S.busy[m.id];
  if (b !== undefined) return `${Math.round(b * 100)}%`;
  const st = chapterState(V(m));
  return st === 'ok' ? '已下載' : st === 'stale' ? '有更新' : '下載';
}

async function doDownload(m) {
  if (m.id in S.busy) return true;
  S.busy[m.id] = 0; refreshTag(m);
  try {
    await downloadChapter(V(m), (f) => { S.busy[m.id] = f; refreshTag(m); });
    return true;
  } catch (e) {
    alert(`下載失敗：${m.title}\n${e.message || e}\n請確認網路後再試。`);
    return false;
  } finally { delete S.busy[m.id]; refreshTag(m); }
}
function refreshTag(m) {
  const el = document.querySelector(`[data-tag="${m.id}"]`);
  if (!el) return;
  el.textContent = tagText(m);
  const st = chapterState(V(m));
  el.className = 'tag' + (m.id in S.busy ? '' : st === 'ok' ? ' ok' : st === 'stale' ? ' stale' : '');
}

async function downloadAll() {
  const todo = S.index.chapters.filter((m) => chapterState(V(m)) !== 'ok');
  if (!todo.length) return alert('全部都已經是最新的了');
  const total = todo.reduce((s, m) => s + (V(m).size || 0), 0);
  if (!confirm(`要下載 ${todo.length} 章${total ? `，約 ${mb(total)}` : ''}嗎？建議連 Wi-Fi。`)) return;
  S.stopBulk = false;
  for (let i = 0; i < todo.length && !S.stopBulk; i++) {
    S.bulk = `下載中 ${i + 1}/${todo.length}：${todo[i].title}`; updateBanner();
    if (!(await doDownload(todo[i]))) break;
  }
  S.bulk = null; updateBanner();
}
function updateBanner() {
  const el = $('#bulk');
  if (!el) return;
  el.replaceChildren();
  if (S.bulk) { el.hidden = false; el.append(S.bulk + '　', h('button', { onclick: () => { S.stopBulk = true; } }, '停止')); } else el.hidden = true;
}

function showList() {
  stopAudio(); R.token++;
  document.title = '九蓮聖經朗讀';
  if (!S.index) {
    return render(h('div', { class: 'wrap' }, h('div', { class: 'panel' },
      h('h2', { text: '讀不到經文目錄' }), h('p', { class: 'note2', text: S.reason || '' }),
      h('button', { class: 'pill', onclick: reloadIndex }, '重試'))));
  }
  const pos = lsGet('jl.pos', null);
  const last = pos && S.index.chapters.find((c) => c.id === pos.id);
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const rows = S.index.chapters.map((m) => {
    const v = V(m);
    const st = chapterState(v);
    return h('li', { class: 'row', onclick: () => { location.hash = '#/ch/' + m.id; } },
      h('div', { class: 'main' },
        h('div', { class: 't', text: m.title }),
        h('div', { class: 's' }, fmtDur(v.duration), v.size ? `　${mb(v.size)}` : '', v.lang !== S.settings.lang ? h('span', { text: `　‧ 尚無${LANGS[S.settings.lang]}（播國語）` }) : null, last && last.id === m.id ? h('span', { class: 'last', text: '　‧ 上次聽到這裡' }) : null)),
      st !== 'none' ? h('button', { class: 'del', onclick: async (e) => { e.stopPropagation(); if (confirm(`刪除「${m.title}」已下載的內容？`)) { await deleteChapter(v); showList(); } } }, '刪除') : null,
      h('button', { class: 'tag' + (st === 'ok' ? ' ok' : st === 'stale' ? ' stale' : ''), data: { tag: m.id },
        onclick: (e) => { e.stopPropagation(); if (chapterState(V(m)) !== 'ok') doDownload(m); } }, tagText(m)));
  });
  render(h('div', { class: 'wrap' },
    h('div', { class: 'header' }, h('h1', { text: '九蓮聖經' }),
      h('div', { class: 'btns' },
        window.JL_SITE?.homeUrl ? h('a', { class: 'pill', href: window.JL_SITE.homeUrl }, '← 主選單') : null,
        last ? h('button', { class: 'pill solid', onclick: () => { location.hash = '#/ch/' + last.id; } }, '繼續：' + last.title) : null,
        h('button', { class: 'pill', onclick: toggleLang }, '語音：' + LANGS[S.settings.lang]),
        h('button', { class: 'pill', onclick: downloadAll }, '全部下載'),
        h('button', { class: 'pill', onclick: reloadIndex }, '更新目錄'),
        h('button', { class: 'pill', onclick: () => { location.hash = '#/settings'; } }, '設定'))),
    S.offline ? h('div', { class: 'banner' }, '連不到資料網站，顯示的是上次的目錄（已下載的章節仍可閱讀與播放）。', h('button', { onclick: reloadIndex }, '點這裡重試'), S.reason ? h('div', { text: '原因：' + S.reason }) : null) : null,
    h('div', { class: 'banner', id: 'bulk', hidden: true }),
    h('ul', { class: 'list' }, rows),
    h('div', { class: 'foot' }, '點章節開啟朗讀；「下載」可離線收聽。',
      ios && !standalone && !lsGet('jl.iosHint', false) ? h('div', { style: 'margin-top:8px' }, 'iPhone：按 Safari 的「分享」→「加入主畫面」，就能像 APP 一樣使用。', h('button', { class: 'del', onclick: () => { lsSet('jl.iosHint', true); showList(); } }, '不再提示')) : null)));
  updateBanner();
}

async function reloadIndex() {
  const r = await loadIndex();
  if (r.index) S.index = r.index;
  S.offline = r.offline; S.reason = r.offline ? r.reason : null;
  route(); verifyDownloads();
}

/* ---------- 畫面：朗讀頁 ---------- */
function readerShell(m) {
  const b = (id, txt, fn, extra) => h('button', Object.assign({ id, onclick: fn }, extra || {}), txt);
  return h('div', { class: 'wrap' },
    h('div', { class: 'top' },
      h('div', { class: 'l' }, h('button', { class: 'link', onclick: () => { location.hash = '#/'; } }, '‹ 目錄')),
      h('div', { class: 'r' },
        h('button', { class: 'link', id: 'langBtn', title: '切換語音', onclick: toggleLang }, LANGS[S.settings.lang]),
        h('button', { class: 'link', title: '縮小文字', onclick: () => setFont(-2) }, 'A−'),
        h('button', { class: 'link', title: '放大文字', onclick: () => setFont(2) }, 'A＋'),
        h('button', { class: 'link', id: 'rareBtn', onclick: toggleRare }, S.settings.rareAsImage ? '罕用字:圖' : '罕用字:字'))),
    h('div', { class: 'reading', id: 'reading' }, h('p', { class: 'para', text: '載入中…' })),
    h('button', { class: 'follow', id: 'follow', hidden: true, onclick: () => setFollow(true) }, '回到朗讀位置'),
    h('div', { class: 'bar' }, h('div', { class: 'in' },
      h('input', { class: 'seek', id: 'seek', type: 'range', min: 0, max: 1000, value: 0, 'aria-label': '播放進度', oninput: (e) => { if (audio.duration) audio.currentTime = (e.target.value / 1000) * audio.duration; } }),
      h('div', { class: 'times' }, h('span', { id: 'tNow', text: '0:00' }), h('span', { id: 'aiTag', class: 'aitag', text: aiLabel(m) }), h('span', { id: 'tAll', text: clock(m.duration) })),
      h('div', { class: 'ctrl' },
        b('bPrevCh', '⏮', () => goChapter(-1), { title: '上一章' }),
        b('bPrev', '◀︎句', prevSentence, { title: '上一句（←）' }),
        b('bPlay', '▶', togglePlay, { class: 'play', title: '播放／暫停（空白鍵）' }),
        b('bNext', '句▶︎', nextSentence, { title: '下一句（→）' }),
        b('bRate', S.settings.rate + '×', cycleRate, { title: '語速' }),
        b('bReport', '⚑', reportCurrent, { title: '回報這句的字音問題' }),
        b('bNextCh', '⏭', () => goChapter(1), { title: '下一章' })))));
}

function buildReading(data) {
  const box = $('#reading');
  box.replaceChildren();
  box.style.fontSize = S.settings.fontSize + 'px';
  R.flat = []; R.spans = []; R.cur = -1;
  data.blocks.forEach((b, bi) => {
    if (b.type === 'image') {
      const fig = h('div', { class: 'fig' }, h('img', { src: imgUrl(b.file), alt: b.note || '' }), b.note ? h('div', { class: 'note', text: b.note }) : null);
      // 有朗讀內容的圖片（例如囊文）：文字不顯示，唸到時整張圖亮起來
      (b.sentences || []).forEach((s, k) => {
        const i = R.flat.length;
        R.flat.push({ start: s.start, end: s.end, text: s.text, speech: s.speech });
        R.spans.push(fig);
        if (k === 0) fig.dataset.i = i;
      });
      box.append(fig);
      return;
    }
    const p = h('p', { class: 'para' + (bi === 0 ? ' title' : '') });
    b.sentences.forEach((s) => {
      const i = R.flat.length;
      R.flat.push({ start: s.start, end: s.end, text: s.text, speech: s.speech });
      const span = h('span', { class: 'sent', data: { i } });
      appendSegments(span, s.text);
      R.spans.push(span); p.append(span);
    });
    box.append(p);
  });
  // 點一下跳到該句；按住（手機）或右鍵（電腦）回報字音
  let timer = 0, fired = false;
  box.onpointerdown = (e) => {
    const sp = e.target.closest?.('.sent, .fig[data-i]'); if (!sp) return;
    fired = false; clearTimeout(timer);
    timer = setTimeout(() => { fired = true; reportSentence(+sp.dataset.i); }, 650);
  };
  const cancel = () => clearTimeout(timer);
  box.onpointerup = box.onpointerleave = box.onpointercancel = cancel;
  box.onpointermove = (e) => { if (Math.abs(e.movementX) + Math.abs(e.movementY) > 6) cancel(); };
  box.onclick = (e) => { const sp = e.target.closest?.('.sent, .fig[data-i]'); if (sp && !fired) playSentence(+sp.dataset.i); };
  box.oncontextmenu = (e) => { const sp = e.target.closest?.('.sent, .fig[data-i]'); if (sp) { e.preventDefault(); reportSentence(+sp.dataset.i); } };
}

function reportSentence(i) {
  const s = R.flat[i]; if (!s || $('dialog[open]')) return;
  const url = window.JL_SITE?.reportUrl;
  if (url) { openReport(url, R.base.title + (R.meta.lang !== 'zh' ? `（${LANGS[R.meta.lang]}）` : ''), plain(s.text), s.speech); return; }
  if (confirm(`這句有字音問題嗎？\n\n${plain(s.text)}\n\n按「確定」會開啟 GitHub 回報頁面。`)) window.open(issueUrl(R.base.title, plain(s.text), s.speech, R.meta.lang), '_blank', 'noopener');
}
/* 網站內回報表單：使用者不需要任何帳號 */
function openReport(url, chapter, sentence, speech) {
  audio.pause();
  const field = (label, el) => h('label', { class: 'rf' }, h('span', { text: label }), el);
  const word = h('input', { type: 'text', maxlength: 50 });
  const sound = h('input', { type: 'text', maxlength: 50 });
  const note = h('textarea', { rows: 3, maxlength: 500 });
  const name = h('input', { type: 'text', maxlength: 30 });
  const msg = h('p', { class: 'note2' });
  const send = h('button', { class: 'pill solid', type: 'button' }, '送出');
  const dlg = h('dialog', { class: 'report' },
    h('h3', { text: '回報字音問題' }),
    h('p', { class: 'note2', text: `${chapter}：${sentence}` }),
    field('有問題的字（或詞）', word), field('正確讀音（注音，可不填）', sound),
    field('補充說明（可不填）', note), field('您的稱呼（可不填）', name), msg,
    h('div', { class: 'btns' }, send, h('button', { class: 'pill', type: 'button', onclick: () => dlg.close() }, '關閉')));
  send.onclick = async () => {
    if (!word.value.trim() && !note.value.trim()) { msg.textContent = '請填寫有問題的字，或補充說明。'; return; }
    send.disabled = true; msg.textContent = '送出中…';
    try {
      const body = new URLSearchParams({ chapter, sentence, speech: speech || sentence, word: word.value, sound: sound.value, note: note.value, name: name.value });
      const r = await fetch(url, { method: 'POST', body });
      if (!r.ok || (await r.text()).trim() !== 'OK') throw new Error('HTTP ' + r.status);
      msg.textContent = '已收到，謝謝您的回報！'; send.remove();
    } catch {
      msg.textContent = '送出失敗，請確認網路後再試。'; send.disabled = false;
    }
  };
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
}
function reportCurrent() { reportSentence(R.cur >= 0 ? R.cur : 0); }

function findCur(t) {
  let lo = 0, hi = R.flat.length - 1, ans = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (R.flat[m].start <= t + 0.02) { ans = m; lo = m + 1; } else hi = m - 1; }
  return ans;
}
function updateHighlight() {
  const cur = findCur(audio.currentTime);
  if (cur === R.cur) return;
  R.spans[R.cur]?.classList.remove('active');
  R.spans[cur]?.classList.add('active');
  R.cur = cur;
  if (R.follow && cur >= 0) R.spans[cur].scrollIntoView({ block: 'center', behavior: 'smooth' });
}
function updateTime() {
  const d = audio.duration || R.meta?.duration || 0;
  const now = $('#tNow'); if (!now) return;
  now.textContent = clock(audio.currentTime);
  $('#tAll').textContent = clock(d);
  const sk = $('#seek'); if (sk && document.activeElement !== sk) sk.value = d ? (audio.currentTime / d) * 1000 : 0;
}
function tick() { updateHighlight(); updateTime(); if (!audio.paused) R.raf = requestAnimationFrame(tick); }
function setFollow(v) { R.follow = v; const f = $('#follow'); if (f) f.hidden = v; if (v && R.cur >= 0) R.spans[R.cur]?.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
function seekTo(sec) { audio.currentTime = Math.max(0, Math.min(sec, audio.duration || sec)); }
function playSentence(i) { setFollow(true); seekTo(R.flat[i].start); audio.play().catch(() => {}); }
function togglePlay() { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); }
function prevSentence() {
  if (R.cur < 0) return seekTo(0);
  if (audio.currentTime - R.flat[R.cur].start > 1.5 || R.cur === 0) seekTo(R.flat[R.cur].start); else seekTo(R.flat[R.cur - 1].start);
}
function nextSentence() { if (R.cur + 1 < R.flat.length) seekTo(R.flat[R.cur + 1].start); }
function cycleRate() {
  const i = RATES.indexOf(S.settings.rate);
  S.settings.rate = RATES[(i + 1) % RATES.length]; saveSettings();
  audio.playbackRate = S.settings.rate; $('#bRate').textContent = S.settings.rate + '×';
}
function setFont(d) { S.settings.fontSize = Math.max(14, Math.min(40, S.settings.fontSize + d)); saveSettings(); const b = $('#reading'); if (b) b.style.fontSize = S.settings.fontSize + 'px'; }
function toggleRare() {
  S.settings.rareAsImage = !S.settings.rareAsImage; saveSettings();
  $('#rareBtn').textContent = S.settings.rareAsImage ? '罕用字:圖' : '罕用字:字';
  if (R.data) { const cur = R.cur; buildReading(R.data); R.cur = -1; if (cur >= 0) updateHighlight(); }
}
function chapterAt(delta) { return S.index.chapters.find((c) => c.order === R.meta.order + delta); }
function goChapter(delta) { const c = chapterAt(delta); if (c) location.hash = '#/ch/' + c.id; }

function stopAudio() {
  audio.pause(); cancelAnimationFrame(R.raf);
  if (R.blob) { URL.revokeObjectURL(R.blob); R.blob = null; }
  audio.removeAttribute('src'); audio.load();
  releaseWake();
}

async function openChapter(id) {
  const base = S.index?.chapters.find((c) => c.id === id);
  if (!base) { location.hash = '#/'; return; }
  const m = V(base);
  const token = ++R.token;
  audio.pause(); R.base = base; R.meta = m; R.data = null; R.follow = true;
  document.title = m.title + '｜九蓮聖經朗讀';
  render(readerShell(m));
  $('#bPrevCh').disabled = !chapterAt(-1); $('#bNextCh').disabled = !chapterAt(1);
  let data;
  try { data = await loadChapterData(m); } catch (e) { if (token === R.token) $('#reading').textContent = '讀取失敗：' + (e.message || e) + '（請確認網路，或先下載這一章）'; return; }
  if (token !== R.token) return;
  R.data = data; buildReading(data);
  const src = await audioSource(m);
  if (token !== R.token) { if (src.local) URL.revokeObjectURL(src.url); return; }
  if (R.blob) URL.revokeObjectURL(R.blob);
  R.blob = src.local ? src.url : null;
  const pos = lsGet('jl.pos', null);
  audio.src = src.url; audio.playbackRate = S.settings.rate;
  const keep = R.keep; R.keep = null;
  audio.addEventListener('loadedmetadata', () => {
    if (keep) { // 切換語音：回到同一句
      const f = R.flat[keep.idx]; if (f) audio.currentTime = f.start;
      if (keep.playing) audio.play().catch(() => {});
    } else if (!R.autoplay && pos && pos.id === id && pos.t > 5 && pos.t < (audio.duration || m.duration) - 5) audio.currentTime = pos.t;
    updateHighlight(); updateTime();
  }, { once: true });
  if (R.autoplay) { R.autoplay = false; audio.play().catch(() => {}); }
  setMediaSession(m);
}

function aiLabel(m) {
  const want = S.settings.lang;
  return LANGS[m.lang] + '・AI 合成語音' + (m.lang !== want ? `（此章尚無${LANGS[want]}）` : '');
}

/* 輪流切換語音（目錄頁與朗讀頁共用）；目錄裡完全沒有的版本會跳過 */
function toggleLang() {
  const has = Object.keys(LANGS).filter((l) => l === 'zh' || S.index?.chapters.some((c) => c[l]));
  S.settings.lang = has[(has.indexOf(S.settings.lang) + 1) % has.length]; saveSettings();
  if (location.hash.startsWith('#/ch/') && R.base) {
    R.keep = { idx: Math.max(R.cur, 0), playing: !audio.paused };
    openChapter(R.base.id);
  } else route();
}

/* ---------- 音訊事件、系統播放控制、螢幕常亮 ---------- */
async function requestWake() { try { if ('wakeLock' in navigator && !R.wake) { R.wake = await navigator.wakeLock.request('screen'); R.wake.addEventListener('release', () => { R.wake = null; }); } } catch { /* 不支援就算了 */ } }
function releaseWake() { try { R.wake?.release(); } catch { /* ignore */ } R.wake = null; }
let lastSave = 0;
audio.addEventListener('play', () => { const b = $('#bPlay'); if (b) b.textContent = '❚❚'; cancelAnimationFrame(R.raf); tick(); requestWake(); if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'; });
audio.addEventListener('pause', () => { const b = $('#bPlay'); if (b) b.textContent = '▶'; releaseWake(); if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'paused'; });
audio.addEventListener('timeupdate', () => {
  updateTime();
  if (R.meta && Date.now() - lastSave > 4000 && !audio.paused) { lastSave = Date.now(); lsSet('jl.pos', { id: R.meta.id, t: audio.currentTime }); }
});
audio.addEventListener('seeked', () => { updateHighlight(); updateTime(); });
audio.addEventListener('ended', () => {
  if (R.meta) lsSet('jl.pos', { id: R.meta.id, t: 0 });
  if (S.settings.autoNext && R.meta && chapterAt(1)) { R.autoplay = true; goChapter(1); }
});

function setMediaSession(m) {
  if (!('mediaSession' in navigator)) return;
  navigator.mediaSession.metadata = new MediaMetadata({ title: m.title, artist: m.lang !== 'zh' ? `九蓮聖經（${LANGS[m.lang]}）` : '九蓮聖經', artwork: [{ src: new URL('icons/icon-512.png', location.href).href, sizes: '512x512', type: 'image/png' }] });
  const set = (a, f) => { try { navigator.mediaSession.setActionHandler(a, f); } catch { /* 部分瀏覽器不支援 */ } };
  set('play', () => audio.play()); set('pause', () => audio.pause());
  set('previoustrack', () => goChapter(-1)); set('nexttrack', () => goChapter(1));
  set('seekbackward', prevSentence); set('seekforward', nextSentence);
  set('seekto', (d) => { if (d.seekTime != null) audio.currentTime = d.seekTime; });
}

for (const ev of ['wheel', 'touchmove']) window.addEventListener(ev, () => { if (location.hash.startsWith('#/ch/') && R.follow) setFollow(false); }, { passive: true });
window.addEventListener('keydown', (e) => {
  if (!location.hash.startsWith('#/ch/') || $('dialog[open]') || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); prevSentence(); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); nextSentence(); }
  else if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key) && R.follow) setFollow(false);
});

/* ---------- 設定頁 ---------- */
async function showSettings() {
  stopAudio(); R.token++;
  const est = navigator.storage?.estimate ? await navigator.storage.estimate().catch(() => null) : null;
  const row = (label, hint, ctl) => h('div', { class: 'set' }, h('div', { class: 'lab' }, label, hint ? h('span', { class: 'hint', text: hint }) : null), ctl);
  render(h('div', { class: 'wrap' }, h('div', { class: 'panel' },
    h('button', { class: 'link', onclick: () => { location.hash = '#/'; } }, '‹ 返回'),
    h('h2', { text: '設定' }),
    row('朗讀語音', '台語版與測試版為 AI 合成語音；沒有該版本的章節會播國語。', h('select', { onchange: (e) => { S.settings.lang = e.target.value; saveSettings(); } },
      ...Object.entries(LANGS).map(([v, t]) => h('option', { value: v, selected: S.settings.lang === v }, t)))),
    row('外觀', null, h('select', { onchange: (e) => { S.settings.theme = e.target.value; saveSettings(); applyTheme(); } },
      ...[['auto', '跟隨系統'], ['light', '淺色'], ['dark', '夜間']].map(([v, t]) => h('option', { value: v, selected: S.settings.theme === v }, t)))),
    row('播完自動接下一章', null, h('input', { type: 'checkbox', checked: S.settings.autoNext, onchange: (e) => { S.settings.autoNext = e.target.checked; saveSettings(); } })),
    row('罕用字改用圖片顯示', '有些罕用字（例如 𥅟𥄸）裝置字型可能沒有，會顯示成方框。開啟後改用圖片，一定看得到。',
      h('input', { type: 'checkbox', checked: S.settings.rareAsImage, onchange: (e) => { S.settings.rareAsImage = e.target.checked; saveSettings(); } })),
    row(`文字大小：${S.settings.fontSize}`, null, h('input', { type: 'range', min: 14, max: 40, step: 2, value: S.settings.fontSize, oninput: (e) => { S.settings.fontSize = +e.target.value; saveSettings(); e.target.closest('.set').querySelector('.lab').firstChild.textContent = `文字大小：${S.settings.fontSize}`; } })),
    row('已下載的內容', est ? `目前約佔 ${mb(est.usage)}（瀏覽器可用 ${mb(est.quota)}）` : null,
      h('button', { class: 'pill', onclick: async () => { if (confirm('要刪除所有已下載的章節嗎？（目錄與設定會保留）')) { if (hasCache) await caches.delete(CONFIG.DATA_CACHE); lsSet('jl.rev', {}); await reloadIndex(); location.hash = '#/'; } } }, '全部刪除')),
    h('p', { class: 'note2' }, '播放時長按任何一句（電腦：按右鍵），或按控制列的 ⚑，可以回報字音問題。',
      h('br'), '快速鍵：空白鍵 播放／暫停；← → 上一句／下一句。'))));
}

/* ---------- 路由與啟動 ---------- */
function route() {
  const hash = location.hash || '#/';
  if (hash.startsWith('#/ch/')) { if (S.index) openChapter(+hash.slice(5)); else showList(); }
  else if (hash === '#/settings') showSettings();
  else showList();
}
window.addEventListener('hashchange', route);

function migrateRev() {
  const rm = revMap(); let ch = false;
  for (const m of S.index?.chapters || []) if (rm[m.id] && !rm[m.manifest]) { rm[m.manifest] = rm[m.id]; delete rm[m.id]; ch = true; }
  if (ch) lsSet('jl.rev', rm);
}

(async function init() {
  applyTheme();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
  if (navigator.storage?.persist) navigator.storage.persist().catch(() => {});
  render(h('div', { class: 'wrap' }, h('div', { class: 'panel' }, h('p', { class: 'note2', text: '載入目錄中…' }))));
  const r = await loadIndex();
  S.index = r.index; S.offline = r.offline; S.reason = r.offline ? r.reason : null;
  migrateRev(); route(); verifyDownloads();
})();

window.JL = { S, R, V, audio, splitSegments, findCur, issueUrl, chapterState, downloadChapter };
})();
