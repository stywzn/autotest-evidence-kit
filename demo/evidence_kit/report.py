"""证据目录 → 多级静态 HTML 报告。报告完全由代码从 run.json / manifest.json 生成，不经过 AI。

    python -m evidence_kit.report out/regression -o site                       # 一轮
    python -m evidence_kit.report out/smoke out/regression -o site             # 多轮，多一层入口
    python -m evidence_kit.report out/regression -o site --reviews reviews/    # 带上已存档的人工审核

页面分工：
  总览   每条用例一行：运行结果 + 人工审核状态。只回答「哪些跑过了、哪些审过了」。
  用例   原始用例原文 ↔ 翻译出的步骤；每个监测点「预期 / 判定 / 实际 + 人工审核」与截图并排；
         点图放大（← → 切换，Y 通过，N 不通过，Esc 关闭）；代码行、哈希等追溯信息默认折叠。

人工审核和报告分开存：审核记录按「用例 + 监测点 + 截图 sha256」保存。
静态报告里先存在浏览器本地，「导出审核记录」得到 reviews.json，下次生成报告用 --reviews 带进来；
截图哈希对不上的旧审核自动显示「需重审」。接入平台时，把导出换成调用平台接口即可。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import zipfile
from pathlib import Path

E = html.escape
RUN_KIND = {"通过": "pass", "失败": "fail", "出错": "fail", "证据不完整": "warn", "未执行": "skip"}

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--line:#e4e7eb;--text:#1f2329;--muted:#6b7380;--soft:#f1f3f5;
--pass:#15803d;--pass-bg:#e7f5ec;--fail:#c42b2b;--fail-bg:#fcebeb;--warn:#a15c07;--warn-bg:#fdf2df;
--skip:#6b7380;--skip-bg:#eef0f2;--accent:#2457d6;--hl:#fff8d6}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--line:#2b3039;--text:#e6e8eb;--muted:#99a2ad;
--soft:#21252c;--pass:#4ade80;--pass-bg:#14301f;--fail:#f87171;--fail-bg:#3a1818;--warn:#fbbf24;--warn-bg:#382a10;
--skip:#a1a9b4;--skip-bg:#252a31;--accent:#7aa5ff;--hl:#3a3413}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.65 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
button{font:inherit}
.top{position:sticky;top:0;z-index:20;background:var(--card);border-bottom:1px solid var(--line)}
.top .in{max-width:1240px;margin:0 auto;padding:10px 16px;display:flex;gap:10px 16px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.crumb{display:flex;gap:6px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:13px;min-width:0}
.crumb b{color:var(--text)}
.actions{display:flex;gap:6px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);background:var(--card);color:var(--text);
border-radius:6px;padding:4px 12px;font-size:13px;cursor:pointer;white-space:nowrap;line-height:22px}
.btn:hover{background:var(--soft);text-decoration:none}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn[aria-disabled=true]{opacity:.35;pointer-events:none}
.wrap{max-width:1240px;margin:0 auto;padding:22px 16px 64px}
h1{font-size:24px;line-height:1.35;margin:0 0 6px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
h1 .id{font-family:Consolas,monospace;color:var(--muted)}
h2{font-size:17px;margin:30px 0 12px}
h3{font-size:12.5px;color:var(--muted);margin:14px 0 6px;font-weight:600}
.meta{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:2px 18px}
.muted{color:var(--muted);font-size:13px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:0 9px;border-radius:999px;font-size:12px;line-height:22px;font-weight:600;white-space:nowrap}
.chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.chip.pass{color:var(--pass);background:var(--pass-bg)} .chip.fail{color:var(--fail);background:var(--fail-bg)}
.chip.warn{color:var(--warn);background:var(--warn-bg)} .chip.skip{color:var(--skip);background:var(--skip-bg)}
.pair{display:inline-flex;gap:6px;align-items:center;flex-wrap:wrap} .pair .lab{font-size:12px;color:var(--muted);font-weight:400}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.card>h2:first-child{margin-top:0}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:18px}
.callout{border-radius:10px;padding:12px 16px;margin:14px 0 0;font-size:13px}
.callout.fail{background:var(--fail-bg)} .callout.warn{background:var(--warn-bg)}
.callout pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;font:12px/1.55 Consolas,monospace}
.orig pre{margin:0;white-space:pre-wrap;font:inherit;background:var(--soft);border-radius:6px;padding:8px 12px}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 6px;font-size:13px}
.flow b{font-size:15px} .flow .arrow{color:var(--muted)}
ol.map{margin:4px 0 0;padding-left:20px} ol.map li{margin:6px 0} ol.map ul{margin:2px 0 0;padding-left:16px;color:var(--muted);font-size:13px}
ol.map a{color:inherit}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:24px;line-height:1.2} .tile span{color:var(--muted);font-size:12.5px}
.tile.pass b{color:var(--pass)} .tile.fail b{color:var(--fail)} .tile.warn b{color:var(--warn)}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}
.toolbar input{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:4px 10px;min-width:220px}
.seg{display:inline-flex} .seg button{border:1px solid var(--line);background:var(--card);color:var(--text);padding:4px 12px;cursor:pointer;font-size:13px;margin-left:-1px}
.seg button:first-child{border-radius:6px 0 0 6px;margin-left:0} .seg button:last-child{border-radius:0 6px 6px 0}
.seg button.on{background:var(--text);color:var(--card);border-color:var(--text)}
.tablewrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line);padding:10px 14px;text-align:left;vertical-align:middle}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft);white-space:nowrap}
tbody tr:last-child td{border-bottom:0} tbody tr:hover{background:var(--soft)}
tr{scroll-margin-top:70px} tr:target{background:var(--hl)!important}
td.id a{font:600 13px Consolas,monospace;white-space:nowrap}
td .sub{font-size:12px;color:var(--muted);margin-top:2px}
.empty{padding:28px;text-align:center;color:var(--muted)}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:14px 0;overflow:hidden}
.stephead{display:flex;gap:12px;align-items:center;padding:12px 16px;background:var(--soft);border-bottom:1px solid var(--line)}
.stephead .num{flex:0 0 auto;width:26px;height:26px;border-radius:50%;background:var(--text);color:var(--card);display:grid;place-items:center;font-weight:700;font-size:13px}
.stephead .lab{font-size:12px;color:var(--muted)} .stephead .act{font-size:15px;font-weight:600}
.cp{display:grid;grid-template-columns:minmax(280px,1fr) minmax(0,1.55fr);gap:20px;padding:16px;border-top:1px solid var(--line);scroll-margin-top:70px}
.cp:first-of-type{border-top:0} .cp:target{background:var(--hl)}
.cphead{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:2px}
.cpid{font:700 15px Consolas,monospace}
.expect{font-size:15px;font-weight:600;margin:4px 0 10px}
dl.ra{margin:0;display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:13.5px}
dl.ra dt{color:var(--muted)} dl.ra dd{margin:0;word-break:break-all} dl.ra dd.bad{color:var(--fail);font-weight:600}
.review{margin-top:14px;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:var(--soft)}
.rvtop{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px}
.rvtop .lab{font-size:12.5px;font-weight:600}
.rvbtns{display:flex;gap:6px;flex-wrap:wrap}
.rvb{border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:3px 12px;cursor:pointer;font-size:13px}
.rvb.ok.on{background:var(--pass);border-color:var(--pass);color:#fff} .rvb.ng.on{background:var(--fail);border-color:var(--fail);color:#fff}
.rvb.undo{color:var(--muted)}
.rvreason{margin-top:8px} .rvreason textarea{width:100%;font:inherit;font-size:13px;border:1px solid var(--line);border-radius:6px;padding:6px 8px;background:var(--card);color:var(--text);resize:vertical}
.rvreason textarea.need{border-color:var(--fail)} .rvreason div{margin-top:6px;display:flex;gap:6px}
.rvmeta{font-size:12px;color:var(--muted);margin-top:6px} .rvmeta .reason{color:var(--text);margin-top:2px}
details.trace{margin-top:10px;font-size:12px;color:var(--muted)} details.trace summary{cursor:pointer}
details.trace dl{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;margin:6px 0 0} details.trace dd{margin:0;word-break:break-all}
code{font:12px Consolas,monospace}
.shot{margin:0} .shot button{display:block;width:100%;padding:0;border:1px solid var(--line);border-radius:8px;overflow:hidden;cursor:zoom-in;background:var(--soft)}
.shot img{display:block;width:100%;height:auto}
.noshot{display:grid;place-items:center;min-height:160px;border:1px dashed var(--line);border-radius:8px;color:var(--muted);text-align:center;padding:16px;font-size:13px}
details.code{margin-top:26px} details.code summary{cursor:pointer;font-weight:600}
.src{margin:10px 0 0;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 0;overflow-x:auto;font:12.5px/1.6 Consolas,monospace}
.src div{white-space:pre;padding-right:14px} .src .ln{display:inline-block;width:48px;text-align:right;color:var(--muted);padding-right:12px;user-select:none}
.src div.mark{background:var(--hl)} .src i{font-style:normal;color:var(--accent);margin-left:12px}
.bottomnav{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:30px}
.lb{position:fixed;inset:0;z-index:50;background:rgba(12,14,18,.9);display:grid;grid-template-rows:auto minmax(0,1fr);padding:12px}
.lb[hidden]{display:none}
.lb .bar{display:flex;justify-content:space-between;align-items:center;color:#fff;gap:8px;padding:0 4px 10px;flex-wrap:wrap}
.lb .bar .btn{background:#2a2f38;border-color:#3a404b;color:#fff}
.lb .keys{font-size:12px;color:#b6bcc6}
.lb .body{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:14px;min-height:0}
.lb .pic{min-height:0;display:grid;place-items:center} .lb .pic img{max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#fff}
.lb aside{background:var(--card);color:var(--text);border-radius:10px;padding:14px 16px;overflow:auto}
@media (max-width:900px){.grid2{grid-template-columns:1fr}.cp{grid-template-columns:1fr}
.lb .body{grid-template-columns:1fr;grid-template-rows:minmax(0,1fr) auto}.lb aside{max-height:45vh}}
"""

