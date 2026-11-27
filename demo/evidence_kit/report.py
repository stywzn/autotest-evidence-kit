"""证据目录 → 审阅包（一个自包含的 HTML 文件）。报告完全由代码生成，不经过 AI。

    python -m evidence_kit.report out/regression -o site                        # → site/regression.html
    python -m evidence_kit.report out/smoke out/regression -o site              # 每轮一个文件 + site/index.html
    python -m evidence_kit.report out/regression -o site --reviews reviews.json # 带上存档审核（哈希一致才沿用）

一个文件就是一份审阅包：图片内嵌，下载后双击就能看、能审，分两层：
  总览  每条用例的运行结果和人工审核状态
  用例  对应关系（原文条目 → 步骤 → 监测点 → 代码 → 截图），步骤与证据（预期 / 判定 / 实际 + 截图）
审核以整条用例为单位：整条通过；或不通过，勾出有问题的监测点并写原因（没勾的视为通过）。
记录按「用例 + 监测点 + 截图 sha256」存。「保存审核结果」会下载一个新文件，审核写在文件里面，发回即可；
回收用 python -m evidence_kit.reviews。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import shutil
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
button,input,textarea{font:inherit}
.view[hidden]{display:none}
.top{position:sticky;top:0;z-index:20;background:var(--card);border-bottom:1px solid var(--line)}
.top .in{max-width:1240px;margin:0 auto;padding:10px 16px;display:flex;gap:10px 16px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.crumb{display:flex;gap:6px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:13px;min-width:0}
.crumb b{color:var(--text)}
.actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);background:var(--card);color:var(--text);
border-radius:6px;padding:4px 12px;font-size:13px;cursor:pointer;white-space:nowrap;line-height:22px}
.btn:hover{background:var(--soft);text-decoration:none}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn[aria-disabled=true]{opacity:.35;pointer-events:none}
.who{font-size:13px;color:var(--muted);margin-right:4px} .who b{color:var(--text)}
.linkbtn{border:0;background:none;color:var(--accent);cursor:pointer;padding:0 2px;font-size:13px}
.wrap{max-width:1240px;margin:0 auto;padding:22px 16px 64px}
h1{font-size:24px;line-height:1.35;margin:0 0 8px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
h1 .id{font-family:Consolas,monospace;color:var(--muted)}
h2{font-size:17px;margin:30px 0 8px}
h3{font-size:12.5px;color:var(--muted);margin:14px 0 6px;font-weight:600}
.meta{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:4px 18px;align-items:center}
.muted{color:var(--muted);font-size:13px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:0 9px;border-radius:999px;font-size:12px;line-height:22px;font-weight:600;white-space:nowrap}
.chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.chip.pass{color:var(--pass);background:var(--pass-bg)} .chip.fail{color:var(--fail);background:var(--fail-bg)}
.chip.warn{color:var(--warn);background:var(--warn-bg)} .chip.skip{color:var(--skip);background:var(--skip-bg)}
.pair{display:inline-flex;gap:6px;align-items:center} .pair .lab{font-size:12px;color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.callout{border-radius:10px;padding:12px 16px;margin:14px 0 0;font-size:13px}
.callout.fail{background:var(--fail-bg)} .callout.warn{background:var(--warn-bg)}
.callout pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;font:12px/1.55 Consolas,monospace}
.howto{background:var(--card);border:1px dashed var(--line);border-radius:10px;padding:10px 14px;font-size:13px;margin:0 0 14px}
.orig pre{margin:0;white-space:pre-wrap;font:inherit;background:var(--soft);border-radius:6px;padding:8px 12px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:24px;line-height:1.2} .tile span{color:var(--muted);font-size:12.5px}
.tile.pass b{color:var(--pass)} .tile.fail b{color:var(--fail)} .tile.warn b{color:var(--warn)}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}
.toolbar input{border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:4px 10px;min-width:220px}
.seg{display:inline-flex} .seg button{border:1px solid var(--line);background:var(--card);color:var(--text);padding:4px 12px;cursor:pointer;font-size:13px;margin-left:-1px}
.seg button:first-child{border-radius:6px 0 0 6px;margin-left:0} .seg button:last-child{border-radius:0 6px 6px 0}
.seg button.on{background:var(--text);color:var(--card);border-color:var(--text)}
.tablewrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line);padding:10px 14px;text-align:left;vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft);white-space:nowrap}
tbody tr:last-child td{border-bottom:0}
.overview tbody tr:hover{background:var(--soft)} .overview td{vertical-align:middle}
tr.flash{background:var(--hl)}
td.id a{font:600 13px Consolas,monospace;white-space:nowrap}
td .sub{font-size:12px;color:var(--muted);margin-top:2px}
.empty{padding:28px;text-align:center;color:var(--muted)}
table.trace td{font-size:13px} table.trace td.src{background:var(--soft);min-width:200px}
table.trace .n{font:700 12px Consolas,monospace;color:var(--muted);margin-right:4px}
table.trace img{width:120px;height:auto;border:1px solid var(--line);border-radius:4px;display:block;cursor:zoom-in}
table.trace button.thumb{padding:0;border:0;background:none}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px;vertical-align:middle;background:var(--skip)}
.dot.pass{background:var(--pass)} .dot.fail{background:var(--fail)} .dot.warn{background:var(--warn)}
.rvcase{margin-top:16px}
.rvhead{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.rvbtns{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
.rvb{border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:4px 14px;cursor:pointer;font-size:13px}
.rvb.ok:hover{border-color:var(--pass)} .rvb.ng:hover{border-color:var(--fail)} .rvb.reset{color:var(--muted)}
.rvpanel{margin-top:12px;border-top:1px solid var(--line);padding-top:10px}
.rvrow{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 10px;align-items:center;padding:6px 0;border-bottom:1px dashed var(--line)}
.rvrow label{display:flex;gap:6px;align-items:center;cursor:pointer;font-size:13px}
.rvrow input[type=text]{grid-column:2;border:1px solid var(--line);border-radius:6px;padding:4px 8px;background:var(--card);color:var(--text)}
.rvrow input[type=text]:disabled{opacity:.45}
.rvrow input.need{border-color:var(--fail)}
.rvact{display:flex;gap:6px;align-items:center;margin-top:10px} .rverr{color:var(--fail);font-size:13px}
.rvmeta{margin-top:8px;font-size:13px} .rvmeta ul{margin:4px 0 0;padding-left:18px}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:14px 0;overflow:hidden}
.stephead{display:flex;gap:12px;align-items:center;padding:12px 16px;background:var(--soft);border-bottom:1px solid var(--line)}
.stephead .num{flex:0 0 auto;width:26px;height:26px;border-radius:50%;background:var(--text);color:var(--card);display:grid;place-items:center;font-weight:700;font-size:13px}
.stephead .lab{font-size:12px;color:var(--muted)} .stephead .act{font-size:15px;font-weight:600}
.cp{display:grid;grid-template-columns:minmax(280px,1fr) minmax(0,1.55fr);gap:20px;padding:16px;border-top:1px solid var(--line);scroll-margin-top:70px}
.cp:first-of-type{border-top:0} .cp.flash{background:var(--hl)}
.cphead{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:2px}
.cpid{font:700 15px Consolas,monospace}
.expect{font-size:15px;font-weight:600;margin:4px 0 10px}
dl.ra{margin:0;display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:13.5px}
dl.ra dt{color:var(--muted)} dl.ra dd{margin:0;word-break:break-all} dl.ra dd.bad{color:var(--fail);font-weight:600}
.cpreview{margin-top:12px;font-size:13px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.cpreview .reason{flex-basis:100%;color:var(--text)}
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
.toast{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:60;background:var(--text);color:var(--card);
padding:10px 16px;border-radius:8px;font-size:13px;max-width:min(640px,calc(100% - 32px));box-shadow:0 4px 16px rgba(0,0,0,.25)}
.toast[hidden]{display:none}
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

LIGHTBOX = ('<div class="lb" id="lb" hidden><div class="bar"><span class="pos"></span>'
            '<span class="keys">← → 切换　N 标记这个监测点有问题　Esc 关闭</span><span class="actions">'
            '<button class="btn" data-lb="prev">← 上一张</button><button class="btn" data-lb="next">下一张 →</button>'
            '<button class="btn" data-lb="close">关闭</button></span></div>'
            '<div class="body"><div class="pic"></div><aside></aside></div></div>'
            '<div class="toast" id="toast" hidden></div>')

JS = r"""
const RUN = JSON.parse(document.getElementById('ek-run').textContent);
const PRISTINE = document.documentElement.outerHTML;   // 在脚本改动页面之前留一份原样，保存时只替换审核数据
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const K = (c, cp, sha) => `${c}|${cp}|${sha}`;
const CASES = Object.fromEntries(RUN.cases.map(c => [c.id, c]));
const DRAFT = 'ek-draft:' + RUN.doc_id;
const store = new Map();
JSON.parse(document.getElementById('ek-reviews').textContent).reviews.forEach(r => store.set(K(r.case, r.cp, r.sha256), r));
let dirty = false, lastCase = null;

