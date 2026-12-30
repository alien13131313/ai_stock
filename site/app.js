'use strict';
const $ = s => document.querySelector(s), view = $('#view');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n, d = 2) => n == null ? '—' : Number(n).toLocaleString('zh-TW', {maximumFractionDigits: d});
const KIND = {lt: '長期存股', dt: '當天沖銷', st: '零股短線'};
const V = {yes: '✓ 適合', watch: '△ 觀察', no: '✕ 不適合'}, VK = {y: 'yes', w: 'watch', n: 'no'};
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem('tw-' + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('tw-' + k, JSON.stringify(v)); } catch { /* 無痕模式不能存，略過 */ } },
};
const FEE = 0.001425, TAX = etf => etf ? 0.001 : 0.003;
// [名稱, 是否日線, 顯示幾根]
const MODES = {t: ['當天走勢', true, 0], m1: ['近一個月日線', true, 22], d: ['近半年日線', true, 999], w6: ['近半年週線', false, 26], w: ['近三年週線', false, 999]};
let IDX, tab = 'lt', mode = MODES[store.get('mode')] ? store.get('mode') : 'd', cur = null, listKind = 'lt', listMax = 15;
const SORT = {ok: '符合條件多的在前', lo: '股價低到高', hi: '股價高到低'};
const shards = {};
const budget = () => Math.max(0, Number(store.get('budget', 3000)) || 0), minFee = () => Number(store.get('minfee', 1));
const fee = amt => Math.max(minFee(), Math.floor(amt * FEE));
const pill = v => `<span class="v ${v}">${V[v]}</span>`;
const chg = n => `<span class="${n > 0 ? 'up' : n < 0 ? 'down' : ''}">${n > 0 ? '▲' : n < 0 ? '▼' : ''}${fmt(Math.abs(n))}%</span>`;

async function getJSON(u) {
  const r = await fetch(u, {cache: 'no-cache'});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

/* ── 搜尋 ── */
const q = $('#q'), hits = $('#hits');
let sel = 0;
function find(t) {
  t = t.trim().toUpperCase().replace(/台/g, '臺');
  if (!t || !IDX) return [];
  const nm = s => s[1].toUpperCase().replace(/台/g, '臺');
  const rank = s => s[0] === t || nm(s) === t ? 0 : s[0].startsWith(t) ? 1 : nm(s).startsWith(t) ? 2 : nm(s).includes(t) ? 3 : 9;
  return IDX.stocks.map(s => [rank(s), s]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || b[1][10] - a[1][10]).slice(0, 12).map(x => x[1]);
}
function showHits() {
  const r = find(q.value);
  hits.hidden = !q.value.trim();
  hits.innerHTML = r.length ? r.map((s, i) => `<li><a href="#${s[0]}" class="${i === sel ? 'on' : ''}"><span>${s[0]} ${esc(s[1])}</span><span>${fmt(s[2])}</span></a></li>`).join('')
    : '<li class="muted" style="padding:10px">找不到。可能是興櫃、剛上市未滿一個多月，或最近一天沒有成交。</li>';
}
q.addEventListener('input', () => { sel = 0; showHits(); });
q.addEventListener('keydown', e => {
  const r = find(q.value);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, Math.min(r.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1))); showHits(); }
  if (e.key === 'Enter' && r[sel]) { location.hash = r[sel][0]; closeHits(); }
  if (e.key === 'Escape') closeHits();
});
function closeHits() { hits.hidden = true; q.value = ''; q.blur(); }
document.addEventListener('click', e => { if (e.target.closest('#hits a')) closeHits(); else if (!e.target.closest('.search')) hits.hidden = true; });