# 三种页面共用：审核记录的读写、状态计算、导出
REVIEW_JS = r"""
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const EK = {
  key: (c, cp, sha) => `ek-review:${c}:${cp}:${sha}`,
  read(k) { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } },
  write(k, v) { try { v ? localStorage.setItem(k, JSON.stringify(v)) : localStorage.removeItem(k); } catch (e) {} },
  locals() {
    const out = [];
    try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i);
      if (k && k.startsWith('ek-review:')) { const v = EK.read(k); if (v) out.push(v); } } } catch (e) {}
    return out;
  },
  // 一个监测点的审核：本机记录优先；其次是哈希一致的存档记录；哈希对不上的存档记录 → 需重审
  point(cid, p) {
    const l = EK.read(EK.key(cid, p.cp, p.sha));
    if (l) return {...l, src: 'local'};
    if (p.review && p.review.state === 'valid') return {...p.review, src: 'file'};
    if (p.review && p.review.state === 'stale') return {verdict: '需重审', src: 'stale', old: p.review};
    return null;
  },
  // 一条用例的审核：所有监测点都通过才算通过；没截图的监测点（未执行）没法审，用例就审不完
  caseState(c) {
    const total = c.points.length + c.unrun;
    if (!c.points.length) return {label: '无截图可审', k: 'skip', note: '用例没跑到任何监测点'};
    const vs = c.points.map(p => (EK.point(c.id, p) || {}).verdict);
    const pass = vs.filter(v => v === '通过').length, fail = vs.filter(v => v === '不通过').length;
    const stale = vs.filter(v => v === '需重审').length;
    if (fail) return {label: '审核不通过', k: 'fail', note: `${fail} 个监测点需返工`};
    if (pass === total) return {label: '审核通过', k: 'pass'};
    if (stale) return {label: '需重审', k: 'warn', note: `${stale} 个监测点的截图变了`};
    if (pass) return {label: `审核中 ${pass}/${total}`, k: 'warn', note: c.unrun ? `${c.unrun} 个未执行，无法审核` : ''};
    return {label: '未审核', k: 'skip', note: c.unrun ? `${c.unrun} 个未执行，无法审核` : ''};
  },
  chip: s => `<span class="chip ${s.k}">${esc(s.label)}</span>`,
  reviewer() {
    let n = null; try { n = localStorage.getItem('ek-reviewer'); } catch (e) {}
    if (!n) { n = (prompt('审核人姓名（只问一次，保存在本机浏览器）') || '').trim() || '未署名';
      try { localStorage.setItem('ek-reviewer', n); } catch (e) {} }
    return n;
  },
  record(cid, p, verdict, reason) {
    const k = EK.key(cid, p.cp, p.sha);
    if (!verdict) return EK.write(k, null);
    EK.write(k, {case: cid, cp: p.cp, sha256: p.sha, verdict, reason: reason || '', reviewer: EK.reviewer(),
                 time: new Date().toLocaleString('zh-CN', {hour12: false}), exported: false});
  },
  pending: () => EK.locals().filter(r => !r.exported).length,
  exportFile() {
    const merged = new Map();
    [...(DATA.archive || []), ...EK.locals()].forEach(r => merged.set(`${r.case}:${r.cp}:${r.sha256}`, r));
    const reviews = [...merged.values()].map(({exported, src, ...r}) => r);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify({reviews}, null, 2)], {type: 'application/json'}));
    a.download = 'reviews.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    EK.locals().forEach(r => EK.write(EK.key(r.case, r.cp, r.sha256), {...r, exported: true}));
    window.dispatchEvent(new Event('ek-change'));
  },
  bindExport() {
    const sync = () => document.querySelectorAll('.exportbtn').forEach(b => {
      const n = EK.pending(); b.textContent = n ? `导出审核记录（${n} 条未导出）` : '导出审核记录';
      b.classList.toggle('primary', n > 0); });
    document.querySelectorAll('.exportbtn').forEach(b => b.onclick = () => EK.exportFile());
    window.addEventListener('ek-change', sync); window.addEventListener('storage', sync); sync();
  },
};
"""