function toast(msg) {
  const t = document.getElementById('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.hidden = true, 6000);
}
try {   // 上次没保存就关掉了：恢复草稿
  const d = JSON.parse(localStorage.getItem(DRAFT) || 'null');
  if (d && Array.isArray(d.reviews)) {
    store.clear(); d.reviews.forEach(r => store.set(K(r.case, r.cp, r.sha256), r)); dirty = true;
    setTimeout(() => toast('已恢复上次没保存的审核草稿。审完记得点「保存审核结果」。'), 300);
  }
} catch (e) {}

// ---- 审核状态 ----
function pointRec(cid, p) {
  const r = store.get(K(cid, p.cp, p.sha));
  if (r) return r;
  if (p.stale) return {verdict: '需重审', old: p.stale};
  return null;
}
function caseState(c) {
  if (!c.points.length) return {label: '无截图可审', k: 'skip', note: '一个监测点都没跑到'};
  const recs = c.points.map(p => pointRec(c.id, p)), vs = recs.map(r => r && r.verdict);
  const fail = vs.filter(v => v === '不通过').length, pass = vs.filter(v => v === '通过').length;
  const stale = vs.filter(v => v === '需重审').length, n = c.points.length;
  const unrun = c.unrun ? `另有 ${c.unrun} 个监测点未执行` : '';
  if (fail) return {label: '审核不通过', k: 'fail', note: `${fail} 个监测点有问题`};
  if (pass === n) return {label: '审核通过', k: 'pass', note: unrun};
  if (stale) return {label: '需重审', k: 'warn', note: `${stale} 个监测点的截图变了`};
  if (pass) return {label: `审核中 ${pass}/${n}`, k: 'warn', note: unrun};
  return {label: '未审核', k: 'skip', note: unrun};
}
const chip = s => `<span class="chip ${s.k}">${esc(s.label)}</span>`;
const vchip = r => !r ? '<span class="chip skip">未审核</span>' : r.verdict === '通过' ? '<span class="chip pass">审核通过</span>'
  : r.verdict === '不通过' ? '<span class="chip fail">有问题</span>' : '<span class="chip warn">需重审</span>';

// ---- 审核动作 ----
function who() { try { return localStorage.getItem('ek-reviewer') || ''; } catch (e) { return ''; } }
function ensureWho() {
  let n = who();
  if (!n) { n = (prompt('审核人姓名（会写进审核记录）') || '').trim(); if (!n) return null;
    try { localStorage.setItem('ek-reviewer', n); } catch (e) {} }
  return n;
}
const now = () => new Date().toLocaleString('zh-CN', {hour12: false});
function put(cid, p, verdict, reason, name, time) {
  store.set(K(cid, p.cp, p.sha), {case: cid, cp: p.cp, sha256: p.sha, verdict, reason: reason || '', reviewer: name, time});
}
function changed() {
  dirty = true;
  try { localStorage.setItem(DRAFT, JSON.stringify({reviews: [...store.values()]})); } catch (e) {}
  render();
}
function passCase(cid) {
  const c = CASES[cid], name = ensureWho(); if (!name) return;
  if (c.points.some(p => (store.get(K(cid, p.cp, p.sha)) || {}).verdict === '不通过') &&
      !confirm('这条用例有标记为「有问题」的监测点，确定改成整条通过？')) return;
  const t = now(); c.points.forEach(p => put(cid, p, '通过', '', name, t)); changed();
  toast(`${cid} 已标记为审核通过`);
}
function failCase(cid, issues) {
  const c = CASES[cid], name = ensureWho(); if (!name) return false;
  const t = now(); c.points.forEach(p => issues[p.cp] ? put(cid, p, '不通过', issues[p.cp], name, t) : put(cid, p, '通过', '', name, t));
  changed(); return true;
}
function resetCase(cid) { CASES[cid].points.forEach(p => store.delete(K(cid, p.cp, p.sha))); changed(); }

function openPanel(cid, focusCp) {
  const box = document.querySelector(`.rvcase[data-case="${cid}"]`), panel = box.querySelector('.rvpanel');
  panel.hidden = false;
  panel.querySelectorAll('.rvrow').forEach(row => {
    const p = CASES[cid].points.find(x => x.cp === row.dataset.cp), r = store.get(K(cid, p.cp, p.sha));
    const cb = row.querySelector('input[type=checkbox]'), tx = row.querySelector('input[type=text]');
    cb.checked = (r && r.verdict === '不通过') || row.dataset.cp === focusCp;
    tx.value = r && r.verdict === '不通过' ? r.reason : (cb.checked ? tx.value : '');
    tx.disabled = !cb.checked; tx.classList.remove('need');
  });
  panel.querySelector('.rverr').textContent = '';
  box.scrollIntoView({block: 'start'});
  const target = focusCp ? panel.querySelector(`.rvrow[data-cp="${focusCp}"] input[type=text]`) : null;
  if (target) target.focus();
}

// ---- 渲染 ----
function render() {
  const n = {pass: 0, fail: 0, todo: 0};
  RUN.cases.forEach(c => {
    const s = caseState(c);
    n[s.k === 'pass' ? 'pass' : s.k === 'fail' ? 'fail' : 'todo']++;
    const issues = c.points.map(p => [p, pointRec(c.id, p)]).filter(([, r]) => r && r.verdict === '不通过');
    const row = document.querySelector(`tr[data-id="${c.id}"]`);
    row.dataset.rv = s.k;
    row.querySelector('.rv').innerHTML = chip(s) + (issues.length
      ? `<div class="sub">${issues.map(([p, r]) => `${esc(p.cp)}：${esc(r.reason)}`).join('；')}</div>`
      : s.note ? `<div class="sub">${esc(s.note)}</div>` : '');
    const view = document.querySelector(`.view[data-view="${c.id}"]`);
    view.querySelectorAll('.casestate').forEach(e => e.innerHTML = chip(s) + (s.note ? ` <span class="muted">${esc(s.note)}</span>` : ''));
    const recs = c.points.map(p => store.get(K(c.id, p.cp, p.sha))).filter(Boolean);
    view.querySelector('.rvb.reset').hidden = !recs.length;
    const last = recs.sort((a, b) => String(b.time).localeCompare(String(a.time)))[0];
    view.querySelector('.rvmeta').innerHTML = (last ? `${esc(last.reviewer)} · ${esc(last.time)}` : '') +
      (issues.length ? `<ul>${issues.map(([p, r]) => `<li><a href="#${esc(c.id)}/${esc(p.cp)}"><code>${esc(p.cp)}</code></a> ${esc(c.expects[p.cp])} —— ${esc(r.reason)}</li>`).join('')}</ul>` : '');
    c.points.forEach(p => {
      const r = pointRec(c.id, p), el = view.querySelector(`.cpreview[data-cp="${p.cp}"]`);
      if (!el) return;
      el.querySelector('.st').innerHTML = vchip(r);
      el.querySelector('.reason').textContent = r && r.verdict === '不通过' ? `原因：${r.reason}`
        : r && r.verdict === '需重审' ? `原审核「${r.old.verdict}」（${r.old.reviewer} · ${r.old.time}）针对的是旧截图` : '';
    });
  });
  document.getElementById('t-rv-pass').textContent = n.pass;
  document.getElementById('t-rv-fail').textContent = n.fail;
  document.getElementById('t-rv-todo').textContent = n.todo;
  document.querySelectorAll('.whoname').forEach(e => e.textContent = who() || '未设置');
  document.querySelectorAll('.savebtn').forEach(b => {
    b.textContent = dirty ? '保存审核结果（有未保存的修改）' : '保存审核结果'; b.classList.toggle('primary', dirty); });
  applyFilter();
}

// ---- 保存：下载一个新文件，审核写在文件里 ----
function save() {
  const name = ensureWho(); if (!name) return;
  const payload = JSON.stringify({reviews: [...store.values()]}).replace(/</g, '\\u003c');
  const html = '<!doctype html>\n' + PRISTINE.replace(
    /(<script type="application\/json" id="ek-reviews">)[\s\S]*?(<\/script>)/, (m, a, b) => a + payload + b);
  const d = new Date(), pad = x => String(x).padStart(2, '0');
  const stamp = `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}`;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([html], {type: 'text/html'}));
  a.download = `${RUN.stem}-审核-${name}-${stamp}.html`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  dirty = false; try { localStorage.removeItem(DRAFT); } catch (e) {}
  render(); toast(`已下载「${a.download}」，审核结果就在这个文件里，把它发回即可。`);
}
window.addEventListener('beforeunload', e => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });

