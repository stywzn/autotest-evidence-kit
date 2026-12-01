"""证据目录 → 审阅包（一个自包含的 HTML 文件）。报告完全由代码生成，不经过 AI。

    python -m evidence_kit.report out/regression -o site                        # → site/regression.html
    python -m evidence_kit.report out/smoke out/regression -o site              # 每轮一个文件 + site/index.html
    python -m evidence_kit.report out/regression -o site --reviews reviews.json # 带上存档审核（哈希一致才沿用）
    python -m evidence_kit.report out/regression -o site --per 20               # 一轮 200 条：每 20 条一个审阅包

一轮运行只跑一个套件，对应一个审阅包：图片内嵌，下载后双击就能看、能审。文件里分两层（用 #编号 切换视图）：
  总览  时间、套件、版本，每条用例的运行结果和人工审核
  用例  对应套件条目 → 原文 → 预期与截图 → 人工审核
人工审核以整条用例为单位：通过；或不通过，可以写一段原因（最多 500 字，可不写）。记录绑定这条用例全部截图的 sha256，任何一张变了就要重审。
结论点了就记下（草稿存在浏览器里）；全部审完点「保存审核结果」，下载带审核结论的新审阅包。
文件开头有两段 JSON（#ek-run、#ek-reviews），程序和 AI 直接读这两段就有全部内容。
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
RUN_KIND = {"通过": "pass", "失败": "fail", "出错": "fail", "证据不完整": "warn", "未执行": "skip", "未转化": "fail"}

CSS = """
:root{color-scheme:light;--bg:#f4f5f7;--card:#fff;--line:#e2e5e9;--line2:#eef0f3;--text:#1d2129;--muted:#646a73;--soft:#f7f8fa;
--pass:#137a3a;--pass-bg:#e7f6ec;--fail:#c42b2b;--fail-bg:#fdecec;--warn:#985a00;--warn-bg:#fdf3e1;--skip:#646a73;--skip-bg:#eef0f3;
--pend:#5b46b8;--pend-bg:#efecfb;--accent:#1f5bd8;--accent-bg:#ebf1ff;--hl:#fff6cc;--code:#f6f8fa;--shadow:0 1px 2px rgba(15,20,30,.05)}
*{box-sizing:border-box}
html{scroll-padding-top:64px}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.65 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
button,input,textarea{font:inherit;color:inherit}
[hidden]{display:none!important}
.top{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.96);border-bottom:1px solid var(--line);backdrop-filter:saturate(1.2) blur(6px)}
.top .in{max-width:1400px;margin:0 auto;padding:9px 20px;display:flex;gap:8px 16px;align-items:center;justify-content:space-between;flex-wrap:wrap;min-height:52px}
.crumb{display:flex;gap:8px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:13px;min-width:0}
.crumb b{color:var(--text)}
.actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);background:var(--card);color:var(--text);
border-radius:6px;padding:4px 12px;font-size:13px;cursor:pointer;white-space:nowrap;line-height:22px}
.btn:hover{background:var(--soft);text-decoration:none;border-color:#cfd4da}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff} .btn.primary:hover{background:#1a4fbf}
.btn[aria-disabled=true],.btn:disabled{opacity:.4;pointer-events:none}
.prog{font-size:13px;color:var(--muted);margin-right:4px;white-space:nowrap} .prog b{color:var(--text)}
.linkbtn{border:0;background:none;color:var(--accent);cursor:pointer;padding:0 4px;font-size:13px}
.wrap{max-width:1400px;margin:0 auto;padding:24px 20px 72px}
h1{font-size:23px;line-height:1.35;margin:2px 0 8px;display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}
h1 .id{font:600 20px Consolas,monospace;color:var(--muted)}
h2{font-size:17px;margin:30px 0 10px}
h3{font-size:12.5px;color:var(--muted);margin:12px 0 4px;font-weight:600}
.meta{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:6px 22px;align-items:center}
.meta b{color:var(--text);font-weight:600}
.muted{color:var(--muted);font-size:13px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:0 9px;border-radius:999px;font-size:12px;line-height:22px;font-weight:600;white-space:nowrap}
.chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.chip.pass{color:var(--pass);background:var(--pass-bg)} .chip.fail{color:var(--fail);background:var(--fail-bg)}
.chip.warn{color:var(--warn);background:var(--warn-bg)} .chip.skip{color:var(--skip);background:var(--skip-bg)}
.chip.pending{color:var(--pend);background:var(--pend-bg)}
.pend{color:var(--pend);font-weight:600}
.pair{display:inline-flex;gap:6px;align-items:center} .pair .lab{font-size:12px;color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;box-shadow:var(--shadow)}
.card h2{margin:0 0 6px;font-size:15px}
.callout{border-radius:10px;padding:10px 16px;margin:14px 0 0;font-size:13px}
.callout.fail{background:var(--fail-bg)} .callout.warn{background:var(--warn-bg)} .callout.pending{background:var(--pend-bg)}
.callout details{margin-top:4px} .callout summary{cursor:pointer;color:var(--muted)}
.callout pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;font:12px/1.55 Consolas,monospace}
.signed{display:inline-flex;gap:6px;align-items:center;background:var(--accent-bg);color:var(--accent);border-radius:999px;padding:0 10px;font-size:12px;line-height:24px;font-weight:600}
/* 总览 */
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:18px 0 16px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.tile b{display:block;font-size:22px;line-height:1.25} .tile span{color:var(--muted);font-size:12.5px}
.tile.pass b{color:var(--pass)} .tile.fail b{color:var(--fail)} .tile.warn b{color:var(--warn)} .tile.pending b{color:var(--pend)}
.stats{display:flex;gap:4px 6px;align-items:center;flex-wrap:wrap;margin:18px 0 10px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:6px 8px;box-shadow:var(--shadow)}
.stats .st{display:inline-flex;align-items:baseline;gap:5px;border:1px solid transparent;background:none;border-radius:6px;padding:3px 10px;cursor:pointer;font-size:13px;color:var(--muted)}
.stats .st:hover{background:var(--soft)} .stats .st.on{background:var(--soft);border-color:var(--line);color:var(--text)}
.stats .st b{font-size:17px;color:var(--text)} .stats .st b.pass{color:var(--pass)} .stats .st b.fail{color:var(--fail)}
.stats .st b.warn{color:var(--warn)} .stats .st b.pending{color:var(--pend)}
.stats .grp{font-size:12px;font-weight:600;color:var(--muted);margin-left:10px;padding-left:12px;border-left:1px solid var(--line)}
.stats input{margin-left:auto;border:1px solid var(--line);background:var(--card);border-radius:6px;padding:4px 10px;min-width:200px}
.tablewrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow)}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line2);padding:10px 14px;text-align:left;vertical-align:middle}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft);white-space:nowrap;border-bottom-color:var(--line)}
tbody tr:last-child td{border-bottom:0}
.overview tbody tr{cursor:pointer} .overview tbody tr:hover{background:var(--soft)}
tr.flash,.flash{background:var(--hl)!important}
td.id a{font:600 13px Consolas,monospace;white-space:nowrap}
.empty{padding:28px;text-align:center;color:var(--muted)}
/* 用例 */
code.tc{background:var(--code);border:1px solid var(--line2);border-radius:4px;padding:1px 6px;color:var(--text)}
h2 .muted{font-weight:400;margin-left:8px}
table.map td{vertical-align:top;font-size:13.5px} table.map td.o{background:var(--soft);width:40%}
table.map td div+div{margin-top:3px} table.map td:last-child{white-space:nowrap}
table.map .t{font:600 11.5px Consolas,monospace;color:var(--muted);margin-right:6px}
table.map a.fail{color:var(--fail);font-weight:600}
.steprow .c-text{display:flex;gap:10px;align-items:center}
.cprow.is-skip .c-text{opacity:.6}
.cprow.is-click{background:#f7f9ff} .cprow.is-click .cpid{background:var(--accent-bg);color:var(--accent)}
.cprow.is-toast{background:#fffaf0} .cprow.is-toast .cpid{background:#fef3c7;color:#b45309}
.cprow.is-data{background:#fdf2f2} .cprow.is-data .cpid{background:#fee2e2;color:#b91c1c}
.chain{--cols:minmax(320px,1fr) minmax(0,1.55fr);background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}
.chainhead{position:sticky;top:52px;z-index:5;display:grid;grid-template-columns:var(--cols);background:var(--soft);border-bottom:1px solid var(--line);border-radius:12px 12px 0 0}
.chainhead div{padding:8px 16px;font-size:12px;font-weight:600;color:var(--muted)}
.steprow,.cprow{display:grid;grid-template-columns:var(--cols);border-top:1px solid var(--line2)}
.steprow{background:#fafbfc;border-top:1px solid var(--line)} .chainhead+.steprow{border-top:0}
.steprow .c-text{grid-column:1/3}
.c{padding:14px 16px;min-width:0} .c+.c{border-left:1px solid var(--line2)}
.lbl{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;margin-bottom:4px}
.lbl .chip{margin-left:auto}
.num{flex:0 0 auto;width:22px;height:22px;border-radius:50%;background:var(--text);color:#fff;display:inline-grid;place-items:center;font-weight:700;font-size:12px}
.act{font-size:15px;font-weight:600}
.cpid{font:700 14px Consolas,monospace;color:var(--text)}
.expect{font-size:15px;font-weight:600;line-height:1.5}
.cprow.is-fail{background:#fffafa} .cprow.is-fail .c-text{box-shadow:inset 4px 0 0 var(--fail)}
dl.ra{margin:10px 0 0;display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:13px}
dl.ra dt{color:var(--muted)} dl.ra dd{margin:0;word-break:break-all} dl.ra dd.bad{color:var(--fail);font-weight:600}
code{font:12px Consolas,monospace}
.shot{margin:0} .shot button{display:block;width:100%;padding:0;border:1px solid var(--line);border-radius:8px;overflow:hidden;cursor:zoom-in;background:var(--soft)}
.shot img{display:block;width:100%;height:auto;min-height:60px}
.noshot{display:grid;place-items:center;min-height:120px;border:1px dashed var(--line);border-radius:8px;color:var(--muted);font-size:13px}
/* 人工审核 */
.rvcase{margin-top:26px;border:2px solid var(--line)}
.rvcase.is-pass{border-color:#9fd8b3} .rvcase.is-fail{border-color:#f0aaaa}
.rvhead{display:flex;gap:10px;align-items:center;flex-wrap:wrap} .rvhead b{font-size:16px}
.rvbtns{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.rvbtns .nexttodo{margin-left:auto}
.rvb{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:6px 20px;cursor:pointer;font-size:14px;font-weight:600}
.rvb.ok:hover,.rvb.ok[aria-pressed=true]{border-color:var(--pass);color:var(--pass);background:var(--pass-bg)}
.rvb.ng:hover,.rvb.ng[aria-pressed=true]{border-color:var(--fail);color:var(--fail);background:var(--fail-bg)}
textarea.reason{display:block;width:100%;margin-top:12px;border:1px solid var(--line);border-radius:8px;padding:8px 10px;resize:vertical;min-height:72px}
.bottomnav{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:28px}
/* 浮层 */
.toast{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:80;background:#1d2129;color:#fff;
padding:10px 16px;border-radius:8px;font-size:13px;max-width:min(640px,calc(100% - 32px));box-shadow:0 4px 16px rgba(0,0,0,.25)}
.modal{position:fixed;inset:0;z-index:70;background:rgba(15,20,30,.45);display:grid;place-items:center;padding:16px}
.dlg{background:var(--card);border-radius:12px;padding:20px 22px;width:min(520px,100%);max-height:calc(100vh - 32px);overflow:auto;box-shadow:0 12px 40px rgba(0,0,0,.25)}
.dlg h2{margin:0}
.dlg .tiles{margin:14px 0 4px}
.dlg .rvact{display:flex;gap:8px;align-items:center;margin-top:14px;flex-wrap:wrap} .rverr{color:var(--fail);font-size:13px}
.lb{position:fixed;inset:0;z-index:50;background:rgba(12,14,18,.92);display:grid;grid-template-rows:auto minmax(0,1fr);padding:12px}
.lb .bar{display:flex;justify-content:space-between;align-items:center;color:#fff;gap:8px;padding:0 4px 10px;flex-wrap:wrap}
.lb .bar .btn{background:#2a2f38;border-color:#3a404b;color:#fff}
.lb .body{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:14px;min-height:0}
.lb .pic{min-height:0;display:grid;place-items:center} .lb .pic img{max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#fff}
.lb aside{background:var(--card);border-radius:10px;padding:14px 16px;overflow:auto}
@media (max-width:980px){
.chainhead{display:none}.steprow,.cprow{grid-template-columns:1fr}.steprow .c-text{grid-column:auto}.c+.c{border-left:0;border-top:1px dashed var(--line2)}
.lb .body{grid-template-columns:1fr;grid-template-rows:minmax(0,1fr) auto}.lb aside{max-height:45vh}}
"""

LIGHTBOX = ('<div class="lb" id="lb" hidden><div class="bar"><span class="pos"></span><span class="actions">'
            '<button class="btn" data-lb="prev">← 上一张</button><button class="btn" data-lb="next">下一张 →</button>'
            '<button class="btn" data-lb="close">关闭</button></span></div>'
            '<div class="body"><div class="pic"></div><aside></aside></div></div>'
            '<div class="toast" id="toast" hidden></div>')

FINISH = ('<div class="modal" id="finish" hidden><div class="dlg" role="dialog" aria-labelledby="finishTitle">'
          '<h2 id="finishTitle">保存审核结果</h2><div class="sum"></div>'
          '<div class="rvact"><button class="btn primary" id="doFinish">保存</button>'
          '<button class="btn" id="cancelFinish">取消</button></div></div></div>')

JS = r"""
const PRISTINE = document.documentElement.outerHTML;   // 脚本改动页面之前留一份原样；保存时只替换审核数据
const RUN = JSON.parse(document.getElementById('ek-run').textContent);
const SAVED = JSON.parse(document.getElementById('ek-reviews').textContent);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const KIND = {'通过': 'pass', '失败': 'fail', '出错': 'fail', '证据不完整': 'warn', '未执行': 'skip'};
RUN.cases.forEach(c => {   // 从检测步骤里取出有截图的断言：points 用来绑定审核，shots 用来看大图
  const checks = c.steps.flatMap(s => s.checks.map(k => ({...k, step: s.step, action: s.action})));
  c.shots = checks.filter(k => k.sha256).map(k => ({...k, kind: KIND[k.status] || 'skip'}));
  c.points = c.shots.map(k => ({cp: k.cp, sha: k.sha256}));
});
const CASES = Object.fromEntries(RUN.cases.map(c => [c.id, c]));
const ORDER = RUN.cases.map(c => c.id);
const DRAFT = `ek-draft:${RUN.doc_id}:${SAVED.saved_at || 'new'}`;
// 审核记录以整条用例为单位，绑定这条用例全部截图的 sha256（evidence），任何一张变了就要重审
const evidence = c => Object.fromEntries(c.points.map(p => [p.cp, p.sha]));
const sameEv = (a, b) => JSON.stringify(Object.entries(a || {}).sort()) === JSON.stringify(Object.entries(b || {}).sort());
const store = new Map();
const ui = {choice: {}, reason: {}};
SAVED.reviews.forEach(r => { const c = CASES[r.case]; if (c && sameEv(r.evidence, evidence(c))) store.set(r.case, r); });
let canKeep = true, unsent = false, lastCase = null;

function toast(msg) {
  const t = document.getElementById('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.hidden = true, 4000);
}
const pad = x => String(x).padStart(2, '0');
function now() { const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; }

// ---- 草稿：存在本机浏览器里，审到一半关掉不丢 ----
try {
  localStorage.setItem('ek-probe', '1'); localStorage.removeItem('ek-probe');
  const d = JSON.parse(localStorage.getItem(DRAFT) || 'null');
  if (d && Array.isArray(d.reviews)) {
    store.clear(); d.reviews.forEach(r => { if (CASES[r.case]) store.set(r.case, r); });
    ui.choice = (d.ui && d.ui.choice) || {}; ui.reason = (d.ui && d.ui.reason) || {}; unsent = !!d.unsent;
  }
} catch (e) { canKeep = false; }
function keep() {
  if (!canKeep) return;
  try { localStorage.setItem(DRAFT, JSON.stringify({reviews: [...store.values()], ui, unsent})); } catch (e) { canKeep = false; }
}
window.addEventListener('beforeunload', e => { if (!canKeep && unsent) { e.preventDefault(); e.returnValue = ''; } });
ORDER.forEach(cid => {   // 文件里带的结论 → 页面上的选择
  const r = store.get(cid);
  if (!ui.choice[cid] && r) { ui.choice[cid] = r.verdict === '不通过' ? 'fail' : 'pass'; if (r.reason) ui.reason[cid] = r.reason; }
});

// ---- 状态 ----
const reviewable = c => !c.pending && c.points.length > 0;
function caseState(c) {
  if (!reviewable(c)) return {label: '—', k: 'none'};
  const ch = ui.choice[c.id];
  if (ch === 'pass') return {label: '通过', k: 'pass'};
  if (ch === 'fail') return {label: '不通过', k: 'fail'};
  if (c.stale) return {label: '需重审', k: 'warn'};
  return {label: '未审', k: 'skip'};
}
const done = s => s.k === 'pass' || s.k === 'fail';
const chip = s => s.k === 'none' ? '<span class="muted">—</span>' : `<span class="chip ${s.k}">${esc(s.label)}</span>`;
const todoIds = () => ORDER.filter(id => reviewable(CASES[id]) && !done(caseState(CASES[id])));
function counts() {
  const n = {pass: 0, fail: 0, todo: 0};
  RUN.cases.forEach(c => { const s = caseState(c); if (s.k === 'pass') n.pass++; else if (s.k === 'fail') n.fail++; else if (s.k !== 'none') n.todo++; });
  n.total = n.pass + n.fail + n.todo; return n;
}
function nextTodo(after) {   // 从 after 往后找下一条还没审的，找到底再从头找
  const i0 = after ? ORDER.indexOf(after) : -1;
  for (let k = 1; k <= ORDER.length; k++) {
    const c = CASES[ORDER[(i0 + k) % ORDER.length]];
    if (c.id !== after && reviewable(c) && !done(caseState(c))) return c.id;
  }
  return null;
}

// ---- 审核：点了就记下 ----
function commit(cid) {
  const c = CASES[cid], ch = ui.choice[cid], reason = (ui.reason[cid] || '').trim();
  store.delete(cid);
  if (ch === 'pass' || ch === 'fail')   // 不通过可以不写原因
    store.set(cid, {case: cid, verdict: ch === 'pass' ? '通过' : '不通过', reason: ch === 'pass' ? '' : reason,
                    time: now(), evidence: evidence(c)});
  unsent = true; keep(); render();
}

// ---- 渲染 ----
const EL = {};
RUN.cases.forEach(c => {
  const view = document.querySelector(`.view[data-view="${CSS.escape(c.id)}"]`), box = view.querySelector('.rvcase');
  const q = s => box && box.querySelector(s);
  EL[c.id] = {row: document.querySelector(`tr[data-id="${CSS.escape(c.id)}"]`), view, box, states: view.querySelectorAll('.casestate'),
    ok: q('.rvb.ok'), ng: q('.rvb.ng'), reset: q('.reset'), text: q('textarea'), next: q('.nexttodo'), stale: q('.rvstale')};
});
function render() {
  RUN.cases.forEach(c => {
    const s = caseState(c), el = EL[c.id], ch = ui.choice[c.id];
    el.row.dataset.rv = s.k;
    el.row.querySelector('.rv').innerHTML = chip(s);   // 一级页面只给状态，原因在二级页面
    el.states.forEach(e => e.innerHTML = chip(s));
    if (!el.box) return;
    el.ok.setAttribute('aria-pressed', ch === 'pass'); el.ng.setAttribute('aria-pressed', ch === 'fail');
    el.reset.hidden = !ch; el.text.hidden = ch !== 'fail';
    if (el.text !== document.activeElement) el.text.value = ui.reason[c.id] || '';
    el.box.classList.toggle('is-pass', s.k === 'pass'); el.box.classList.toggle('is-fail', s.k === 'fail');
    el.stale.textContent = s.k === 'warn' ? `上次 ${c.stale.verdict}${c.stale.reason ? '：' + c.stale.reason : ''}（${c.stale.time}），截图已变` : '';
    const nx = nextTodo(c.id);
    el.next.href = nx ? `#${nx}` : '#home'; el.next.textContent = nx ? `下一条未审：${nx} →` : '返回总览';
    el.next.classList.toggle('primary', done(s));
  });
  const n = counts();
  document.getElementById('c-todo').textContent = n.todo;
  document.getElementById('c-rvbad').textContent = n.fail;
  document.getElementById('c-rvpass').textContent = n.pass;
  document.querySelectorAll('.pdone').forEach(e => e.textContent = n.pass + n.fail);
  document.querySelectorAll('.ptotal').forEach(e => e.textContent = n.total);
  const nx = nextTodo(null), go = document.getElementById('goTodo');
  go.hidden = !nx; go.href = nx ? `#${nx}` : '#home'; go.textContent = `下一条未审：${nx} →`;
  document.getElementById('finishBtn').classList.toggle('primary', !nx && unsent && n.total > 0);
  document.getElementById('nokeep').hidden = canKeep;
  applyFilter();
}

// ---- 图片：每张只嵌一份，进到哪条用例才放进页面，离开就拿掉 ----
function imgData(key) {
  const s = document.getElementById('img:' + key);
  return s ? 'data:image/png;base64,' + s.textContent.trim() : '';
}
function showImages(view) {
  document.querySelectorAll('.view img[data-img]').forEach(img => {
    const on = img.closest('.view') === view;
    if (on && !img.getAttribute('src')) img.src = imgData(img.dataset.img);
    else if (!on && img.getAttribute('src')) img.removeAttribute('src');
  });
}

// ---- 保存审核结果：下载新的审阅包，审核结论写在里面（原文件不变） ----
const fin = document.getElementById('finish');
const idLinks = ids => ids.map(id => `<a href="#${esc(id)}" data-go="${esc(id)}">${esc(id)}</a>`).join('、');
function openFinish() {
  const n = counts(), todo = todoIds();
  fin.querySelector('.sum').innerHTML =
    `<div class="tiles"><div class="tile pass"><b>${n.pass}</b><span>通过</span></div>` +
    `<div class="tile fail"><b>${n.fail}</b><span>不通过</span></div><div class="tile warn"><b>${n.todo}</b><span>未审</span></div></div>` +
    (todo.length ? `<div class="callout warn">未审：${idLinks(todo)}</div>` : '');
  fin.querySelectorAll('[data-go]').forEach(a => a.onclick = e => {
    e.preventDefault(); fin.hidden = true; location.hash = a.dataset.go;
    setTimeout(() => EL[a.dataset.go].box && EL[a.dataset.go].box.scrollIntoView({block: 'center'}), 50); });
  fin.hidden = false; document.getElementById('doFinish').focus();
}
function download(text, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], {type: 'text/html'})); a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
function doFinish() {
  const savedAt = now();
  const reviews = ORDER.map(id => store.get(id)).filter(Boolean);
  const payload = JSON.stringify({saved_at: savedAt, reviews}).replace(/</g, '\\u003c');
  const text = '<!doctype html>\n' + PRISTINE.replace(
    /(<script type="application\/json" id="ek-reviews">)[\s\S]*?(<\/script>)/, (m, a, b) => a + payload + b);
  const file = `${RUN.stem}-已审-${savedAt.replace(/\D/g, '').slice(0, 12)}.html`;
  download(text, file);
  unsent = false; keep(); fin.hidden = true; render();
  toast(`已下载：${file}`);
}

// ---- 总览筛选 ----
let mode = 'all', q = '';
function applyFilter() {
  let shown = 0;
  document.querySelectorAll('.overview tbody tr').forEach(tr => {
    const run = tr.dataset.run, rv = tr.dataset.rv;
    const hit = mode === 'all' || (mode === 'runok' && run === 'pass') || (mode === 'runbad' && run !== 'pass') ||
      (mode === 'pending' && tr.dataset.pend === '1') || (mode === 'todo' && (rv === 'skip' || rv === 'warn')) ||
      (mode === 'rvbad' && rv === 'fail') || (mode === 'rvpass' && rv === 'pass');
    tr.hidden = !hit || (q && !tr.textContent.toLowerCase().includes(q));
    if (!tr.hidden) shown++;
  });
  document.getElementById('empty').hidden = shown > 0;
}
document.querySelectorAll('.stats .st').forEach(b => b.onclick = () => {
  mode = b.classList.contains('on') && b.dataset.f !== 'all' ? 'all' : b.dataset.f;   // 再点一次取消筛选
  document.querySelectorAll('.stats .st').forEach(x => x.classList.toggle('on', x.dataset.f === mode)); applyFilter();
});
document.getElementById('q').oninput = e => { q = e.target.value.trim().toLowerCase(); applyFilter(); };
document.querySelectorAll('.overview tbody tr').forEach(tr => tr.onclick = e => {
  if (!(e.target instanceof Element && e.target.closest('a'))) location.hash = tr.dataset.id; });

// ---- 路由：#home、#TC-001、#TC-001/2.1（监测点）、#TC-001/s2（步骤） ----
function route() {
  const [view, cp] = decodeURIComponent(location.hash.slice(1) || 'home').split('/');
  const target = CASES[view] ? view : 'home';
  let shown = null;
  document.querySelectorAll('.view').forEach(v => { v.hidden = v.dataset.view !== target; if (!v.hidden) shown = v; });
  showImages(shown);
  document.title = target === 'home' ? RUN.title : `${target} ${CASES[target].title} · ${RUN.title}`;
  if (target === 'home') {
    const row = lastCase && EL[lastCase].row;
    if (row && !row.hidden) { row.scrollIntoView({block: 'center'}); row.classList.add('flash'); setTimeout(() => row.classList.remove('flash'), 1600); }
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
  const s = lbShots[cur];
  lb.querySelector('.pic').innerHTML = `<img src="${imgData(cid + '/' + s.cp)}" alt="监测点 ${esc(s.cp)} 截图">`;
  lb.querySelector('.pos').textContent = `${cid}　监测点 ${s.cp}　·　${cur + 1} / ${lbShots.length}`;
  lb.querySelector('aside').innerHTML =
    `<div class="lbl"><span class="cpid">${esc(s.cp)}</span><span class="chip ${s.kind}">运行${esc(s.status)}</span></div>` +
    `<h3>步骤 ${s.step} · 操作</h3><div>${esc(s.action)}</div><h3>预期</h3><div class="expect">${esc(s.expect)}</div>` +
    `<dl class="ra"><dt>判定</dt><dd>${esc(s.rule)}</dd><dt>实际</dt><dd class="${s.kind === 'fail' ? 'bad' : ''}">${esc(s.actual)}</dd></dl>`;
  lb.hidden = false;
}
function hideShot() { lb.hidden = true; }
lb.querySelector('[data-lb=prev]').onclick = () => showShot(lbCase, cur - 1);
lb.querySelector('[data-lb=next]').onclick = () => showShot(lbCase, cur + 1);
lb.querySelector('[data-lb=close]').onclick = hideShot;
lb.addEventListener('click', e => { if (e.target === lb || e.target.classList.contains('pic')) hideShot(); });
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !fin.hidden) { fin.hidden = true; return; }
  if ((e.target instanceof Element && e.target.closest('input,textarea')) || e.ctrlKey || e.metaKey || e.altKey || lb.hidden) return;
  if (e.key === 'ArrowLeft') showShot(lbCase, cur - 1);
  else if (e.key === 'ArrowRight') showShot(lbCase, cur + 1);
  else if (e.key === 'Escape') hideShot();
});

// ---- 绑定 ----
document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => showShot(b.dataset.case, +b.dataset.shot));
document.getElementById('finishBtn').onclick = openFinish;
document.getElementById('doFinish').onclick = doFinish;
document.getElementById('cancelFinish').onclick = () => fin.hidden = true;
fin.addEventListener('click', e => { if (e.target === fin) fin.hidden = true; });
ORDER.forEach(cid => {
  const el = EL[cid];
  if (!el.box) return;
  el.ok.onclick = () => { ui.choice[cid] = 'pass'; commit(cid); };
  el.ng.onclick = () => { ui.choice[cid] = 'fail'; commit(cid); el.text.focus(); };
  el.reset.onclick = () => { delete ui.choice[cid]; delete ui.reason[cid]; commit(cid); };
  el.text.oninput = () => { ui.reason[cid] = el.text.value; commit(cid); };
});
if (SAVED.saved_at) { const b = document.getElementById('signed'); b.textContent = `审核已保存 · ${SAVED.saved_at}`; b.hidden = false; }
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


def evidence_of(case: dict) -> dict[str, str]:
    """一条用例的证据：{监测点: 截图 sha256}。审核结论绑定在这上面。"""
    return {r["cp"]: r["sha256"] for r in case.get("records", []) if r.get("file")}


def match_review(reviews: list[dict], case: str, evidence: dict[str, str]) -> dict | None:
    """证据完全一致 → valid（结论有效）；只有针对旧证据的记录 → stale（截图变了，需重审）；都没有 → None。"""
    mine = [r for r in reviews if r.get("case") == case]
    same = [r for r in mine if r.get("evidence") == evidence]
    if same:
        return {**max(same, key=lambda r: r.get("time", "")), "state": "valid"}
    if mine:
        return {**max(mine, key=lambda r: r.get("time", "")), "state": "stale"}
    return None


def run_chip(outcome: str) -> str:
    return f'<span class="chip {RUN_KIND.get(outcome, "skip")}">{E(outcome)}</span>'


PROGRESS = '<span class="prog">已审 <b class="pdone">0</b> / <span class="ptotal">0</span></span>'


# ---------------- 总览 ----------------

def overview_view(run: dict) -> str:
    """一级页面只给状态，不给细节：失败在哪、为什么不通过，都在二级页面里。
    7 个统计数字排成一行，点数字就是筛选。"""
    cases = run["cases"]
    pending = sum(c["outcome"] == "未转化" for c in cases)
    run_ok = sum(c["outcome"] == "通过" for c in cases)
    run_bad = len(cases) - pending - run_ok

    def stat(f, n, label, cls="", nid=""):
        return (f'<button class="st{" on" if f == "all" else ""}" data-f="{f}">'
                f'<b class="{cls}"{f" id={nid}" if nid else ""}>{n}</b>{label}</button>')
    stats = ('<div class="stats">' + stat("all", len(cases), "用例")
             + '<span class="grp">运行</span>' + stat("runok", run_ok, "通过", "pass")
             + stat("runbad", run_bad + pending, "未通过", "fail") + stat("pending", pending, "其中未转化", "pending")
             + '<span class="grp">审核</span>' + stat("rvpass", 0, "通过", "pass", "c-rvpass")
             + stat("rvbad", 0, "不通过", "fail", "c-rvbad") + stat("todo", 0, "未审", "warn", "c-todo")
             + '<input id="q" placeholder="搜索编号或标题"></div>')
    rows = []
    for c in cases:
        took = "—" if c["outcome"] == "未转化" else "%.1fs" % c.get("duration", 0)
        rows.append(
            f'<tr data-id="{E(c["id"])}" data-run="{RUN_KIND.get(c["outcome"], "skip")}" data-pend="{1 if c["outcome"] == "未转化" else 0}">'
            f'<td class="muted">{c.get("pos", "")}</td><td class="id"><a href="#{E(c["id"])}">{E(c["id"])}</a></td>'
            f'<td>{E(c.get("title", ""))}</td><td>{run_chip(c["outcome"])}</td>'
            f'<td class="rv"></td><td class="muted">{took}</td></tr>')
    meta = [f'<span>{E(run["started"])}</span>', f'<span>套件 <b>{E(run.get("suite") or run["title"])}</b></span>']
    meta += [f'<span>{E(k)} <b>{E(str(v))}</b></span>' for k, v in (run.get("versions") or {}).items()]
    return (f'<section class="view" data-view="home"><header class="top"><div class="in">'
            f'<nav class="crumb"><b>{E(run["title"])}</b><span class="signed" id="signed" hidden></span></nav>'
            f'<div class="actions">{PROGRESS}<a class="btn" id="goTodo" href="#home">下一条未审 →</a>'
            f'<button class="btn" id="finishBtn">保存审核结果</button></div></div></header>'
            f'<main class="wrap"><h1>{E(run["title"])}</h1><div class="meta">{"".join(meta)}</div>'
            f'<div class="callout warn" id="nokeep" hidden>浏览器不能保存草稿，关页面前先完成审核。</div>'
            f'{stats}'
            f'<div class="tablewrap"><table class="overview"><thead><tr><th>#</th><th>编号</th><th>标题</th><th>运行结果</th>'
            f'<th>人工审核</th><th>耗时</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            f'<div class="empty" id="empty" hidden>无</div></div></main></section>')


# ---------------- 用例 ----------------

def _testcase(case: dict) -> str:
    """这条用例对应仓库里的哪个 testcase（文件::函数）。"""
    node = re.sub(r"\[.*\]$", "", case.get("nodeid") or "")
    return f'<code class="tc">{E(node)}</code>' if node else '<span class="pend">还没写</span>'


def _mapping(case: dict, steps: dict[int, dict], failed: set) -> str:
    """原文 → 检测步骤：原文每一条翻译成了哪几步、一共几个断言。

    steps = {步骤号: {"action": 操作, "cps": [监测点编号...], "from": [原文第几条...]}}
    """
    cid = case["id"]
    orig = case.get("original") or {}
    items = case.get("original_items") or {}
    ops = {int(k): v for k, v in (items.get("操作步骤") or {}).items()}
    exps = {int(k): v for k, v in (items.get("期望结果") or {}).items()}

    def step_cell(sns):
        if not steps:
            return '<span class="pend">未翻译</span>'
        return "".join(f'<div><a href="#{E(cid)}/s{sn}" class="{"fail" if sn in failed else ""}">步骤 {sn}'
                       f'{" ✘" if sn in failed else ""}</a> {E(steps[sn]["action"])}</div>' for sn in sns) or "—"

    def asserts(sns):
        cps = [cp for sn in sns for cp in steps[sn]["cps"]]
        return f'<b>{len(cps)}</b> <span class="muted">{E("、".join(cps))}</span>' if cps else "—"

    rows = []
    pre_text = str(orig.get("前提条件") or "").strip()
    if pre_text or case.get("preconditions"):
        rows.append(f'<tr><td class="o"><span class="t">前提</span>{E(pre_text).replace(chr(10), "<br>")}</td>'
                    f'<td>{E("；".join(case.get("preconditions") or [])) or "—"}</td><td>—</td></tr>')
    numbers = sorted(set(ops) | set(exps))
    for n in numbers:
        sns = [sn for sn in sorted(steps) if n in steps[sn]["from"]]
        src = ((f'<div><span class="t">操作{n}</span>{E(ops[n])}</div>' if n in ops else "")
               + (f'<div><span class="t">期望{n}</span>{E(exps[n])}</div>' if n in exps else ""))
        rows.append(f'<tr><td class="o">{src}</td><td>{step_cell(sns)}</td><td>{asserts(sns) if steps else "—"}</td></tr>')
    if not numbers:  # 原文没编号：整段对全部步骤
        raw = "".join(f'<div><span class="t">{E(k)}</span>{E(str(v).strip())}</div>' for k, v in orig.items() if k != "前提条件")
        rows.append(f'<tr><td class="o">{raw or "—"}</td><td>{step_cell(sorted(steps))}</td>'
                    f'<td>{asserts(sorted(steps)) if steps else "—"}</td></tr>')
    total = sum(len(s["cps"]) for s in steps.values())
    head = f'<span class="muted">{len(steps)} 个步骤 · {total} 个断言</span>' if steps else ""
    return (f'<h2>原文 → 检测步骤 {head}</h2><div class="tablewrap"><table class="map">'
            f'<thead><tr><th>原文</th><th>检测步骤</th><th>断言</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _nav(cases: list, index: int) -> str:
    prev_c = cases[index - 1] if index > 0 else None
    next_c = cases[index + 1] if index + 1 < len(cases) else None
    return ((f'<a class="btn" href="#{E(prev_c["id"])}" title="{E(prev_c.get("title", ""))}">← {E(prev_c["id"])}</a>'
             if prev_c else '<a class="btn" aria-disabled="true">← 上一条</a>')
            + '<a class="btn" href="#home">返回总览</a>'
            + (f'<a class="btn" href="#{E(next_c["id"])}" title="{E(next_c.get("title", ""))}">{E(next_c["id"])} →</a>'
               if next_c else '<a class="btn" aria-disabled="true">下一条 →</a>'))


def _page(run: dict, case: dict, index: int, body: str) -> str:
    cases = run["cases"]
    cid = case["id"]
    nav = _nav(cases, index)
    ran = case["outcome"] != "未转化"
    return (f'<section class="view" data-view="{E(cid)}" hidden><header class="top"><div class="in">'
            f'<nav class="crumb"><a href="#home">{E(run["title"])}</a><span>›</span><b>{E(cid)}</b></nav>'
            f'<div class="actions">{PROGRESS}{nav}</div></div></header><main class="wrap">'
            f'<div class="muted">第 {case.get("pos", index + 1)} / {run.get("total", len(cases))} 条</div>'
            f'<h1><span class="id">{E(cid)}</span>{E(case.get("title", ""))}</h1>'
            f'<div class="meta"><span class="pair"><span class="lab">运行结果</span>{run_chip(case["outcome"])}</span>'
            + (f'<span class="pair"><span class="lab">人工审核</span><span class="casestate"></span></span>'
               f'<span>耗时 {case.get("duration", 0):.1f}s</span>' if ran else "")
            + f'<span class="pair"><span class="lab">对应 testcase</span>{_testcase(case)}</span>'
            + f'</div>{body}<div class="bottomnav">{nav}</div></main></section>')


def pending_view(run: dict, case: dict, index: int) -> str:
    """未转化的用例：只有原文（或者翻译了还没写代码），没运行，没有截图，不用审。"""
    steps: dict[int, dict] = {}
    for cp, spec in (case.get("checkpoints") or {}).items():
        s = steps.setdefault(spec["step"], {"action": spec["action"], "cps": [], "from": spec.get("from") or []})
        s["cps"].append(cp)
    body = f'<div class="callout fail"><b>未转化，判失败：</b>{E(case.get("stage", ""))}</div>{_mapping(case, steps, set())}'
    return _page(run, case, index, body)


def case_view(run: dict, case: dict, index: int) -> str:
    """顺序：对应套件条目 → 原文 → 预期与截图 → 人工审核。先看完证据，最后才下结论。"""
    if case["outcome"] == "未转化":
        return pending_view(run, case, index)
    cid = case["id"]
    records = case.get("records", [])
    shot_at = {cp: i for i, cp in enumerate(r["cp"] for r in records if r.get("file"))}
    by_step: dict[int, list[dict]] = {}
    for r in records:
        by_step.setdefault(r["step"], []).append(r)
    steps = {sn: {"action": rs[0]["action"], "cps": [r["cp"] for r in rs],
                  "from": case["checkpoints"].get(rs[0]["cp"], {}).get("from") or []} for sn, rs in by_step.items()}
    failed = {sn for sn, rs in by_step.items() if any(RUN_KIND.get(r["status"]) == "fail" for r in rs)}

    rows = []
    for sn in sorted(by_step):
        rows.append(f'<div class="steprow" id="cp-{E(cid)}-s{sn}"><div class="c c-text">'
                    f'<span class="num">{sn}</span><span class="act">{E(steps[sn]["action"])}</span></div></div>')
        for r in by_step[sn]:
            cp = r["cp"]
            k = RUN_KIND.get(r["status"], "skip")
            ra = (f'<dl class="ra"><dt>判定</dt><dd>{E(r.get("rule") or "—")}</dd>'
                  f'<dt>实际</dt><dd class="{"bad" if k == "fail" else ""}">{E(r.get("actual") or "—")}</dd></dl>')
            shot = (f'<figure class="shot"><button data-case="{E(cid)}" data-shot="{shot_at[cp]}" title="看大图">'
                    f'<img loading="lazy" data-img="{E(cid)}/{E(cp)}" alt="监测点 {E(cp)} 截图"></button></figure>'
                    if r.get("file") else '<div class="noshot">未执行</div>')
            kind = r.get("kind", "check")
            lid, chip = {"click": ("操作", "点击"), "toast": ("提示", "toast"),
                         "data": ("数据", "数据核对")}.get(kind, (E(cp), "运行"))
            rows.append(
                f'<article class="cprow is-{k}{"" if kind == "check" else f" is-{kind}"}" id="cp-{E(cid)}-{E(cp)}">'
                f'<div class="c c-text"><div class="lbl"><span class="cpid">{lid}</span>'
                f'<span class="chip {k}">{chip}{E(r["status"])}</span></div>'
                f'<div class="expect">{E(r["expect"])}</div>{ra}</div>'
                f'<div class="c c-shot">{shot}</div></article>')
    chain = (f'<h2>预期与截图</h2><div class="chain"><div class="chainhead"><div>预期</div><div>截图</div></div>'
             f'{"".join(rows)}</div>')

    review = ""
    if any(r.get("file") for r in records):
        review = (f'<div class="card rvcase" id="rv-{E(cid)}" data-case="{E(cid)}">'
                  f'<div class="rvhead"><b>人工审核</b><span class="casestate"></span><span class="rvstale muted"></span></div>'
                  f'<div class="rvbtns"><button class="rvb ok" aria-pressed="false">✓ 通过</button>'
                  f'<button class="rvb ng" aria-pressed="false">✗ 不通过</button>'
                  f'<button class="linkbtn reset" hidden>清除</button>'
                  f'<a class="btn nexttodo" href="#home">下一条未审 →</a></div>'
                  f'<textarea class="reason" rows="3" maxlength="500" placeholder="原因" hidden></textarea></div>')

    callouts = ""
    if case.get("error"):
        bad = next((r for r in records if RUN_KIND.get(r["status"]) == "fail"), None)
        where = (f'失败于 <a href="#{E(cid)}/{E(bad["cp"])}">{E(bad["cp"])}</a>：{E(bad["expect"])}'
                 if bad else "第一个监测点之前出错")
        callouts += (f'<div class="callout fail"><b>{where}</b>'
                     f'<details><summary>原始报错</summary><pre>{E(case["error"])}</pre></details></div>')
    if case.get("problems"):
        callouts += ('<div class="callout warn"><b>证据问题</b><ul>'
                     + "".join(f"<li>{E(p)}</li>" for p in case["problems"]) + "</ul></div>")
    body = f'{callouts}{_mapping(case, steps, failed)}{chain}{review}'
    return _page(run, case, index, body)


# ---------------- 文件 ----------------

HEAD_NOTE = """<!--
evidence-kit 审阅包。给程序和 AI 读：不用看页面，读下面两段 JSON 就有全部内容（截图在文件末尾）。
  #ek-run      运行数据：套件、时间、版本；每条用例的原文、前提、对应 testcase、运行结果，
               检测步骤（操作、来自原文第几条）和每个断言（预期 / 判定 / 实际 / 运行结果 / 截图 sha256）
  #ek-reviews  人工审核：每条用例的结论（通过 / 不通过）、原因、时间；evidence 是这条用例全部截图的 sha256，
               截图变了结论就不算数
  img:用例/监测点   截图 PNG 的 base64（<script type="text/plain">），sha256 和 #ek-run 里的对得上
-->"""


def case_data(c: dict) -> dict:
    """一条用例的完整数据（不含图片）：报告页面和给 AI 读用的是同一份。"""
    records = c.get("records", [])
    checkpoints = c.get("checkpoints") or {}
    steps: dict[int, dict] = {}
    if records:
        for r in records:
            s = steps.setdefault(r["step"], {"step": r["step"], "action": r["action"],
                                             "from": checkpoints.get(r["cp"], {}).get("from") or [], "checks": []})
            s["checks"].append({"cp": r["cp"], "expect": r["expect"], "rule": r.get("rule") or "",
                                "actual": r.get("actual") or "", "status": r["status"],
                                "sha256": r.get("sha256") if r.get("file") else None})
    else:  # 未转化：有形式化步骤就列出来，没有运行结果
        for cp, spec in checkpoints.items():
            s = steps.setdefault(spec["step"], {"step": spec["step"], "action": spec["action"],
                                                "from": spec.get("from") or [], "checks": []})
            s["checks"].append({"cp": cp, "expect": spec["expect"], "rule": "", "actual": "", "status": "未运行",
                                "sha256": None})
    node = re.sub(r"\[.*\]$", "", c.get("nodeid") or "")
    return {"id": c["id"], "title": c.get("title", ""), "testcase": node or None, "outcome": c["outcome"],
            "pending": c.get("stage", "") if c["outcome"] == "未转化" else "", "error": c.get("error"),
            "original": c.get("original") or {}, "preconditions": c.get("preconditions") or [],
            "steps": [steps[k] for k in sorted(steps)]}


def build_doc(run_dir: Path, reviews: list[dict], part: tuple[int, int, int, int] | None = None) -> tuple[str, dict]:
    """一轮运行 → 一个自包含 HTML（审阅包）。每张截图只嵌一份；完整数据放在文件开头。

    part = (第 k 包, 共 n 包, 起, 止)：一轮用例很多时按套件顺序切成几包，每包单独审、单独发；
    条目序号仍按整个套件算（第 23 / 200 条），审核记录按用例编号 + 截图哈希存，几包的结论能合在一起。
    """
    run = load_run(run_dir)
    run["total"] = len(run["cases"])
    for i, c in enumerate(run["cases"], 1):
        c["pos"] = i
    stem = _safe(run_dir.name)
    if part:
        k, n, lo, hi = part
        run["cases"] = run["cases"][lo:hi]
        run["title"] = f'{run["title"]} · 第 {k}/{n} 包（{lo + 1}–{hi} 条）'
        stem = f"{stem}-{k:02d}"
    cases = run["cases"]
    embedded, meta_cases, blobs = [], [], []
    for c in cases:
        for r in c.get("records", []):
            if r.get("file"):
                data = base64.b64encode((run_dir / _safe(c["id"]) / r["file"]).read_bytes()).decode()
                blobs.append(f'<script type="text/plain" id="img:{E(c["id"])}/{E(r["cp"])}">{data}</script>')
        ev = evidence_of(c)
        m = match_review(reviews, c["id"], ev) if ev else None
        if m and m["state"] == "valid":
            embedded.append({k: v for k, v in m.items() if k != "state"})
        meta_cases.append({**case_data(c),
                           "stale": {k: m.get(k, "") for k in ("verdict", "reason", "time")} if m and m["state"] == "stale" else None})
    meta = {"schema": "evidence-kit/review-package@1",
            "doc_id": hashlib.sha1(f'{run["title"]}|{run["started"]}'.encode()).hexdigest()[:12],
            "title": run["title"], "suite": run.get("suite"), "started": run["started"],
            "versions": run.get("versions") or {}, "stem": stem, "cases": meta_cases}
    saved = {"saved_at": "", "reviews": embedded}
    views = overview_view(run) + "".join(case_view(run, c, i) for i, c in enumerate(cases))

    def j(obj):  # 放进 <script> 里的 JSON：把 < 转义，避免提前结束标签
        return json.dumps(obj, ensure_ascii=False, indent=1).replace("<", "\\u003c")

    doc = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">{HEAD_NOTE}'
           f'<title>{E(run["title"])}</title>'
           f'<script type="application/json" id="ek-run">{j(meta)}</script>'
           f'<script type="application/json" id="ek-reviews">{j(saved)}</script>'
           f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light">'
           f'<link rel="icon" href="data:,"><style>{CSS}</style></head><body>'
           f'{views}{LIGHTBOX}{FINISH}{"".join(blobs)}<script>{JS}</script></body></html>')
    ran = [c for c in cases if c["outcome"] != "未转化"]
    ok = sum(c["outcome"] == "通过" for c in ran)
    return doc, {"title": run["title"], "started": run["started"], "total": len(cases), "ran": len(ran), "ok": ok,
                 "pending": len(cases) - len(ran), "shots": len(blobs), "stem": stem}


def build(run_dirs: list[Path], out: Path, review_paths: list[Path] | None = None, per: int = 0) -> list[Path]:
    """每轮出一个审阅包；per > 0 且这一轮用例比 per 多时，按套件顺序每 per 条出一个包。"""
    reviews = load_reviews(review_paths or [])
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    rows, files = [], []
    jobs = []
    for d in run_dirs:
        total = len(json.loads((d / "run.json").read_text(encoding="utf-8"))["cases"])
        if per and total > per:
            n = -(-total // per)
            jobs += [(d, (k + 1, n, k * per, min((k + 1) * per, total))) for k in range(n)]
        else:
            jobs.append((d, None))
    for d, part in jobs:
        doc, s = build_doc(d, reviews, part)
        f = out / f"{s['stem']}.html"
        f.write_text(doc, encoding="utf-8")
        files.append(f)
        size = f.stat().st_size / 1024 / 1024
        extra = f"，{s['pending']} 条未转化" if s["pending"] else ""
        rows.append(f'<tr><td><a href="{f.name}"><b>{E(s["title"])}</b></a></td><td class="muted">{E(s["started"])}</td>'
                    f'<td>{run_chip("通过") if s["ok"] == s["ran"] else run_chip("失败")}　{s["ok"]} / {s["ran"]} 条通过{extra}</td>'
                    f'<td><a class="btn" href="{f.name}">打开</a> <a class="btn" href="{f.name}" download>下载（{size:.1f} MB）</a></td></tr>')
    index = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
             f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light">'
             f'<link rel="icon" href="data:,"><title>测试运行</title><style>{CSS}</style></head><body><main class="wrap"><h1>测试运行</h1>'
             f'<div class="tablewrap" style="margin-top:18px"><table class="overview"><thead><tr><th>运行</th><th>开始</th>'
             f'<th>运行结果</th><th></th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></main></body></html>')
    (out / "index.html").write_text(index, encoding="utf-8")
    return files


def _safe(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text)


def main(argv=None):
    ap = argparse.ArgumentParser(description="证据目录 → 审阅包（单个 HTML）")
    ap.add_argument("runs", nargs="+", type=Path, help="一个或多个证据目录（含 run.json），每个目录是一轮运行")
    ap.add_argument("-o", "--out", type=Path, default=Path("site"))
    ap.add_argument("--reviews", type=Path, action="append", default=[],
                    help="已存档的审核记录（reviews.json 或其所在目录），可多次指定")
    ap.add_argument("--per", type=int, default=0, help="每多少条用例出一个审阅包（默认一轮一个）")
    args = ap.parse_args(argv)
    for f in build(args.runs, args.out, args.reviews, args.per):
        print(f"审阅包：{f}（{f.stat().st_size / 1024 / 1024:.1f} MB）")
    print(f"入口：{args.out / 'index.html'}")


if __name__ == "__main__":
    main()