INDEX_JS = r"""
const rows = [...document.querySelectorAll('tbody tr[data-id]')];
let mode = 'all', q = '';
function render() {
  const n = {pass: 0, fail: 0, todo: 0};
  DATA.cases.forEach(c => {
    const s = EK.caseState(c), tr = document.querySelector(`tr[data-id="${c.id}"]`);
    tr.querySelector('.rv').innerHTML = EK.chip(s) + (s.note ? `<div class="sub">${esc(s.note)}</div>` : '');
    tr.dataset.rv = s.k; n[s.k === 'pass' ? 'pass' : s.k === 'fail' ? 'fail' : 'todo']++;
  });
  document.getElementById('t-rv-pass').textContent = n.pass;
  document.getElementById('t-rv-fail').textContent = n.fail;
  document.getElementById('t-rv-todo').textContent = n.todo;
  apply();
}
function apply() {
  let shown = 0;
  rows.forEach(tr => {
    const hit = mode === 'all' || (mode === 'runbad' && tr.dataset.run !== 'pass') ||
      (mode === 'todo' && tr.dataset.rv !== 'pass' && tr.dataset.rv !== 'fail') || (mode === 'rvbad' && tr.dataset.rv === 'fail');
    tr.hidden = !hit || (q && !tr.textContent.toLowerCase().includes(q));
    if (!tr.hidden) shown++;
  });
  document.getElementById('empty').hidden = shown > 0;
}
document.querySelectorAll('.seg button').forEach(b => b.onclick = () => {
  mode = b.dataset.f; document.querySelectorAll('.seg button').forEach(x => x.classList.toggle('on', x === b)); apply();
});
document.getElementById('q').oninput = e => { q = e.target.value.trim().toLowerCase(); apply(); };
window.addEventListener('storage', render); window.addEventListener('ek-change', render);
EK.bindExport(); render();
"""