// ---- 总览筛选 ----
let mode = 'all', q = '';
function applyFilter() {
  let shown = 0;
  document.querySelectorAll('.overview tbody tr').forEach(tr => {
    const hit = mode === 'all' || (mode === 'runbad' && tr.dataset.run !== 'pass') ||
      (mode === 'todo' && tr.dataset.rv !== 'pass' && tr.dataset.rv !== 'fail') || (mode === 'rvbad' && tr.dataset.rv === 'fail');
    tr.hidden = !hit || (q && !tr.textContent.toLowerCase().includes(q));
    if (!tr.hidden) shown++;
  });
  document.getElementById('empty').hidden = shown > 0;
}
document.querySelectorAll('.seg button').forEach(b => b.onclick = () => {
  mode = b.dataset.f; document.querySelectorAll('.seg button').forEach(x => x.classList.toggle('on', x === b)); applyFilter();
});
document.getElementById('q').oninput = e => { q = e.target.value.trim().toLowerCase(); applyFilter(); };

// ---- 路由：#home、#TC-001、#TC-001/2.1 ----
function route() {
  const [view, cp] = decodeURIComponent(location.hash.slice(1) || 'home').split('/');
  const target = document.querySelector(`.view[data-view="${CSS.escape(view)}"]`) ? view : 'home';
  document.querySelectorAll('.view').forEach(v => v.hidden = v.dataset.view !== target);
  document.title = target === 'home' ? RUN.title : `${target} ${CASES[target].title} · ${RUN.title}`;
  if (target === 'home') {
    const row = lastCase && document.querySelector(`tr[data-id="${lastCase}"]`);
    if (row) { row.scrollIntoView({block: 'center'}); row.classList.add('flash'); setTimeout(() => row.classList.remove('flash'), 1600); }
    else window.scrollTo(0, 0);
  } else {
    lastCase = target;
    const el = cp && document.getElementById(`cp-${target}-${cp}`);
    if (el) { el.scrollIntoView({block: 'start'}); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1600); }
    else window.scrollTo(0, 0);
  }
}
window.addEventListener('hashchange', route);