/* ── 首頁 ── */
const row = (s, k) => `<a class="row" href="#${s[0]}"><span><b>${esc(s[1])}</b> <small>${s[0]}${k === 'dt' ? `<br>一張約 ${fmt(s[2] * 1000, 0)} 元` : ''}</small></span><span>${fmt(s[2])}<br><small>${chg(s[3])}</small></span>${pill(VK[s[{lt: 4, dt: 5, st: 6}[k]]])}</a>`;
function home() {
  cur = null; document.title = '台股判斷小幫手';
  const col = {lt: 4, dt: 5, st: 6}[listKind], sc = {lt: 7, dt: 8, st: 9}[listKind];
  const sort = SORT[store.get('sort', 'ok')] ? store.get('sort', 'ok') : 'ok';
  const list = IDX.stocks.filter(s => s[col] === 'y').sort((a, b) => sort === 'lo' ? a[2] - b[2] : sort === 'hi' ? b[2] - a[2] : b[sc] - a[sc] || b[10] - a[10]);
  const afford = list.filter(s => s[2] + fee(s[2]) <= budget()).length;
  const fav = store.get('fav', []).map(c => IDX.stocks.find(s => s[0] === c)).filter(Boolean);
  const intro = {lt: '賺錢穩、年年配息、價格沒有太貴的股票。', dt: '量大、震幅夠、可以當天賣掉的股票。只代表「適合拿來當沖」，不代表明天會漲。', st: '照林恩如規則，六條都過、適合用零股放幾天到幾週的股票。'}[listKind];
  view.innerHTML = `
  ${fav.length ? `<section class="card"><h2>我的收藏</h2>${fav.map(s => row(s, listKind)).join('')}</section>` : ''}
  <section class="card"><h2>今天符合條件的股票</h2>
    <div class="seg">${Object.keys(KIND).map(k => `<button data-list="${k}" aria-pressed="${k === listKind}">${KIND[k]}</button>`).join('')}</div>
    <p class="muted">${intro}</p>
    <div class="bar"><span>共 <b>${list.length}</b> 檔${listKind === 'dt' ? '' : `，預算 ${fmt(budget(), 0)} 元至少買得起 1 股的有 <b>${afford}</b> 檔`}</span>
    <label>排序<select id="sort">${Object.entries(SORT).map(([k, t]) => `<option value="${k}" ${k === sort ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
    ${list.slice(0, listMax).map(s => row(s, listKind)).join('') || '<p>今天沒有符合的，沒有就不要硬買。</p>'}
    ${list.length > listMax ? '<button class="more" id="more">再看 15 檔</button>' : ''}</section>
  <section class="card"><h2>我的設定</h2>${settings()}<p class="muted">用來算買得起幾股、會賠多少。只存在這支手機或這台電腦裡。</p></section>`;
}
const settings = () => `<div class="set"><label>預算（元）<input id="budget" type="number" inputmode="numeric" min="0" step="500" value="${budget()}"></label>
  <label>券商最低手續費<select id="minfee">${[1, 20].map(n => `<option value="${n}" ${n === minFee() ? 'selected' : ''}>${n} 元</option>`).join('')}</select></label></div>`;

/* ── 個股頁 ── */
async function stock(code) {
  const s0 = IDX.stocks.find(s => s[0] === code);
  if (!s0) { view.innerHTML = `<section class="card"><p>找不到「${esc(code)}」。請用上面的搜尋框輸入代號或名稱。</p></section>`; return; }
  const k = code.slice(-2);
  if (!shards[k]) { view.innerHTML = '<p class="muted">載入中…</p>'; shards[k] = await getJSON(`data/${k}.json`); }
  if (location.hash.slice(1) !== code) return;
  cur = {code, ...shards[k][code]};
  document.title = `${cur.name} ${code}｜台股判斷小幫手`;
  render(); scrollTo(0, 0);
}
function render() {
  const s = cur, j = s.J[tab], fav = store.get('fav', []).includes(s.code);
  view.innerHTML = `
  <div class="top"><div><h1>${esc(s.name)}</h1><span class="muted">${s.code}　${s.market}${s.etf ? ' ETF' : ''}</span><br><button class="star" id="star" aria-pressed="${fav}">${fav ? '★ 已收藏' : '☆ 收藏'}</button></div>
    <div class="price"><b>${fmt(s.close)}</b><br>${chg(s.chg)}<br><span class="muted">${IDX.date.slice(5).replace('-', '/')} 收盤</span><br><a class="live" href="https://tw.stock.yahoo.com/quote/${s.code}" target="_blank" rel="noopener noreferrer">看盤中即時價</a></div></div>
  <div class="tabs" role="tablist">${Object.keys(KIND).map(k => `<button class="tab" role="tab" data-tab="${k}" aria-selected="${k === tab}"><span>${KIND[k]}</span>${pill(s.J[k].verdict)}</button>`).join('')}</div>
  <section class="card"><p class="verdict">${{yes: '✓', watch: '△', no: '✕'}[j.verdict]} ${esc(j.title)}${tab === 'dt' && j.verdict !== 'no' && budget() < s.close * 1000 ? '，但你的預算不夠' : ''}</p><p>${esc(j.why)}</p>
    ${money(s)}
    <ul class="ck">${j.checks.map(c => `<li><span class="m ${c[1] == null ? 'na' : c[1] ? 'ok' : 'bad'}" aria-label="${c[1] == null ? '沒資料' : c[1] ? '通過' : '沒過'}">${c[1] == null ? '–' : c[1] ? '✓' : '✕'}</span><div><b>${esc(c[0])}</b>${c[4] ? '<span class="key">必要</span>' : ''}<span class="val">${esc(c[2])}</span><small>${esc(c[3])}</small></div></li>`).join('')}</ul></section>
  <section class="card"><h2>趨勢圖</h2>
    <div class="seg">${Object.keys(MODES).map(k => `<button data-mode="${k}" aria-pressed="${k === mode}">${MODES[k][0]}</button>`).join('')}</div>
    <div id="tip" aria-live="off"></div><div id="chart"></div><div class="legend" id="legend"></div>
    <h3>這張圖在說什麼</h3><dl class="talk">${s.talk.map(t => `<dt>${esc(t[0])}</dt><dd>${esc(t[1])}</dd>`).join('')}</dl>
    <details><summary>看最近 10 天的數字</summary><table><tr><th>日期</th><th>開</th><th>高</th><th>低</th><th>收</th><th>張數</th></tr>${s.d.slice(-10).reverse().map(r => `<tr><td>${+r[0].slice(2, 4)}/${+r[0].slice(4)}</td>${r.slice(1, 5).map(x => `<td>${fmt(x)}</td>`).join('')}<td>${fmt(r[5], 0)}</td></tr>`).join('')}</table></details></section>
  <section class="card"><h2>歷年股息</h2>${divHtml(s)}</section>
  <section class="card"><h2>最近新聞與可能影響</h2><p class="muted">影響是用標題關鍵字推測的，不是事實，也可能猜錯。請點原文確認。</p>${newsHtml(s)}</section>`;
  draw();
}
function money(s) {
  const b = budget(), p = s.close;
  let n = Math.floor(b / p);
  while (n > 0 && n * p + fee(n * p) > b) n--;
  const cost = n * p + fee(n * p);
  const buy = n ? `預算 ${fmt(b, 0)} 元可以買 <b>${fmt(n, 0)} 股</b>，連手續費約 ${fmt(cost, 0)} 元。` : `預算 ${fmt(b, 0)} 元連 1 股都買不起（1 股 ${fmt(p)} 元）。`;
  if (tab === 'lt') return `<div class="money">${buy}</div>`;
  if (tab === 'dt') {
    const lot = p * 1000, pct = s.J.dt.cost_pct;
    return `<div class="money">當沖一定要買整張（1000 股），零股不能當沖。這檔一張約 <b>${fmt(lot, 0)} 元</b>，${b >= lot ? '你的預算夠買一張。' : `你的預算 ${fmt(b, 0)} 元不夠，所以<b>這檔你現在不能當沖</b>，只能看「零股短線」。`}
      <p>買賣一趟的手續費加稅約 ${fmt(pct, 3)}%，一張約 ${fmt(lot * pct / 100, 0)} 元，股價要漲超過這個才開始賺。</p></div>`;
  }
  if (!n) return `<div class="money">${buy}</div>`;
  const rows = s.stops.map(([a, x]) => { const back = n * x; return `<tr><td>${esc(a)}</td><td>${fmt(x)}</td><td>${fmt((x / p - 1) * 100, 1)}%</td><td>約 ${fmt(cost - (back - fee(back) - Math.floor(back * TAX(s.etf))), 0)} 元</td></tr>`; }).join('');
  return `<div class="money">${buy}<p>零股當天買的不能當天賣，至少要放到隔天。</p>${rows ? `<table><tr><th>跌到這裡就賣（停損）</th><th>價格</th><th>距離</th><th>會賠</th></tr>${rows}</table><p class="muted">會賠的金額已含手續費和稅。跳空大跌時可能賣得更低。</p>` : '<p>股價已跌破所有停損線，照規則不該買進。</p>'}</div>`;
}
function newsHtml(s) {
  const item = (n, link) => { const g = n.g, u = link && /^https?:\/\//.test(n.u) ? n.u : null;
    return `<li><small>${n.d.replace(/-/g, '/')}${link ? '' : '　官方重大訊息'}</small>${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(n.t)}</a>` : esc(n.t)}
    <div style="margin-top:4px"><span class="tag ${g[0]}">推測${g[0] === '看不出來' ? '：' : ''}${g[0]}</span>${esc(g[1])}</div>${g[2] ? `<small>對存股：${esc(g[2])}</small>` : ''}${g[3] ? `<small>推測依據：${esc(g[3])}</small>` : ''}</li>`; };
  const a = s.news.map(n => item(n, true)).concat(s.ann.map(n => item(n, false)));
  const more = `<p><a href="https://tw.stock.yahoo.com/quote/${s.code}/news" target="_blank" rel="noopener noreferrer">到 Yahoo 股市看 ${esc(s.name)} 的全部新聞</a></p>`;
  const none = s.newsOk ? '' : `<p>這檔還沒有收集到新聞。網站每天只抓成交最熱門、符合條件，以及 watchlist.txt 名單裡的股票；把 ${s.code} 加進 watchlist.txt，下次更新就會有。</p>`;
  return none + (a.length ? `<ul class="news">${a.join('')}</ul>` : '') + more;
}