HOME_JS = r"""
function render() {
  DATA.runs.forEach(run => {
    const st = run.cases.map(c => EK.caseState(c).k);
    const ok = st.filter(k => k === 'pass').length, bad = st.filter(k => k === 'fail').length;
    document.querySelector(`tr[data-run="${run.dir}"] .rv`).innerHTML =
      `审核通过 <b>${ok}</b> / ${st.length}` + (bad ? `　<span class="chip fail">不通过 ${bad}</span>` : '');
  });
}
window.addEventListener('storage', render); window.addEventListener('ek-change', render);
EK.bindExport(); render();
"""

CASE_JS = r"""
const C = DATA.case, pts = Object.fromEntries(C.points.map(p => [p.cp, p]));
const shots = DATA.shots, lb = document.getElementById('lb');
let cur = -1;
const verdictChip = r => !r ? '<span class="chip skip">未审核</span>'
  : r.verdict === '通过' ? '<span class="chip pass">通过</span>'
  : r.verdict === '不通过' ? '<span class="chip fail">不通过</span>' : '<span class="chip warn">需重审</span>';
function metaText(r) {
  if (!r) return '';
  if (r.src === 'stale') return `原审核「${esc(r.old.verdict)}」（${esc(r.old.reviewer)} · ${esc(r.old.time)}）针对的是旧截图，需重审`;
  const where = r.src === 'file' ? '已存档' : (r.exported ? '已导出' : '<b>本机，未导出</b>');
  return `${esc(r.reviewer)} · ${esc(r.time)} · ${where}` + (r.reason ? `<div class="reason">原因：${esc(r.reason)}</div>` : '');
}
function render() {
  document.querySelectorAll('.review').forEach(box => {
    const p = pts[box.dataset.cp], r = EK.point(C.id, p);
    box.querySelector('.rvstate').innerHTML = verdictChip(r);
    box.querySelector('.ok').classList.toggle('on', !!r && r.verdict === '通过');
    box.querySelector('.ng').classList.toggle('on', !!r && r.verdict === '不通过');
    box.querySelector('.undo').hidden = !(r && r.src === 'local');
    box.querySelector('.rvmeta').innerHTML = metaText(r);
  });
  const s = EK.caseState(C);
  document.getElementById('rvsum').innerHTML = EK.chip(s) + (s.note ? ` <span class="muted">${esc(s.note)}</span>` : '');
  if (!lb.hidden) fillAside();
}
document.querySelectorAll('.review').forEach(box => {
  const p = pts[box.dataset.cp], reason = box.querySelector('.rvreason'), ta = reason.querySelector('textarea');
  box.querySelector('.ok').onclick = () => { reason.hidden = true; EK.record(C.id, p, '通过'); window.dispatchEvent(new Event('ek-change')); };
  box.querySelector('.ng').onclick = () => { reason.hidden = false; ta.focus(); };
  box.querySelector('.undo').onclick = () => { EK.record(C.id, p, null); window.dispatchEvent(new Event('ek-change')); };
  box.querySelector('.rvcancel').onclick = () => { reason.hidden = true; ta.classList.remove('need'); };
  box.querySelector('.rvsave').onclick = () => {
    const t = ta.value.trim();
    if (!t) { ta.classList.add('need'); ta.focus(); return; }
    EK.record(C.id, p, '不通过', t); ta.value = ''; ta.classList.remove('need'); reason.hidden = true;
    window.dispatchEvent(new Event('ek-change'));
  };
});
function fillAside() {
  const s = shots[cur], p = pts[s.cp], r = EK.point(C.id, p);
  lb.querySelector('.pos').textContent = `监测点 ${s.cp}　·　第 ${cur + 1} / ${shots.length} 张`;
  lb.querySelector('aside').innerHTML =
    `<div class="cphead"><span class="cpid">${esc(s.cp)}</span><span class="pair"><span class="lab">运行</span>` +
    `<span class="chip ${s.kind}">${esc(s.status)}</span></span></div>` +
    `<h3>第 ${s.step} 步 · 操作</h3><div>${esc(s.action)}</div><h3>预期</h3><div class="expect">${esc(s.expect)}</div>` +
    `<dl class="ra"><dt>判定</dt><dd>${esc(s.rule)}</dd><dt>实际</dt><dd class="${s.kind === 'fail' ? 'bad' : ''}">${esc(s.actual)}</dd></dl>` +
    `<div class="review"><div class="rvtop"><span class="lab">人工审核</span>${verdictChip(r)}</div>` +
    `<div class="rvbtns"><button class="rvb ok ${r && r.verdict === '通过' ? 'on' : ''}" data-lb="ok">✓ 通过（Y）</button>` +
    `<button class="rvb ng ${r && r.verdict === '不通过' ? 'on' : ''}" data-lb="ng">✗ 不通过（N）</button></div>` +
    `<div class="rvmeta">${metaText(r)}</div></div>`;
  lb.querySelector('[data-lb=ok]').onclick = () => verdict('通过');
  lb.querySelector('[data-lb=ng]').onclick = () => verdict('不通过');
}
function verdict(v) {
  const p = pts[shots[cur].cp];
  if (v === '不通过') { const t = (prompt('不通过的原因（必填），例如：框错了元素 / 预期写错 / 判定不该只看「可见」') || '').trim(); if (!t) return;
    EK.record(C.id, p, v, t); } else EK.record(C.id, p, v);
  window.dispatchEvent(new Event('ek-change'));
}
function showShot(i) {
  if (!shots.length) return;
  cur = (i + shots.length) % shots.length;
  lb.querySelector('.pic').innerHTML = `<img src="${shots[cur].src}" alt="监测点 ${esc(shots[cur].cp)} 截图">`;
  lb.hidden = false; fillAside();
  history.replaceState(null, '', '#cp-' + shots[cur].cp);
}
function hideShot() { lb.hidden = true; document.getElementById('cp-' + shots[cur].cp)?.scrollIntoView({block: 'center'}); }
document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => showShot(+b.dataset.shot));
lb.querySelector('.prev').onclick = () => showShot(cur - 1);
lb.querySelector('.next').onclick = () => showShot(cur + 1);
lb.querySelector('.close').onclick = hideShot;
lb.addEventListener('click', e => { if (e.target === lb || e.target.classList.contains('pic')) hideShot(); });
document.addEventListener('keydown', e => {
  if ((e.target instanceof Element && e.target.closest('input,textarea')) || e.ctrlKey || e.metaKey || e.altKey) return;
  if (!lb.hidden) {
    if (e.key === 'ArrowLeft') showShot(cur - 1); else if (e.key === 'ArrowRight') showShot(cur + 1);
    else if (e.key === 'Escape') hideShot(); else if (e.key === 'y' || e.key === 'Y') verdict('通过');
    else if (e.key === 'n' || e.key === 'N') verdict('不通过');
  }
});
window.addEventListener('storage', render); window.addEventListener('ek-change', render);
EK.bindExport(); render();
"""