// ---- 看大图 ----
const lb = document.getElementById('lb');
let lbCase = null, lbShots = [], cur = 0;
function showShot(cid, i) {
  lbCase = cid; lbShots = CASES[cid].shots; if (!lbShots.length) return;
  cur = (i + lbShots.length) % lbShots.length;
  const s = lbShots[cur], img = document.querySelector(`.view[data-view="${cid}"] img[data-cp="${s.cp}"]`);
  const p = CASES[cid].points.find(x => x.cp === s.cp), r = pointRec(cid, p);
  lb.querySelector('.pic').innerHTML = `<img src="${img.src}" alt="监测点 ${esc(s.cp)} 截图">`;
  lb.querySelector('.pos').textContent = `${cid}　监测点 ${s.cp}　·　${cur + 1} / ${lbShots.length}`;
  lb.querySelector('aside').innerHTML =
    `<div class="cphead"><span class="cpid">${esc(s.cp)}</span><span class="pair"><span class="lab">运行</span>` +
    `<span class="chip ${s.kind}">${esc(s.status)}</span></span><span class="pair"><span class="lab">审核</span>${vchip(r)}</span></div>` +
    `<h3>第 ${s.step} 步 · 操作</h3><div>${esc(s.action)}</div><h3>预期</h3><div class="expect">${esc(s.expect)}</div>` +
    `<dl class="ra"><dt>判定</dt><dd>${esc(s.rule)}</dd><dt>实际</dt><dd class="${s.kind === 'fail' ? 'bad' : ''}">${esc(s.actual)}</dd></dl>` +
    (r && r.verdict === '不通过' ? `<p class="muted">审核意见：${esc(r.reason)}</p>` : '');
  lb.hidden = false;
}
function hideShot() { lb.hidden = true; }
lb.querySelector('[data-lb=prev]').onclick = () => showShot(lbCase, cur - 1);
lb.querySelector('[data-lb=next]').onclick = () => showShot(lbCase, cur + 1);
lb.querySelector('[data-lb=close]').onclick = hideShot;
lb.addEventListener('click', e => { if (e.target === lb || e.target.classList.contains('pic')) hideShot(); });
document.addEventListener('keydown', e => {
  if ((e.target instanceof Element && e.target.closest('input,textarea')) || e.ctrlKey || e.metaKey || e.altKey || lb.hidden) return;
  if (e.key === 'ArrowLeft') showShot(lbCase, cur - 1);
  else if (e.key === 'ArrowRight') showShot(lbCase, cur + 1);
  else if (e.key === 'Escape') hideShot();
  else if (e.key === 'n' || e.key === 'N') { const cp = lbShots[cur].cp; hideShot(); openPanel(lbCase, cp); }
});