/* ── 股息 ── */
function divHtml(s) {
  const up = s.up ? `<p class="money">即將${esc(s.up[2].includes('權') ? '除權' : '除息')}：<b>${s.up[0].replace(/-/g, '/')}</b>${s.up[1] ? `，每股現金 ${fmt(s.up[1], 3)} 元` : '，金額還沒公布'}。要在這天的前一個交易日收盤前買進才領得到。</p>` : '';
  if (!s.divs.length) return up + '<p>近 10 年沒有除權息紀錄。可能是沒有配息，或上市時間還不長。</p>';
  const now = +IDX.date.slice(0, 4), sum = {};
  s.divs.forEach(d => { if (d[2] !== '除權') sum[+d[0].slice(0, 4)] = (sum[+d[0].slice(0, 4)] || 0) + d[1]; });
  const first = Math.min(...s.divs.map(d => +d[0].slice(0, 4))), ys = []; for (let y = now; y >= first; y--) ys.push(y);
  const mx = Math.max(...Object.values(sum), 0);
  const last = s.divs.filter(d => d[4] != null), ok = last.filter(d => d[4] >= 0).length;
  const mixed = s.divs.some(d => d[2] === '權息合計');
  const cash = s.divs.filter(d => d[2] === '現金' && (new Date(IDX.date) - new Date(d[0])) / 864e5 < 365).reduce((a, d) => a + d[1], 0), n = Math.floor(budget() / s.close);
  const row = d => `<tr><td class="nw">${d[0].replace(/-/g, '/')}</td><td>${fmt(d[1], 3)}${d[2] === '現金' ? '' : `<br><small>${d[2]}</small>`}</td><td>${d[3] ? fmt(d[1] / d[3] * 100, 1) + '%' : '—'}</td><td>${d[2] !== '現金' || d[4] == null ? '—' : d[4] < 0 ? '還沒' : d[4] === 0 ? '當天' : `${fmt(d[4], 0)} 天`}</td></tr>`;
  const head = '<tr><th>除息日</th><th>每股</th><th>殖利率</th><th>填息</th></tr>';
  return `${up}<p>${mx ? `近 ${ys.length} 個年度有 ${ys.filter(y => sum[y]).length} 年發現金股息。` : `近 ${ys.length} 個年度都沒有發現金股息。`}${last.length ? `近三年除息 ${last.length} 次，${ok} 次有填息。` : ''}${n && cash ? `照近一年的配息，你的預算買 ${fmt(n, 0)} 股，一年約領 <b>${fmt(n * cash, 0)} 元</b>。` : ''}</p>
  <div class="yrs">${(mx ? ys : []).map(y => `<div><span>${y}</span><i style="width:${mx ? (sum[y] || 0) / mx * 100 : 0}%"></i><b>${sum[y] ? fmt(sum[y], 2) + ' 元' : '沒有'}</b></div>`).join('')}</div>
  <table>${head}${s.divs.slice(0, 6).map(row).join('')}</table>
  ${s.divs.length > 6 ? `<details><summary>看全部 ${s.divs.length} 次</summary><table>${head}${s.divs.slice(6).map(row).join('')}</table></details>` : ''}
  <p class="muted">年份照除息日算，今年是到目前為止。股票分割過的，已換算成現在的股數。「殖利率」只算這一次的配息。「填息」是除息後股價漲回除息前的價格，領到的股息才算真的賺到。「除權」是配股或現金增資，不算現金股息。填息天數是日曆天，半年以前的用每週收盤估算，會差幾天。${mixed ? '「權息合計」是官方公布的合計價值，沒有把現金分開列。' : ''}</p>`;
}