# ---------------- 数据 ----------------

def load_run(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    for case in run["cases"]:
        m = run_dir / _safe(case["id"]) / "manifest.json"
        case.update(json.loads(m.read_text(encoding="utf-8")) if m.exists() else {"records": []})
    return run


def load_reviews(paths: list[Path]) -> list[dict]:
    reviews = []
    for p in paths:
        for f in (sorted(p.glob("*.json")) if p.is_dir() else [p]):
            reviews += json.loads(f.read_text(encoding="utf-8")).get("reviews", [])
    return reviews


def match_review(reviews: list[dict], case: str, cp: str, sha: str) -> dict | None:
    """哈希一致 → valid（审核结论有效）；只有旧哈希的记录 → stale（证据变了，需重审）；都没有 → None。"""
    mine = [r for r in reviews if r.get("case") == case and r.get("cp") == cp]
    same = [r for r in mine if r.get("sha256") == sha]
    if same:
        return {**max(same, key=lambda r: r.get("time", "")), "state": "valid"}
    if mine:
        return {**max(mine, key=lambda r: r.get("time", "")), "state": "stale"}
    return None


def review_data(case: dict, reviews: list[dict]) -> dict:
    """给页面脚本用的审核数据：有截图的监测点（可审）+ 未执行的个数。"""
    points = [{"cp": r["cp"], "sha": r["sha256"], "review": match_review(reviews, case["id"], r["cp"], r["sha256"])}
              for r in case.get("records", []) if r.get("file")]
    unrun = sum(1 for r in case.get("records", []) if not r.get("file"))
    return {"id": case["id"], "points": points, "unrun": unrun}


# ---------------- 页面骨架 ----------------

def page(title: str, crumb: str, actions: str, body: str, data: dict, js: str) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>{E(title)}</title>'
            f"<style>{CSS}</style></head><body>"
            f'<header class="top"><div class="in"><nav class="crumb">{crumb}</nav>'
            f'<div class="actions">{actions}</div></div></header>'
            f'<main class="wrap">{body}</main>'
            f"<script>const DATA = {payload};</script><script>{REVIEW_JS}{js}</script></body></html>")


def run_chip(outcome: str) -> str:
    return f'<span class="chip {RUN_KIND.get(outcome, "skip")}">{E(outcome)}</span>'


EXPORT_BTN = '<button class="btn exportbtn" title="把本机浏览器里的审核结果导出成 reviews.json">导出审核记录</button>'


# ---------------- 用例页 ----------------