// ---- 绑定 ----
document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => showShot(b.dataset.case, +b.dataset.shot));
document.querySelectorAll('.savebtn').forEach(b => b.onclick = save);
document.querySelectorAll('.setwho').forEach(b => b.onclick = () => {
  const n = (prompt('审核人姓名', who()) || '').trim(); if (n) { try { localStorage.setItem('ek-reviewer', n); } catch (e) {} render(); } });
document.querySelectorAll('.rvcase').forEach(box => {
  const cid = box.dataset.case, panel = box.querySelector('.rvpanel');
  box.querySelector('.rvb.ok').onclick = () => { panel.hidden = true; passCase(cid); };
  box.querySelector('.rvb.ng').onclick = () => openPanel(cid, null);
  box.querySelector('.rvb.reset').onclick = () => { if (confirm('清除这条用例的审核记录？')) { panel.hidden = true; resetCase(cid); } };
  box.querySelector('.rvcancel').onclick = () => panel.hidden = true;
  panel.querySelectorAll('.rvrow').forEach(row => {
    const cb = row.querySelector('input[type=checkbox]'), tx = row.querySelector('input[type=text]');
    cb.onchange = () => { tx.disabled = !cb.checked; if (cb.checked) tx.focus(); else tx.classList.remove('need'); };
  });
  box.querySelector('.rvsave').onclick = () => {
    const issues = {}; let bad = false;
    panel.querySelectorAll('.rvrow').forEach(row => {
      const cb = row.querySelector('input[type=checkbox]'), tx = row.querySelector('input[type=text]');
      if (!cb.checked) return;
      if (!tx.value.trim()) { tx.classList.add('need'); bad = true; } else issues[row.dataset.cp] = tx.value.trim();
    });
    const err = panel.querySelector('.rverr');
    if (!Object.keys(issues).length && !bad) { err.textContent = '至少勾一个有问题的监测点；都没问题就点「整条通过」。'; return; }
    if (bad) { err.textContent = '勾选的监测点都要写原因。'; return; }
    if (failCase(cid, issues)) { panel.hidden = true; toast(`${cid} 已标记为审核不通过`); }
  };
});
document.querySelectorAll('.flag').forEach(b => b.onclick = () => openPanel(b.dataset.case, b.dataset.cp));
render(); route();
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


def run_chip(outcome: str) -> str:
    return f'<span class="chip {RUN_KIND.get(outcome, "skip")}">{E(outcome)}</span>'