/* ── 當天走勢（富果即時行情，金鑰只存在這台裝置） ── */
let liveTimer = 0;
const API = 'https://api.fugle.tw/marketdata/v1.0/stock/intraday/';
function keyForm(msg) {
  return `${msg ? `<p><b>${esc(msg)}</b></p>` : ''}<p>當天走勢需要即時行情。證交所不開放網站直接使用，所以要用「富果」的免費金鑰，設定一次就好：</p>
  <ol><li>到 <a href="https://developer.fugle.tw/account/keys" target="_blank" rel="noopener noreferrer">富果開發者網站</a> 登入，申請「基本用戶」免費方案的行情金鑰。</li><li>把金鑰貼在下面，按儲存。</li></ol>
  <form id="keyf" class="keyf"><label class="sr" for="key">富果行情金鑰</label><input id="key" type="password" autocomplete="off" placeholder="貼上金鑰"><button class="more">儲存</button></form>
  <p class="muted">金鑰只存在這台裝置的瀏覽器，只會傳給富果，不會放到 GitHub。不想申請的話，可以直接 <a href="https://tw.stock.yahoo.com/quote/${cur.code}/technical-analysis" target="_blank" rel="noopener noreferrer">到 Yahoo 股市看</a>。</p>`;
}
async function live() {
  clearTimeout(liveTimer);
  const el = $('#chart'), key = store.get('fugle', ''), code = cur?.code;
  if (!el || mode !== 't') return;
  $('#legend').innerHTML = '';
  if (!key) { $('#tip').textContent = ''; el.innerHTML = keyForm(); return; }
  if (!el.querySelector('svg')) { $('#tip').textContent = '載入中…'; el.innerHTML = ''; }
  const get = async p => { const r = await fetch(API + p + code, {headers: {'X-API-KEY': key}}); if (!r.ok) throw Object.assign(new Error('fugle'), {status: r.status}); return r.json(); };
  const still = () => mode === 't' && cur?.code === code && document.contains(el);
  try {
    const [c, q] = await Promise.all([get('candles/'), get('quote/').catch(() => ({}))]);
    if (!still()) return;
    if (!c.data?.length) { $('#tip').textContent = ''; el.innerHTML = '<p>今天還沒有成交資料。開盤時間是早上 9:00 到下午 1:30。</p>'; }
    else drawDay(el, c, q);
    const t = new Date(Date.now() + 288e5), m = t.getUTCHours() * 60 + t.getUTCMinutes(), wd = t.getUTCDay();
    if (wd > 0 && wd < 6 && m >= 535 && m <= 815) liveTimer = setTimeout(() => still() && !document.hidden ? live() : 0, 30000);
  } catch (e) {
    if (!still()) return;
    $('#tip').textContent = '';
    if (e.status === 401 || e.status === 403) { store.set('fugle', ''); el.innerHTML = keyForm('這個金鑰不能用，請重新貼上。'); }
    else el.innerHTML = `<p>${e.status === 429 ? '查詢太頻繁，請等一分鐘再試。' : e.status === 404 ? '富果沒有這檔的當天資料。' : '連不上即時行情，請稍後再試。'}</p>`;
  }
}
function drawDay(el, c, q) {
  const W = Math.max(280, el.clientWidth), R = 50, PH = 230, VH = 50, H = PH + 10 + VH + 22, D = c.data, s = cur;
  const day = c.date || D[0].date.slice(0, 10), last = D[D.length - 1];
  const dt6 = day.slice(2).replace(/-/g, ''), before = s.d.filter(r => r[0] < dt6), prev = q.referencePrice ?? q.previousClose ?? before[before.length - 1]?.[4] ?? D[0].open;
  const min = r => { const [h, m] = r.date.slice(11, 16).split(':'); return h * 60 + +m - 540; }, x = m => 4 + Math.min(270, Math.max(0, m)) / 270 * (W - R - 8);
  let lo = Math.min(prev, ...D.map(r => r.low)), hi = Math.max(prev, ...D.map(r => r.high)); const pad = (hi - lo) * .06 || hi * .01; lo -= pad; hi += pad;
  const y = v => 6 + (hi - v) / (hi - lo) * (PH - 12), vm = Math.max(1, ...D.map(r => r.volume)), vb = PH + 10 + VH, col = last.close >= prev ? 'var(--up)' : 'var(--down)';
  const ln = f => D.map((r, i) => `${i ? 'L' : 'M'}${x(min(r)).toFixed(1)} ${y(f(r)).toFixed(1)}`).join('');
  const avg = D.every(r => r.average > 0);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${esc(s.name)}當天走勢圖"><style>#chart text{font-size:11.5px;fill:var(--muted)}</style>
  ${ticks(lo, hi).map(t => `<line x1="0" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/><text x="${W - R + 6}" y="${y(t) + 4}">${fmt(t)}</text>`).join('')}
  ${[0, 60, 120, 180, 240].map(m => `<text x="${m ? x(m) : 2}" y="${H - 5}" ${m ? 'text-anchor="middle"' : ''}>${9 + m / 60}:00</text>`).join('')}
  <line x1="0" x2="${W - R}" y1="${y(prev)}" y2="${y(prev)}" stroke="var(--muted)" stroke-dasharray="5 4"/>
  ${D.map((r, i) => `<rect x="${x(min(r)) - .6}" y="${vb - r.volume / vm * VH}" width="1.2" height="${r.volume / vm * VH}" fill="${r.close >= (i ? D[i - 1].close : prev) ? 'var(--up)' : 'var(--down)'}"/>`).join('')}
  ${avg ? `<path d="${ln(r => r.average)}" fill="none" stroke="var(--w20)" stroke-width="1.6"/>` : ''}<path d="${ln(r => r.close)}" fill="none" stroke="${col}" stroke-width="2"/>
  <line id="cx" y1="0" y2="${H - 22}" stroke="var(--muted)" visibility="hidden"/></svg>`;
  const pc = p => (p / prev - 1) * 100, tip = r => $('#tip').innerHTML = `${+day.slice(5, 7)}/${+day.slice(8, 10)} ${r.date.slice(11, 16)}　<b>${fmt(r.close)}</b>　${chg(pc(r.close))}　${fmt(r.volume, 0)} 張`;
  tip(last);
  const L = (c, t, d) => `<span><i style="border-color:${c};${d ? 'border-top-style:dashed;border-top-width:2px' : ''}"></i>${t}</span>`;
  $('#legend').innerHTML = L(col, '股價') + (avg ? L('var(--w20)', '當天均價') : '') + L('var(--muted)', `昨天收盤 ${fmt(prev)}`, 1) + '<span>開盤時間內每 30 秒更新</span>';
  const mv = e => { const b = el.getBoundingClientRect(), m = (e.clientX - b.left - 4) / (W - R - 8) * 270, r = D.reduce((a, r) => Math.abs(min(r) - m) < Math.abs(min(a) - m) ? r : a), k = $('#cx'); k.setAttribute('x1', x(min(r))); k.setAttribute('x2', x(min(r))); k.setAttribute('visibility', 'visible'); tip(r); };
  el.onpointermove = el.onpointerdown = mv;
  el.onpointerleave = () => { $('#cx')?.setAttribute('visibility', 'hidden'); tip(last); };
}

/* ── 圖 ── */
const ma = (a, n) => a.map((_, i) => i < n - 1 ? null : a.slice(i - n + 1, i + 1).reduce((x, y) => x + y, 0) / n);
const path = (a, x, y) => { let d = '', on = false; a.forEach((v, i) => { if (v == null) { on = false; return; } d += `${on ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; on = true; }); return d; };
function ticks(lo, hi) { const r = (hi - lo) / 4, m = 10 ** Math.floor(Math.log10(r)), st = [1, 2, 5, 10].map(k => k * m).find(k => k >= r), o = []; for (let t = Math.ceil(lo / st) * st; t <= hi; t += st) o.push(+t.toFixed(6)); return o; }
function draw() {
  const el = $('#chart'); if (!el || !cur) return;
  el.onpointermove = el.onpointerdown = el.onpointerleave = null;
  if (mode === 't') { el.innerHTML = ''; live(); return; }
  const s = cur, W = Math.max(280, el.clientWidth), R = 50, [title, daily, show] = MODES[mode], PH = 250, VH = daily ? 56 : 0, H = PH + (daily ? VH + 12 : 0) + 22;
  const all_wc = s.w[1], w20 = ma(all_wc, 20), w100 = ma(all_wc, 100), d0 = new Date(s.w[0] + 'T00:00:00Z');
  // 均線先用全部資料算好，再切出要看的那一段
  const off = Math.max(0, (daily ? s.d.length : all_wc.length) - show), wc = daily ? all_wc : all_wc.slice(off), D = daily ? s.d.slice(off) : s.d;
  const wkDate = i => new Date(+d0 + (i + off) * 6048e5), n = daily ? D.length : wc.length;
  const dd = r => new Date(Date.UTC(2000 + +r[0].slice(0, 2), +r[0].slice(2, 4) - 1, +r[0].slice(4)));
  const x = i => 4 + (i + .5) * (W - R - 4) / n, bw = Math.min(14, Math.max(1.5, (W - R - 4) / n - 1.5));
  // 日線圖上的週均線：用該日所屬那一週的值
  const wi = r => Math.floor((dd(r) - d0) / 6048e5);
  const A = daily ? D.map(r => w20[wi(r)] ?? null) : w20.slice(off), B = daily ? D.map(r => w100[wi(r)] ?? null) : w100.slice(off);
  let lo = Math.min(...(daily ? D.map(r => r[3]) : wc.filter(v => v != null))), hi = Math.max(...(daily ? D.map(r => r[2]) : wc));
  const all = [...A, ...B].filter(v => v != null); if (all.length) { lo = Math.min(lo, ...all); hi = Math.max(hi, ...all); }
  const pad = (hi - lo) * .05 || hi * .05; lo -= pad; hi += pad;
  const y = v => 6 + (hi - v) / (hi - lo) * (PH - 12);
  let g = ticks(lo, hi).map(t => `<line x1="0" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="var(--grid)"/><text x="${W - R + 6}" y="${y(t) + 4}">${fmt(t)}</text>`).join('');
  const byMonth = daily || show < 60;
  let last = -99, lastKey = null;
  for (let i = 0; i < n; i++) {
    const t = daily ? dd(D[i]) : wkDate(i), key = byMonth ? t.getUTCMonth() : t.getUTCFullYear();
    if (lastKey !== null && key !== lastKey && x(i) - last > 34 && x(i) < W - R - 14) { g += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle">${byMonth ? key + 1 + '月' : key}</text>`; last = x(i); }
    lastKey = key;
  }
  if (daily) {
    const vm = Math.max(1, ...D.map(r => r[5])), vb = PH + 10 + VH;
    D.forEach((r, i) => { const c = r[4] >= r[1] ? 'var(--up)' : 'var(--down)', t = y(Math.max(r[1], r[4])), h = Math.max(1, Math.abs(y(r[1]) - y(r[4]))), v = r[5] / vm * VH;
      g += `<line x1="${x(i)}" x2="${x(i)}" y1="${y(r[2])}" y2="${y(r[3])}" stroke="${c}"/><rect x="${x(i) - bw / 2}" y="${t}" width="${bw}" height="${h}" fill="${c}"/><rect x="${x(i) - bw / 2}" y="${vb - v}" width="${bw}" height="${v}" fill="${c}" opacity=".55"/>`; });
  } else g += `<path d="${path(wc, x, y)}" fill="none" stroke="var(--ink)" stroke-width="1.6"/>`;
  g += `<path d="${path(A, x, y)}" fill="none" stroke="var(--w20)" stroke-width="2"/><path d="${path(B, x, y)}" fill="none" stroke="var(--w100)" stroke-width="2"/>`;
  if (daily && s.line) { const sl = (s.line[3] - s.line[1]) / (s.line[2] - s.line[0]), p = Math.max(0, s.line[0] - off), hp = s.line[1] + sl * (p + off - s.line[0]), k = Math.max(p, s.line[2] - off); let e = n - 1; while (e > k && hp + sl * (e - p) < lo) e--;
    g += `<line x1="${x(p)}" y1="${y(hp)}" x2="${x(e)}" y2="${y(hp + sl * (e - p))}" stroke="var(--ink)" stroke-width="1.6" stroke-dasharray="5 4"/>`; }
  if (daily && s.lows) g += s.lows.map(i => i - off).filter(i => i >= 0).map(i => `<circle cx="${x(i)}" cy="${y(D[i][3]) + 7}" r="5" fill="none" stroke="var(--accent)" stroke-width="2"/>`).join('');
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img" aria-label="${esc(s.name)}${title}趨勢圖"><style>#chart text{font-size:11.5px;fill:var(--muted)}</style>${g}<line id="cx" y1="0" y2="${H - 22}" stroke="var(--muted)" visibility="hidden"/></svg>`;
  const L = (c, t, dash) => `<span><i style="border-color:${c};${dash ? 'border-top-style:dashed;border-top-width:2px' : ''}"></i>${t}</span>`;
  $('#legend').innerHTML = (daily ? `<span><b class="up">紅</b>漲 <b class="down">綠</b>跌</span>` : L('var(--ink)', '每週收盤')) + L('var(--w20)', '20 週均線') + (B.some(v => v != null) ? L('var(--w100)', '100 週均線') : '<span>上市未滿 100 週，沒有紫線</span>') + (daily && s.line ? L('var(--ink)', '高點連線', 1) : '') + (daily && s.lows && s.lows[1] >= off ? '<span><b style="color:var(--accent)">○</b> 最近兩個低點</span>' : '');
  const tip = i => {
    const t = daily ? dd(D[i]) : wkDate(i), day = `${daily ? '' : t.getUTCFullYear() + '/'}${t.getUTCMonth() + 1}/${t.getUTCDate()}`;
    $('#tip').textContent = (daily ? `${day}　收 ${fmt(D[i][4])}　高 ${fmt(D[i][2])}　低 ${fmt(D[i][3])}　${fmt(D[i][5], 0)} 張` : `${day} 那週　收 ${fmt(wc[i])}`) + (A[i] ? `　20 週線 ${fmt(A[i])}` : '');
  };
  tip(n - 1);
  const mv = e => { const b = el.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.floor((e.clientX - b.left - 4) / (W - R - 4) * n))), c = $('#cx'); c.setAttribute('x1', x(i)); c.setAttribute('x2', x(i)); c.setAttribute('visibility', 'visible'); tip(i); };
  el.onpointermove = el.onpointerdown = mv;
  el.onpointerleave = () => { $('#cx').setAttribute('visibility', 'hidden'); tip(n - 1); };
}