def case_page(run, case, index, prev_c, next_c, home, reviews) -> str:
    cid = case["id"]
    records = case.get("records", [])
    code = case.get("code", {})
    refs = {k: f"{code.get('file', '')}:{v}" for k, v in code.get("refs", {}).items()}
    img = f"../img/{_safe(cid)}/"
    shots, shot_at = [], {}
    for r in records:
        if r.get("file"):
            shot_at[r["cp"]] = len(shots)
            shots.append({"src": img + r["file"], "cp": r["cp"], "step": r["step"], "action": r["action"],
                          "expect": r["expect"], "rule": r.get("rule", ""), "actual": r.get("actual", ""),
                          "status": r["status"], "kind": RUN_KIND.get(r["status"], "skip")})

    back = f"../index.html#{_safe(cid)}"
    prev_href = f"{_safe(prev_c['id'])}.html" if prev_c else None
    next_href = f"{_safe(next_c['id'])}.html" if next_c else None
    crumb = (_home_crumb(home, "../../") + f'<a href="{back}">{E(run["title"])}</a><span>›</span><b>{E(cid)}</b>')
    nav = _nav(prev_c, next_c, back, prev_href, next_href)

    # 原文 ↔ 翻译
    orig = case.get("original") or {}
    orig_html = "".join(f"<h3>{E(k)}</h3><pre>{E(str(v).strip())}</pre>" for k, v in orig.items()) \
        or '<p class="muted">形式化用例里没有附原文。</p>'
    orig_steps = len([s for s in str(orig.get("操作步骤", "")).splitlines() if s.strip()])
    steps = _group_steps(records)
    n_cp = len(case.get("checkpoints", {}))
    pre = "".join(f"<li>{E(p)}</li>" for p in case.get("preconditions", [])) or "<li>无</li>"
    mapping = "".join(
        f'<li>{E(s["action"])}<ul>' + "".join(
            f'<li><a href="#cp-{E(r["cp"])}"><code>{E(r["cp"])}</code> {E(r["expect"])}</a></li>' for r in s["records"])
        + "</ul></li>" for s in steps)
    trans = (f'<div class="card"><h2>翻译成的执行步骤</h2>'
             f'<div class="flow">原文 <b>{orig_steps or "—"}</b> 步<span class="arrow">→</span>'
             f'<b>{len(steps)}</b> 步、<b>{n_cp}</b> 个监测点（每个监测点一次检查、一张截图）</div>'
             f'<h3>前提条件（每条由一个 fixture 自动建立并确认）</h3><ul style="margin:0;padding-left:20px">{pre}</ul>'
             f'<h3>步骤与监测点</h3><ol class="map">{mapping}</ol></div>')

    # 步骤与证据
    blocks = []
    for s in steps:
        items = []
        for r in s["records"]:
            k = RUN_KIND.get(r["status"], "skip")
            ra = (f'<dl class="ra"><dt>判定</dt><dd>{E(r.get("rule") or "—")}</dd>'
                  f'<dt>实际</dt><dd class="{"bad" if k == "fail" else ""}">{E(r.get("actual") or "—")}</dd></dl>')
            if r.get("file"):
                review = (f'<div class="review" data-cp="{E(r["cp"])}"><div class="rvtop"><span class="lab">人工审核</span>'
                          f'<span class="rvstate"></span></div><div class="rvbtns">'
                          f'<button class="rvb ok">✓ 通过</button><button class="rvb ng">✗ 不通过</button>'
                          f'<button class="rvb undo" hidden>撤销本机审核</button></div>'
                          f'<div class="rvreason" hidden><textarea rows="2" placeholder="不通过的原因（必填），例如：框错了元素 / 预期写错 / 判定不该只看「可见」"></textarea>'
                          f'<div><button class="btn primary rvsave">保存</button><button class="btn rvcancel">取消</button></div></div>'
                          f'<div class="rvmeta"></div></div>')
                trace = (f'<details class="trace"><summary>追溯信息</summary><dl>'
                         f'<dt>代码</dt><dd><code>{E(refs.get(r["cp"], "—"))}</code></dd>'
                         f'<dt>截图</dt><dd>{E(r["file"])}</dd><dt>sha256</dt><dd><code>{E(r["sha256"])}</code></dd>'
                         f'<dt>标注</dt><dd>{E(r.get("highlight") or "—")}</dd></dl></details>')
                pic = (f'<figure class="shot"><button data-shot="{shot_at[r["cp"]]}" title="点击放大">'
                       f'<img loading="lazy" src="{img}{E(r["file"])}" alt="监测点 {E(r["cp"])} 截图"></button></figure>')
            else:
                review = '<p class="muted" style="margin-top:12px">没有截图，无法审核。</p>'
                trace = ""
                pic = '<div class="noshot">未执行<br>前面的监测点已经失败，这一步没有跑到</div>'
            items.append(
                f'<article class="cp" id="cp-{E(r["cp"])}"><div>'
                f'<div class="cphead"><span class="cpid">{E(r["cp"])}</span>'
                f'<span class="pair"><span class="lab">运行</span>{run_chip(r["status"])}</span></div>'
                f'<div class="expect">{E(r["expect"])}</div>{ra}{review}{trace}</div>{pic}</article>')
        blocks.append(f'<section class="step"><div class="stephead"><span class="num">{s["step"]}</span>'
                      f'<div><div class="lab">第 {s["step"]} 步 · 操作</div><div class="act">{E(s["action"])}</div></div>'
                      f'</div>{"".join(items)}</section>')

    callouts = ""
    if case.get("error"):
        callouts += f'<div class="callout fail"><b>运行失败信息</b><pre>{E(case["error"])}</pre></div>'
    if case.get("problems"):
        callouts += ('<div class="callout warn"><b>证据问题</b><ul>'
                     + "".join(f"<li>{E(p)}</li>" for p in case["problems"]) + "</ul></div>")

    env = run.get("env", {})
    body = (f'<div class="muted">{E(run["title"])} · 第 {index + 1} / {len(run["cases"])} 条</div>'
            f'<h1><span class="id">{E(cid)}</span>{E(case.get("title", ""))}</h1>'
            f'<div class="meta" style="margin-bottom:6px"><span class="pair"><span class="lab">运行结果</span>{run_chip(case["outcome"])}</span>'
            f'<span class="pair"><span class="lab">人工审核</span><span id="rvsum"></span></span></div>'
            f'<div class="meta"><span>被测版本 {E(str(env.get("被测版本", "—")))}</span>'
            f'<span>耗时 {case.get("duration", 0):.1f}s</span></div>{callouts}'
            f'<div class="grid2"><div class="card orig"><h2>原始用例（原文）</h2>{orig_html}</div>{trans}</div>'
            f'<h2>步骤与证据</h2>{"".join(blocks)}{_source_block(code)}'
            f'<div class="bottomnav">{nav}</div>'
            '<div class="lb" id="lb" hidden><div class="bar"><span class="pos"></span>'
            '<span class="keys">← → 切换　Y 通过　N 不通过　Esc 关闭</span><span class="actions">'
            '<button class="btn prev">← 上一张</button><button class="btn next">下一张 →</button>'
            '<button class="btn close">关闭</button></span></div>'
            '<div class="body"><div class="pic"></div><aside></aside></div></div>')
    data = {"case": review_data(case, reviews), "shots": shots, "archive": reviews}
    return page(f"{cid} {case.get('title', '')}", crumb, nav + EXPORT_BTN, body, data, CASE_JS)