def _img(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


TOOLS = ('<span class="who">审核人 <b class="whoname">未设置</b> <button class="linkbtn setwho">更改</button></span>'
         '<button class="btn savebtn">保存审核结果</button>')


# ---------------- 总览 ----------------

def overview_view(run: dict) -> str:
    cases = run["cases"]
    run_ok = sum(c["outcome"] == "通过" for c in cases)
    rows = "".join(
        f'<tr data-id="{E(c["id"])}" data-run="{RUN_KIND.get(c["outcome"], "skip")}">'
        f'<td class="id"><a href="#{E(c["id"])}">{E(c["id"])}</a></td>'
        f'<td><a href="#{E(c["id"])}" style="color:inherit">{E(c.get("title", ""))}</a></td>'
        f'<td>{run_chip(c["outcome"])}</td><td class="rv"></td>'
        f'<td class="muted">{c.get("duration", 0):.1f}s</td></tr>' for c in cases)
    env = "".join(f"<span>{E(k)} {E(str(v))}</span>" for k, v in run.get("env", {}).items())
    tiles = (f'<div class="tile"><b>{len(cases)}</b><span>用例</span></div>'
             f'<div class="tile pass"><b>{run_ok}</b><span>运行通过</span></div>'
             f'<div class="tile fail"><b>{len(cases) - run_ok}</b><span>运行未通过</span></div>'
             f'<div class="tile pass"><b id="t-rv-pass">0</b><span>审核通过</span></div>'
             f'<div class="tile fail"><b id="t-rv-fail">0</b><span>审核不通过</span></div>'
             f'<div class="tile warn"><b id="t-rv-todo">0</b><span>待审核</span></div>')
    return (f'<section class="view" data-view="home"><header class="top"><div class="in">'
            f'<nav class="crumb"><b>{E(run["title"])}</b></nav><div class="actions">{TOOLS}</div></div></header>'
            f'<main class="wrap"><h1>{E(run["title"])}</h1>'
            f'<div class="meta"><span>{E(run["started"])} 开始，耗时 {run["seconds"]}s</span>{env}</div>'
            f'<div class="tiles">{tiles}</div>'
            f'<div class="howto"><b>怎么审：</b>点用例编号进去，对照「原文 → 步骤 → 监测点 → 截图」看框得对不对、判定合不合理；'
            f'没问题点「整条通过」，有问题点「不通过」并勾出有问题的监测点、写原因。全部审完点右上角「保存审核结果」，'
            f'把下载得到的文件发回。</div>'
            f'<div class="toolbar"><div class="seg"><button class="on" data-f="all">全部</button>'
            f'<button data-f="runbad">运行未通过</button><button data-f="todo">待审核</button>'
            f'<button data-f="rvbad">审核不通过</button></div><input id="q" placeholder="按编号或标题筛选"></div>'
            f'<div class="tablewrap"><table class="overview"><thead><tr><th>编号</th><th>标题</th><th>运行结果</th>'
            f'<th>人工审核</th><th>耗时</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<div class="empty" id="empty" hidden>没有符合条件的用例</div></div></main></section>')


# ---------------- 用例 ----------------

def case_view(run: dict, case: dict, index: int, run_dir: Path) -> str:
    cases = run["cases"]
    cid = case["id"]
    records = case.get("records", [])
    code = case.get("code", {})
    lines = code.get("refs", {})
    imgs = {r["cp"]: _img(run_dir / _safe(cid) / r["file"]) for r in records if r.get("file")}
    shot_at = {cp: i for i, cp in enumerate(cp for cp in (r["cp"] for r in records) if cp in imgs)}

    prev_c = cases[index - 1] if index > 0 else None
    next_c = cases[index + 1] if index + 1 < len(cases) else None
    nav = ((f'<a class="btn" href="#{E(prev_c["id"])}" title="{E(prev_c.get("title", ""))}">← {E(prev_c["id"])}</a>'
            if prev_c else '<a class="btn" aria-disabled="true">← 上一条</a>')
           + '<a class="btn" href="#home">返回总览</a>'
           + (f'<a class="btn" href="#{E(next_c["id"])}" title="{E(next_c.get("title", ""))}">{E(next_c["id"])} →</a>'
              if next_c else '<a class="btn" aria-disabled="true">下一条 →</a>'))

    def thumb(cp, cls=""):
        if cp not in imgs:
            return '<span class="muted">未执行，无截图</span>'
        return (f'<button class="thumb {cls}" data-case="{E(cid)}" data-shot="{shot_at[cp]}" title="点击看大图">'
                f'<img loading="lazy" data-cp="{E(cp)}" src="{imgs[cp]}" alt="监测点 {E(cp)} 截图"></button>')

    # 对应关系：原文条目 → 步骤 → 监测点 → 代码 → 截图
    items = case.get("original_items") or {}
    ops = {int(k): v for k, v in (items.get("操作步骤") or {}).items()}
    exps = {int(k): v for k, v in (items.get("期望结果") or {}).items()}
    numbers = sorted(set(ops) | set(exps))
    trace_rows = []
    for n in numbers or [None]:
        recs = [r for r in records if n is None or n in (case["checkpoints"].get(r["cp"], {}).get("from") or [])]
        src = ""
        if n is not None:
            src = (f'<div><span class="n">操作{n}</span>{E(ops.get(n, "—"))}</div>'
                   f'<div><span class="n">期望{n}</span>{E(exps.get(n, "—"))}</div>')
        for i, r in enumerate(recs):
            first_of_step = i == 0 or recs[i - 1]["step"] != r["step"]
            step_span = sum(1 for x in recs if x["step"] == r["step"])
            k = RUN_KIND.get(r["status"], "skip")
            trace_rows.append(
                "<tr>"
                + (f'<td class="src" rowspan="{len(recs)}">{src or "（未附原文）"}</td>' if i == 0 else "")
                + (f'<td rowspan="{step_span}">步骤 {r["step"]}：{E(r["action"])}</td>' if first_of_step else "")
                + f'<td><a href="#{E(cid)}/{E(r["cp"])}"><span class="dot {k}"></span><code>{E(r["cp"])}</code></a> {E(r["expect"])}</td>'
                + f'<td><code>{E(code.get("file", "").split("/")[-1])}:{lines.get(r["cp"], "—")}</code></td>'
                + f"<td>{thumb(r['cp'])}</td></tr>")
    trace = (f'<h2>对应关系</h2><div class="muted">原文每一条都必须被翻译覆盖（运行前检查）；每个监测点恰好一次检查、一张截图。'
             f'这张表由代码按形式化用例和运行记录生成。</div>'
             f'<div class="tablewrap" style="margin-top:10px"><table class="trace"><thead><tr><th>原文</th><th>翻译后的步骤</th>'
             f'<th>监测点（预期）</th><th>代码</th><th>截图</th></tr></thead><tbody>{"".join(trace_rows)}</tbody></table></div>')

    # 人工审核
    points = [r for r in records if r.get("file")]
    rows = "".join(
        f'<div class="rvrow" data-cp="{E(r["cp"])}"><label><input type="checkbox"><code>{E(r["cp"])}</code> {E(r["expect"])}</label>'
        f'<input type="text" placeholder="哪里有问题（必填），例如：框错了元素 / 预期写错 / 判定不该只看「可见」" disabled></div>'
        for r in points)
    review = (f'<div class="card rvcase" data-case="{E(cid)}"><div class="rvhead"><b>人工审核</b><span class="casestate"></span></div>'
              f'<div class="muted" style="margin-top:4px">审核看的是「监测点找得对不对、判定合不合理」，和运行通过与否无关。</div>'
              + (f'<div class="rvbtns"><button class="rvb ok">✓ 整条通过</button><button class="rvb ng">✗ 不通过…</button>'
                 f'<button class="rvb reset" hidden>清除本条审核</button></div>'
                 f'<div class="rvpanel" hidden><div class="muted">勾出有问题的监测点并写原因；没勾的视为通过。</div>{rows}'
                 f'<div class="rvact"><button class="btn primary rvsave">保存</button><button class="btn rvcancel">取消</button>'
                 f'<span class="rverr"></span></div></div>' if points else
                 '<div class="muted" style="margin-top:8px">没有截图，无法审核。</div>'
                 '<div class="rvbtns" hidden><button class="rvb ok"></button><button class="rvb ng"></button>'
                 '<button class="rvb reset"></button></div><div class="rvpanel" hidden><button class="rvsave"></button>'
                 '<button class="rvcancel"></button><span class="rverr"></span></div>')
              + '<div class="rvmeta muted"></div></div>')

    # 原文全文 + 前提条件
    orig = case.get("original") or {}
    orig_html = "".join(f"<h3>{E(k)}</h3><pre>{E(str(v).strip())}</pre>" for k, v in orig.items()) \
        or '<p class="muted">形式化用例里没有附原文。</p>'
    pre = "".join(f"<li>{E(p)}</li>" for p in case.get("preconditions", [])) or "<li>无</li>"
    texts = (f'<div class="grid2" style="margin-top:16px"><div class="card orig"><h2 style="margin-top:0">原始用例（原文）</h2>{orig_html}</div>'
             f'<div class="card"><h2 style="margin-top:0">前提条件（翻译后）</h2>'
             f'<div class="muted">每条都在词表里登记过，由对应的 fixture 自动建立并确认。</div>'
             f'<ul style="padding-left:20px">{pre}</ul></div></div>')

    # 步骤与证据
    blocks, steps = [], {}
    for r in records:
        steps.setdefault(r["step"], []).append(r)
    for sn in sorted(steps):
        items_html = []
        for r in steps[sn]:
            k = RUN_KIND.get(r["status"], "skip")
            ra = (f'<dl class="ra"><dt>判定</dt><dd>{E(r.get("rule") or "—")}</dd>'
                  f'<dt>实际</dt><dd class="{"bad" if k == "fail" else ""}">{E(r.get("actual") or "—")}</dd></dl>')
            if r.get("file"):
                rv = (f'<div class="cpreview" data-cp="{E(r["cp"])}"><span class="lab muted">审核</span><span class="st"></span>'
                      f'<button class="linkbtn flag" data-case="{E(cid)}" data-cp="{E(r["cp"])}">标记这个监测点有问题</button>'
                      f'<span class="reason"></span></div>')
                tr = (f'<details class="trace"><summary>追溯信息</summary><dl>'
                      f'<dt>代码</dt><dd><code>{E(code.get("file", ""))}:{lines.get(r["cp"], "—")}</code></dd>'
                      f'<dt>截图</dt><dd>{E(r["file"])}</dd><dt>sha256</dt><dd><code>{E(r["sha256"])}</code></dd>'
                      f'<dt>标注</dt><dd>{E(r.get("highlight") or "—")}</dd></dl></details>')
                pic = (f'<figure class="shot"><button data-case="{E(cid)}" data-shot="{shot_at[r["cp"]]}" title="点击看大图">'
                       f'<img loading="lazy" data-cp="{E(r["cp"])}" src="{imgs[r["cp"]]}" alt="监测点 {E(r["cp"])} 截图"></button></figure>')
            else:
                rv, tr = '<p class="muted" style="margin-top:12px">没有截图，无法审核。</p>', ""
                pic = '<div class="noshot">未执行<br>前面的监测点已经失败，这一步没有跑到</div>'
            items_html.append(
                f'<article class="cp" id="cp-{E(cid)}-{E(r["cp"])}"><div>'
                f'<div class="cphead"><span class="cpid">{E(r["cp"])}</span>'
                f'<span class="pair"><span class="lab">运行</span>{run_chip(r["status"])}</span></div>'
                f'<div class="expect">{E(r["expect"])}</div>{ra}{rv}{tr}</div>{pic}</article>')
        blocks.append(f'<section class="step"><div class="stephead"><span class="num">{sn}</span>'
                      f'<div><div class="lab">第 {sn} 步 · 操作</div><div class="act">{E(steps[sn][0]["action"])}</div></div>'
                      f'</div>{"".join(items_html)}</section>')

    callouts = ""
    if case.get("error"):
        callouts += f'<div class="callout fail"><b>运行失败信息</b><pre>{E(case["error"])}</pre></div>'
    if case.get("problems"):
        callouts += ('<div class="callout warn"><b>证据问题</b><ul>'
                     + "".join(f"<li>{E(p)}</li>" for p in case["problems"]) + "</ul></div>")

    env = run.get("env", {})
    return (f'<section class="view" data-view="{E(cid)}" hidden><header class="top"><div class="in">'
            f'<nav class="crumb"><a href="#home">{E(run["title"])}</a><span>›</span><b>{E(cid)}</b></nav>'
            f'<div class="actions">{nav}{TOOLS}</div></div></header><main class="wrap">'
            f'<div class="muted">第 {index + 1} / {len(cases)} 条</div>'
            f'<h1><span class="id">{E(cid)}</span>{E(case.get("title", ""))}</h1>'
            f'<div class="meta"><span class="pair"><span class="lab">运行结果</span>{run_chip(case["outcome"])}</span>'
            f'<span class="pair"><span class="lab">人工审核</span><span class="casestate"></span></span>'
            f'<span>被测版本 {E(str(env.get("被测版本", "—")))}</span><span>耗时 {case.get("duration", 0):.1f}s</span></div>'
            f'{callouts}{review}{trace}{texts}<h2>步骤与证据</h2>{"".join(blocks)}{_source_block(code)}'
            f'<div class="bottomnav">{nav}</div></main></section>')


def _source_block(code) -> str:
    if not code.get("source"):
        return ""
    marks = {}
    for cp, line in code.get("refs", {}).items():
        marks.setdefault(line, []).append(cp)
    out = []
    for i, text in enumerate(code["source"].rstrip("\n").split("\n")):
        no = code["start"] + i
        tag = f'<i>← 监测点 {", ".join(marks[no])}</i>' if no in marks else ""
        out.append(f'<div class="{"mark" if no in marks else ""}"><span class="ln">{no}</span>{E(text)}{tag}</div>')
    return (f'<details class="code"><summary>用例代码 {E(code.get("file", ""))}（监测点所在行已标出）</summary>'
            f'<div class="src">{"".join(out)}</div></details>')


# ---------------- 文件 ----------------

def build_doc(run_dir: Path, reviews: list[dict]) -> tuple[str, dict]:
    """一轮运行 → 一个自包含 HTML（审阅包）。"""
    run = load_run(run_dir)
    cases = run["cases"]
    embedded, meta_cases = [], []
    for c in cases:
        points = []
        for r in c.get("records", []):
            if not r.get("file"):
                continue
            m = match_review(reviews, c["id"], r["cp"], r["sha256"])
            if m and m["state"] == "valid":
                embedded.append({k: v for k, v in m.items() if k != "state"})
            points.append({"cp": r["cp"], "sha": r["sha256"],
                           "stale": {k: m[k] for k in ("verdict", "reviewer", "time")} if m and m["state"] == "stale" else None})
        shots = [{"cp": r["cp"], "step": r["step"], "action": r["action"], "expect": r["expect"],
                  "rule": r.get("rule", ""), "actual": r.get("actual", ""), "status": r["status"],
                  "kind": RUN_KIND.get(r["status"], "skip")} for r in c.get("records", []) if r.get("file")]
        meta_cases.append({"id": c["id"], "title": c.get("title", ""), "outcome": c["outcome"], "points": points,
                           "unrun": sum(1 for r in c.get("records", []) if not r.get("file")),
                           "expects": {r["cp"]: r["expect"] for r in c.get("records", [])}, "shots": shots})
    meta = {"doc_id": hashlib.sha1(f'{run["title"]}|{run["started"]}'.encode()).hexdigest()[:12],
            "title": run["title"], "started": run["started"], "stem": _safe(run_dir.name), "cases": meta_cases}
    views = overview_view(run) + "".join(case_view(run, c, i, run_dir) for i, c in enumerate(cases))

    def j(obj):  # 放进 <script> 里的 JSON：把 < 转义，避免提前结束标签
        return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")

    doc = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">'
           f"<title>{E(run['title'])}</title><style>{CSS}</style></head><body>{views}{LIGHTBOX}"
           f'<script type="application/json" id="ek-run">{j(meta)}</script>'
           f'<script type="application/json" id="ek-reviews">{j({"reviews": embedded})}</script>'
           f"<script>{JS}</script></body></html>")
    ok = sum(c["outcome"] == "通过" for c in cases)
    return doc, {"title": run["title"], "started": run["started"], "total": len(cases), "ok": ok}