/* ── 事件 ── */
view.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.tab) { tab = b.dataset.tab; render(); view.querySelector(`[data-tab=${tab}]`).focus({preventScroll: true}); }
  else if (b.dataset.mode) { mode = b.dataset.mode; store.set('mode', mode); view.querySelectorAll('[data-mode]').forEach(x => x.setAttribute('aria-pressed', x.dataset.mode === mode)); draw(); }
  else if (b.dataset.list) { listKind = b.dataset.list; listMax = 15; home(); }
  else if (b.id === 'more') { listMax += 15; home(); }
  else if (b.id === 'star') { const f = store.get('fav', []); store.set('fav', f.includes(cur.code) ? f.filter(c => c !== cur.code) : [...f, cur.code]); render(); }
});
view.addEventListener('submit', e => {
  if (e.target.id !== 'keyf') return;
  e.preventDefault();
  const k = $('#key').value.trim(); if (k) { store.set('fugle', k); live(); }
});
view.addEventListener('change', e => {
  if (e.target.id === 'budget') store.set('budget', Number(e.target.value) || 0);
  if (e.target.id === 'minfee') store.set('minfee', Number(e.target.value));
  if (e.target.id === 'sort') { store.set('sort', e.target.value); listMax = 15; }
  if (!cur && e.target.id) { home(); view.querySelector('#' + e.target.id)?.focus({preventScroll: true}); }
});
let rw = innerWidth;
addEventListener('resize', () => { if (innerWidth !== rw) { rw = innerWidth; draw(); } });
function showDate() {
  $('#date').innerHTML = `資料到 ${IDX.date.slice(5).replace('-', '/')} 收盤${IDX.updated ? `<br>${esc(IDX.updated)} 更新` : ''}`;
}
// 打開網站或切回這個分頁時，自動檢查有沒有新資料
let checked = 0;
async function refresh() {
  if (!IDX || document.hidden || Date.now() - checked < 60000) return;
  checked = Date.now();
  try {
    const n = await getJSON('data/index.json');
    if (n.updated === IDX.updated && n.date === IDX.date) return;
    IDX = n; showDate();
    for (const k in shards) delete shards[k];
    const y = scrollY; await route(); scrollTo(0, y);
  } catch { /* 沒網路就先用原本的 */ }
}
document.addEventListener('visibilitychange', refresh);
addEventListener('focus', refresh);
setInterval(refresh, 300000);
async function route() {
  try {
    if (!IDX) { IDX = await getJSON('data/index.json'); checked = Date.now(); showDate(); }
    const c = decodeURIComponent(location.hash.slice(1)).toUpperCase();
    if (c) await stock(c); else home();
  } catch (e) { view.innerHTML = '<section class="card"><p>資料載入失敗。請檢查網路後重新整理；如果網站剛建立，請等第一次更新跑完。</p></section>'; console.error(e); }
}
addEventListener('hashchange', route);
route();