def _group_steps(records):
    steps = {}
    for r in records:
        steps.setdefault(r["step"], {"step": r["step"], "action": r["action"], "records": []})["records"].append(r)
    return [steps[k] for k in sorted(steps)]


def _source_block(code) -> str:
    if not code.get("source"):
        return ""
    marks = {}
    for cp, line in code.get("refs", {}).items():
        marks.setdefault(line, []).append(cp)
    lines = []
    for i, text in enumerate(code["source"].rstrip("\n").split("\n")):
        no = code["start"] + i
        tag = f'<i>← 监测点 {", ".join(marks[no])}</i>' if no in marks else ""
        lines.append(f'<div class="{"mark" if no in marks else ""}"><span class="ln">{no}</span>{E(text)}{tag}</div>')
    return (f'<details class="code"><summary>用例代码 {E(code.get("file", ""))}（监测点所在行已标出）</summary>'
            f'<div class="src">{"".join(lines)}</div></details>')


def _nav(prev_c, next_c, back, prev_href, next_href) -> str:
    p = (f'<a class="btn" href="{prev_href}" title="{E(prev_c.get("title", ""))}">← {E(prev_c["id"])}</a>'
         if prev_c else '<a class="btn" aria-disabled="true">← 上一条</a>')
    n = (f'<a class="btn" href="{next_href}" title="{E(next_c.get("title", ""))}">{E(next_c["id"])} →</a>'
         if next_c else '<a class="btn" aria-disabled="true">下一条 →</a>')
    return f'{p}<a class="btn" href="{back}">返回总览</a>{n}'


def _home_crumb(home, prefix) -> str:
    return f'<a href="{prefix}index.html">全部运行</a><span>›</span>' if home else ""


# ---------------- 总览页 ----------------