def build(run_dirs: list[Path], out: Path, review_paths: list[Path] | None = None) -> list[Path]:
    reviews = load_reviews(review_paths or [])
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    rows, files = [], []
    for d in run_dirs:
        doc, s = build_doc(d, reviews)
        f = out / f"{_safe(d.name)}.html"
        f.write_text(doc, encoding="utf-8")
        files.append(f)
        size = f.stat().st_size / 1024 / 1024
        rows.append(f'<tr><td><a href="{f.name}"><b>{E(s["title"])}</b></a></td><td class="muted">{E(s["started"])}</td>'
                    f'<td>{run_chip("通过") if s["ok"] == s["total"] else run_chip("失败")}　{s["ok"]} / {s["total"]}</td>'
                    f'<td><a class="btn" href="{f.name}">打开</a> <a class="btn" href="{f.name}" download>下载审阅包（{size:.1f} MB）</a></td></tr>')
    index = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
             f'<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">'
             f'<title>测试运行</title><style>{CSS}</style></head><body><main class="wrap"><h1>测试运行</h1>'
             f'<div class="muted">每轮运行是一个审阅包（单个 HTML，图片内嵌）。可以直接打开看，也可以下载后离线审核，'
             f'审完点「保存审核结果」，把下载得到的新文件发回。</div>'
             f'<div class="tablewrap" style="margin-top:18px"><table class="overview"><thead><tr><th>运行</th><th>开始</th>'
             f'<th>运行结果</th><th></th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></main></body></html>')
    (out / "index.html").write_text(index, encoding="utf-8")
    return files


def _safe(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text)


def main(argv=None):
    ap = argparse.ArgumentParser(description="证据目录 → 审阅包（单个 HTML）")
    ap.add_argument("runs", nargs="+", type=Path, help="一个或多个证据目录（含 run.json）")
    ap.add_argument("-o", "--out", type=Path, default=Path("site"))
    ap.add_argument("--reviews", type=Path, action="append", default=[],
                    help="已存档的审核记录（reviews.json 或其所在目录），可多次指定")
    args = ap.parse_args(argv)
    for f in build(args.runs, args.out, args.reviews):
        print(f"审阅包：{f}")
    print(f"入口：{args.out / 'index.html'}")


if __name__ == "__main__":
    main()