def build_run(run_dir: Path, out: Path, reviews: list[dict], home: bool = False) -> dict:
    run = load_run(run_dir)
    out.mkdir(parents=True, exist_ok=True)
    cases = run["cases"]
    (out / "cases").mkdir(exist_ok=True)
    for i, case in enumerate(cases):
        imgdir = out / "img" / _safe(case["id"])
        imgdir.mkdir(parents=True, exist_ok=True)
        for r in case.get("records", []):
            if r.get("file"):
                shutil.copy2(run_dir / _safe(case["id"]) / r["file"], imgdir / r["file"])
        prev_c = cases[i - 1] if i > 0 else None
        next_c = cases[i + 1] if i + 1 < len(cases) else None
        (out / "cases" / f"{_safe(case['id'])}.html").write_text(
            case_page(run, case, i, prev_c, next_c, home, reviews), encoding="utf-8")

    run_ok = sum(c["outcome"] == "通过" for c in cases)
    rows = "".join(
        f'<tr id="{_safe(c["id"])}" data-id="{E(c["id"])}" data-run="{RUN_KIND.get(c["outcome"], "skip")}">'
        f'<td class="id"><a href="cases/{_safe(c["id"])}.html">{E(c["id"])}</a></td>'
        f'<td><a href="cases/{_safe(c["id"])}.html" style="color:inherit">{E(c.get("title", ""))}</a></td>'
        f'<td>{run_chip(c["outcome"])}</td><td class="rv"></td>'
        f'<td class="muted">{c.get("duration", 0):.1f}s</td></tr>' for c in cases)
    env = "".join(f"<span>{E(k)} {E(str(v))}</span>" for k, v in run.get("env", {}).items())
    tiles = (f'<div class="tile"><b>{len(cases)}</b><span>用例</span></div>'
             f'<div class="tile pass"><b>{run_ok}</b><span>运行通过</span></div>'
             f'<div class="tile fail"><b>{len(cases) - run_ok}</b><span>运行未通过</span></div>'
             f'<div class="tile pass"><b id="t-rv-pass">0</b><span>审核通过</span></div>'
             f'<div class="tile fail"><b id="t-rv-fail">0</b><span>审核不通过</span></div>'
             f'<div class="tile warn"><b id="t-rv-todo">0</b><span>待审核</span></div>')
    crumb = _home_crumb(home, "../") + f'<b>{E(run["title"])}</b>'
    actions = ('<a class="btn" href="../index.html">← 全部运行</a>' if home else "") + EXPORT_BTN
    body = (f'<h1>{E(run["title"])}</h1>'
            f'<div class="meta"><span>{E(run["started"])} 开始，耗时 {run["seconds"]}s</span>{env}</div>'
            f'<div class="tiles">{tiles}</div>'
            f'<div class="toolbar"><div class="seg"><button class="on" data-f="all">全部</button>'
            f'<button data-f="runbad">运行未通过</button><button data-f="todo">待审核</button>'
            f'<button data-f="rvbad">审核不通过</button></div><input id="q" placeholder="按编号或标题筛选"></div>'
            f'<div class="tablewrap"><table><thead><tr><th>编号</th><th>标题</th><th>运行结果</th>'
            f'<th>人工审核</th><th>耗时</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<div class="empty" id="empty" hidden>没有符合条件的用例</div></div>')
    data = {"cases": [review_data(c, reviews) for c in cases], "archive": reviews}
    (out / "index.html").write_text(page(run["title"], crumb, actions, body, data, INDEX_JS), encoding="utf-8")
    return {"title": run["title"], "started": run["started"], "total": len(cases), "ok": run_ok,
            "cases": data["cases"]}


# ---------------- 入口页 ----------------

def build(run_dirs: list[Path], out: Path, review_paths: list[Path] | None = None) -> None:
    reviews = load_reviews(review_paths or [])
    shutil.rmtree(out, ignore_errors=True)
    if len(run_dirs) == 1:
        build_run(run_dirs[0], out, reviews)
    else:
        runs = [(d, build_run(d, out / _safe(d.name), reviews, home=True)) for d in run_dirs]
        rows = "".join(
            f'<tr data-run="{_safe(d.name)}"><td><a href="{_safe(d.name)}/index.html"><b>{E(s["title"])}</b></a></td>'
            f'<td class="muted">{E(s["started"])}</td>'
            f'<td>{run_chip("通过") if s["ok"] == s["total"] else run_chip("失败")}　{s["ok"]} / {s["total"]}</td>'
            f'<td class="rv"></td></tr>' for d, s in runs)
        body = (f'<h1>测试运行</h1><div class="muted">点运行名称看这一轮的用例；点用例编号看原文、步骤、截图并审核。</div>'
                f'<div class="tablewrap" style="margin-top:18px"><table><thead><tr><th>运行</th><th>开始</th>'
                f'<th>运行结果</th><th>人工审核</th></tr></thead><tbody>{rows}</tbody></table></div>')
        actions = '<a class="btn" href="snapshot.zip">下载离线快照</a>' + EXPORT_BTN
        data = {"runs": [{"dir": _safe(d.name), "cases": s["cases"]} for d, s in runs], "archive": reviews}
        (out / "index.html").write_text(page("测试运行", "<b>全部运行</b>", actions, body, data, HOME_JS),
                                        encoding="utf-8")
    snapshot = out / "snapshot.zip"
    with zipfile.ZipFile(snapshot, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file() and f != snapshot:
                z.write(f, f.relative_to(out))


def _safe(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text)


def main(argv=None):
    ap = argparse.ArgumentParser(description="证据目录 → 多级静态 HTML 报告")
    ap.add_argument("runs", nargs="+", type=Path, help="一个或多个证据目录（含 run.json）")
    ap.add_argument("-o", "--out", type=Path, default=Path("site"))
    ap.add_argument("--reviews", type=Path, action="append", default=[],
                    help="已存档的审核记录（reviews.json 或其所在目录），可多次指定")
    args = ap.parse_args(argv)
    build(args.runs, args.out, args.reviews)
    print(f"报告已生成：{args.out / 'index.html'}")


if __name__ == "__main__":
    main()
