"""证据目录 → 审阅包（一个自包含的 HTML 文件）。报告完全由代码生成，不经过 AI。

    python -m evidence_kit.report out/regression -o site                        # → site/regression.html
    python -m evidence_kit.report out/smoke out/regression -o site              # 每轮一个文件 + site/index.html
    python -m evidence_kit.report out/regression -o site --reviews reviews.json # 带上存档审核（哈希一致才沿用）

一轮运行只跑一个套件，对应一个审阅包：图片内嵌，下载后双击就能看、能审。文件里分两层（用 #编号 切换视图）：
  总览  审核进度，每条用例的运行结果和人工审核状态
  用例  原文 → 「文字 | 代码 | 截图」逐条对应 → 最后给审核结论
每条用例只给结论：通过；或不通过，勾出有问题的监测点并写原因（没勾的视为通过）。结论自动记下，不用逐条保存。
全部审完点一次「完成审核」，签名并下载一个新的审阅包，审核结论和签名写在新文件里，发给下一个人即可。
回收用 python -m evidence_kit.reviews。
"""
from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import html
import json
import re
import shutil
import textwrap
from pathlib import Path

E = html.escape
RUN_KIND = {"通过": "pass", "失败": "fail", "出错": "fail", "证据不完整": "warn", "未执行": "skip", "未转化": "pending"}

CSS = """
:root{color-scheme:light;--bg:#f4f5f7;--card:#fff;--line:#e2e5e9;--line2:#eef0f3;--text:#1d2129;--muted:#646a73;--soft:#f7f8fa;
--pass:#137a3a;--pass-bg:#e7f6ec;--fail:#c42b2b;--fail-bg:#fdecec;--warn:#985a00;--warn-bg:#fdf3e1;--skip:#646a73;--skip-bg:#eef0f3;
--accent:#1f5bd8;--accent-bg:#ebf1ff;--hl:#fff6cc;--code:#f6f8fa;--shadow:0 1px 2px rgba(15,20,30,.05);--pend:#5b46b8;--pend-bg:#efecfb}
*{box-sizing:border-box}
html{scroll-padding-top:64px}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.65 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
button,input,textarea{font:inherit;color:inherit}
[hidden]{display:none!important}
.top{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.96);border-bottom:1px solid var(--line);backdrop-filter:saturate(1.2) blur(6px)}
.top .in{max-width:1400px;margin:0 auto;padding:9px 20px;display:flex;gap:8px 16px;align-items:center;justify-content:space-between;flex-wrap:wrap;min-height:52px}
.crumb{display:flex;gap:6px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:13px;min-width:0}
.crumb b{color:var(--text)}
.actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);background:var(--card);color:var(--text);
border-radius:6px;padding:4px 12px;font-size:13px;cursor:pointer;white-space:nowrap;line-height:22px}
.btn:hover{background:var(--soft);text-decoration:none;border-color:#cfd4da}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff} .btn.primary:hover{background:#1a4fbf}
.btn[aria-disabled=true],.btn:disabled{opacity:.4;pointer-events:none}
.prog{font-size:13px;color:var(--muted);margin-right:4px;white-space:nowrap} .prog b{color:var(--text)}
.linkbtn{border:0;background:none;color:var(--accent);cursor:pointer;padding:0 2px;font-size:13px}
.wrap{max-width:1400px;margin:0 auto;padding:24px 20px 72px}
h1{font-size:23px;line-height:1.35;margin:2px 0 8px;display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline}
h1 .id{font:600 20px Consolas,monospace;color:var(--muted)}
h2{font-size:17px;margin:32px 0 6px}
h3{font-size:12.5px;color:var(--muted);margin:12px 0 4px;font-weight:600}
.meta{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center}
.muted{color:var(--muted);font-size:13px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:0 9px;border-radius:999px;font-size:12px;line-height:22px;font-weight:600;white-space:nowrap}
.chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.chip.pass{color:var(--pass);background:var(--pass-bg)} .chip.fail{color:var(--fail);background:var(--fail-bg)}
.chip.warn{color:var(--warn);background:var(--warn-bg)} .chip.skip{color:var(--skip);background:var(--skip-bg)}
.chip.pending{color:var(--pend);background:var(--pend-bg)} .pend{color:var(--pend);font-weight:600}
.pair{display:inline-flex;gap:6px;align-items:center} .pair .lab{font-size:12px;color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;box-shadow:var(--shadow)}
.grid2{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;margin-top:18px}
.card h2{margin:0 0 4px;font-size:15px}
.callout{border-radius:10px;padding:12px 16px;margin:14px 0 0;font-size:13px}
.callout.fail{background:var(--fail-bg)} .callout.warn{background:var(--warn-bg)} .callout.ok{background:var(--pass-bg)}
.callout.pending{background:var(--pend-bg)} .callout details{margin-top:6px} .callout summary{cursor:pointer;color:var(--muted)}
.callout pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;font:12px/1.55 Consolas,monospace}
.howto{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;font-size:13px;margin:0 0 16px}
.howto ol{margin:4px 0 0;padding-left:20px} .howto li{margin:2px 0}
.signed{display:inline-flex;gap:6px;align-items:center;background:var(--accent-bg);color:var(--accent);border-radius:999px;padding:0 10px;font-size:12px;line-height:24px;font-weight:600}
/* 总览 */
.progress{display:flex;gap:10px 14px;align-items:center;flex-wrap:wrap;margin:20px 0 0;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px}
.pbar{flex:1 1 240px;height:10px;border-radius:99px;background:var(--line2);overflow:hidden}
.pbar i{display:block;height:100%;width:0;background:var(--pass);transition:width .3s}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:14px 0 16px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.tile b{display:block;font-size:22px;line-height:1.25} .tile span{color:var(--muted);font-size:12.5px}
.tile.pass b{color:var(--pass)} .tile.fail b{color:var(--fail)} .tile.warn b{color:var(--warn)} .tile.pending b{color:var(--pend)}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0 10px}
.toolbar input{border:1px solid var(--line);background:var(--card);border-radius:6px;padding:4px 10px;min-width:220px}
.seg{display:inline-flex} .seg button{border:1px solid var(--line);background:var(--card);padding:4px 12px;cursor:pointer;font-size:13px;margin-left:-1px}
.seg button:first-child{border-radius:6px 0 0 6px;margin-left:0} .seg button:last-child{border-radius:0 6px 6px 0}
.seg button.on{background:var(--text);color:#fff;border-color:var(--text)}
.tablewrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow)}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line2);padding:10px 14px;text-align:left;vertical-align:middle}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft);white-space:nowrap;border-bottom-color:var(--line)}
tbody tr:last-child td{border-bottom:0}
.overview tbody tr{cursor:pointer} .overview tbody tr:hover{background:var(--soft)}
tr.flash,.flash{background:var(--hl)!important}
td.id a{font:600 13px Consolas,monospace;white-space:nowrap}
td .sub{font-size:12px;color:var(--muted);margin-top:2px}
td .sub.bad{color:var(--fail)}
.empty{padding:28px;text-align:center;color:var(--muted)}
/* 用例：原文 */
.olist{list-style:none;margin:0;padding:0}
.olist li{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:8px;padding:5px 0;border-bottom:1px dashed var(--line2);align-items:baseline}
.olist li:last-child{border-bottom:0}
.olist .n{font:700 12px Consolas,monospace;color:var(--muted);text-align:right}
.olist .cov{font-size:12px;white-space:nowrap} .olist .cov a{margin-left:6px}
.olist .cov.none{color:var(--fail)} .olist .cov a.fail{color:var(--fail);font-weight:600}
.tlist{margin:8px 0 0;padding-left:22px} .tlist li{margin:4px 0} .tlist ul{margin:2px 0 6px;padding-left:18px;font-size:13px}
.suitecard{display:flex;flex-wrap:wrap;gap:6px 20px;align-items:center;margin-top:12px;background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:8px;padding:9px 14px;font-size:13px}
.suitecard .lab{font-size:12px;font-weight:600;color:var(--accent)} .suitecard code{background:var(--code);border-radius:4px;padding:0 5px}
.rawpre{margin:0;white-space:pre-wrap;font:inherit;color:var(--text)}
.prelist{margin:6px 0 0;padding:0;list-style:none} .prelist li{padding:5px 0;border-bottom:1px dashed var(--line2)} .prelist li:last-child{border-bottom:0}
.prelist code{background:var(--code);border:1px solid var(--line2);border-radius:4px;padding:0 5px}
/* 用例：文字 | 代码 | 截图 */
.chain{background:var(--card);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow);margin-top:10px}
.chainhead{position:sticky;top:52px;z-index:5;display:grid;grid-template-columns:var(--cols);background:var(--soft);border-bottom:1px solid var(--line);border-radius:12px 12px 0 0}
.chainhead div{padding:8px 16px;font-size:12px;font-weight:600;color:var(--muted)} .chainhead div b{color:var(--text);margin-right:6px}
.chain{--cols:minmax(320px,1fr) minmax(0,1.55fr)}
.steprow,.cprow{display:grid;grid-template-columns:var(--cols);border-top:1px solid var(--line2)}
.steprow{background:#fafbfc;border-top:1px solid var(--line)} .chainhead+.steprow{border-top:0}
.steprow .c-text{grid-column:1/3}
.c{padding:14px 16px;min-width:0} .c+.c{border-left:1px solid var(--line2)}
.lbl{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;margin-bottom:4px}
.num{flex:0 0 auto;width:22px;height:22px;border-radius:50%;background:var(--text);color:#fff;display:inline-grid;place-items:center;font-weight:700;font-size:12px}
.act{font-size:15px;font-weight:600}
.from{margin-top:8px;font-size:12.5px;color:var(--muted);border-left:3px solid var(--line);padding-left:8px}
.from div{margin:1px 0} .from .t{font:600 11.5px Consolas,monospace;color:var(--muted);margin-right:6px}
.cpid{font:700 14px Consolas,monospace;color:var(--text)}
.cprow.is-fail{background:#fffafa} .cprow.is-fail .c-text{box-shadow:inset 4px 0 0 var(--fail)}
.cprow.is-skip .c-text>*:not(.codeline){opacity:.6}
.failnote{color:var(--fail);font-weight:700;font-size:13px;margin-bottom:4px}
.lbl .chip{margin-left:auto}
.codeline{margin-top:10px;font-size:12.5px} details.codeline summary{cursor:pointer;color:var(--muted);width:max-content;max-width:100%}
details.codeline pre.code{margin-top:6px}
dl.tr{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;margin:6px 0 0;color:var(--muted);font-size:12px} dl.tr dd{margin:0;word-break:break-all}
.expect{font-size:15px;font-weight:600;line-height:1.5}
.runline{margin-top:8px}
pre.code{margin:0;background:var(--code);border:1px solid var(--line2);border-radius:6px;padding:8px 0;overflow-x:auto;font:12.5px/1.6 Consolas,"Courier New",monospace;tab-size:4}
pre.code div{white-space:pre-wrap;overflow-wrap:anywhere;padding:0 12px 0 0;display:grid;grid-template-columns:36px minmax(0,1fr)}
pre.code .ln{color:#9aa1ab;text-align:right;padding-right:10px;user-select:none}
.nocode{font-size:13px;color:var(--muted);background:var(--code);border:1px dashed var(--line);border-radius:6px;padding:8px 12px}
dl.ra{margin:10px 0 0;display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:13px}
dl.ra dt{color:var(--muted)} dl.ra dd{margin:0;word-break:break-all} dl.ra dd.bad{color:var(--fail);font-weight:600}
details.trace{margin-top:8px;font-size:12px;color:var(--muted)} details.trace summary{cursor:pointer;width:max-content}
details.trace dl{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;margin:6px 0 0} details.trace dd{margin:0;word-break:break-all}
code{font:12px Consolas,monospace}
.shot{margin:0} .shot button{display:block;width:100%;padding:0;border:1px solid var(--line);border-radius:8px;overflow:hidden;cursor:zoom-in;background:var(--soft)}
.shot img{display:block;width:100%;height:auto;min-height:60px}
.noshot{display:grid;place-items:center;min-height:140px;border:1px dashed var(--line);border-radius:8px;color:var(--muted);text-align:center;padding:16px;font-size:13px}
.cpreview{margin-top:10px;font-size:13px;display:flex;gap:6px 10px;align-items:center;flex-wrap:wrap}
.flagbox{display:inline-flex;gap:5px;align-items:center;cursor:pointer;color:var(--muted)}
.flagbox:has(input:checked){color:var(--fail);font-weight:600}
input.why{flex:1 1 100%;border:1px solid var(--fail);border-radius:6px;padding:5px 9px;background:#fff}
input.need{border-color:var(--fail);background:#fff8f8}
details.code{margin-top:22px} details.code summary{cursor:pointer;font-weight:600}
details.code pre.code{margin-top:8px;background:var(--card);border-color:var(--line)}
details.code pre.code div.mark{background:var(--hl)} details.code pre.code i{font-style:normal;color:var(--accent);margin-left:12px}
/* 用例：人工审核（放在最后） */
.rvcase{margin-top:28px;border:2px solid var(--line)}
.rvcase.is-pass{border-color:#9fd8b3} .rvcase.is-fail{border-color:#f0aaaa}
.rvhead{display:flex;gap:10px;align-items:center;flex-wrap:wrap} .rvhead b{font-size:16px}
.rvbtns{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.rvb{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:6px 20px;cursor:pointer;font-size:14px;font-weight:600}
.rvb.ok:hover,.rvb.ok[aria-pressed=true]{border-color:var(--pass);color:var(--pass);background:var(--pass-bg)}
.rvb.ng:hover,.rvb.ng[aria-pressed=true]{border-color:var(--fail);color:var(--fail);background:var(--fail-bg)}
.rvpanel{margin-top:12px;border-top:1px solid var(--line2);padding-top:8px}
.rvrow{display:grid;grid-template-columns:minmax(0,1fr);gap:4px;padding:7px 0;border-bottom:1px dashed var(--line2)}
.rvrow label{display:flex;gap:6px;align-items:center;cursor:pointer;font-size:13px}
.rvrow input[type=text]{border:1px solid var(--line);border-radius:6px;padding:5px 9px;margin-left:22px}
.rvhint{color:var(--warn);font-size:13px;margin-top:8px}
.rvnext{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:14px;border-top:1px solid var(--line2);padding-top:12px}
.bottomnav{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:28px}
/* 浮层 */
.toast{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:80;background:#1d2129;color:#fff;
padding:10px 16px;border-radius:8px;font-size:13px;max-width:min(640px,calc(100% - 32px));box-shadow:0 4px 16px rgba(0,0,0,.25)}
.modal{position:fixed;inset:0;z-index:70;background:rgba(15,20,30,.45);display:grid;place-items:center;padding:16px}
.dlg{background:var(--card);border-radius:12px;padding:20px 22px;width:min(560px,100%);max-height:calc(100vh - 32px);overflow:auto;box-shadow:0 12px 40px rgba(0,0,0,.25)}
.dlg h2{margin:0 0 4px}
.dlg .tiles{margin:12px 0}
.dlg label{display:flex;gap:10px;align-items:center;margin:16px 0 4px;font-weight:600}
.dlg input{flex:1;border:1px solid var(--line);border-radius:6px;padding:6px 10px;font-weight:400}
.dlg .rvact{display:flex;gap:8px;align-items:center;margin-top:14px;flex-wrap:wrap} .rverr{color:var(--fail);font-size:13px}
.lb{position:fixed;inset:0;z-index:50;background:rgba(12,14,18,.92);display:grid;grid-template-rows:auto minmax(0,1fr);padding:12px}
.lb .bar{display:flex;justify-content:space-between;align-items:center;color:#fff;gap:8px;padding:0 4px 10px;flex-wrap:wrap}
.lb .bar .btn{background:#2a2f38;border-color:#3a404b;color:#fff}
.lb .keys{font-size:12px;color:#b6bcc6}
.lb .body{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:14px;min-height:0}
.lb .pic{min-height:0;display:grid;place-items:center} .lb .pic img{max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#fff}
.lb aside{background:var(--card);border-radius:10px;padding:14px 16px;overflow:auto}
@media (max-width:980px){.grid2{grid-template-columns:1fr}
.chainhead{display:none}.steprow,.cprow{grid-template-columns:1fr}.steprow .c-text{grid-column:auto}.c+.c{border-left:0;border-top:1px dashed var(--line2)}
.lb .body{grid-template-columns:1fr;grid-template-rows:minmax(0,1fr) auto}.lb aside{max-height:45vh}}
"""

LIGHTBOX = ('<div class="lb" id="lb" hidden><div class="bar"><span class="pos"></span>'
            '<span class="keys">← → 切换　N 标记这个监测点有问题　Esc 关闭</span><span class="actions">'
            '<button class="btn" data-lb="prev">← 上一张</button><button class="btn" data-lb="next">下一张 →</button>'
            '<button class="btn" data-lb="close">关闭</button></span></div>'
            '<div class="body"><div class="pic"></div><aside></aside></div></div>'
            '<div class="toast" id="toast" hidden></div>')

FINISH = ('<div class="modal" id="finish" hidden><div class="dlg" role="dialog" aria-labelledby="finishTitle">'
          '<h2 id="finishTitle">完成审核</h2><div class="sum"></div>'
          '<label>审核人 <input id="signer" placeholder="姓名" autocomplete="name"></label>'
          '<div class="muted">会下载一个新的审阅包，全部审核结论和你的签名都写在里面；原来的文件不变。把新文件发出去即可。</div>'
          '<div class="rvact"><button class="btn primary" id="doFinish">签名并保存</button>'
          '<button class="btn" id="cancelFinish">取消</button><span class="rverr"></span></div></div></div>')

JS = r"""
const PRISTINE = document.documentElement.outerHTML;   // 脚本改动页面之前留一份原样；保存时只替换审核数据
const RUN = JSON.parse(document.getElementById('ek-run').textContent);
const SAVED = JSON.parse(document.getElementById('ek-reviews').textContent);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const K = (c, cp, sha) => `${c}|${cp}|${sha}`;
const CASES = Object.fromEntries(RUN.cases.map(c => [c.id, c]));
const ORDER = RUN.cases.map(c => c.id);
const DRAFT = `ek-draft:${RUN.doc_id}:${SAVED.signed || 'new'}`;
const store = new Map();     // 审核记录：用例 + 监测点 + 截图 sha256 → 结论
const ui = {choice: {}, flag: {}, reason: {}};   // 正在审的状态：每条用例的选择、勾了哪些监测点、写的原因
SAVED.reviews.forEach(r => store.set(K(r.case, r.cp, r.sha256), r));
let canKeep = true, unsent = false, lastCase = null, restored = false;

function toast(msg) {
  const t = document.getElementById('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.hidden = true, 5000);
}
const pad = x => String(x).padStart(2, '0');
function now() { const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; }
const fk = (cid, cp) => `${cid}|${cp}`;

// ---- 草稿：存在本机浏览器里，审到一半关掉不丢 ----
try {
  localStorage.setItem('ek-probe', '1'); localStorage.removeItem('ek-probe');
  const d = JSON.parse(localStorage.getItem(DRAFT) || 'null');
  if (d && Array.isArray(d.reviews)) {
    store.clear(); d.reviews.forEach(r => store.set(K(r.case, r.cp, r.sha256), r));
    Object.assign(ui, d.ui || {}); unsent = !!d.unsent; restored = true;
  }
} catch (e) { canKeep = false; }
function keep() {
  if (!canKeep) return;
  try { localStorage.setItem(DRAFT, JSON.stringify({reviews: [...store.values()], ui, unsent})); } catch (e) { canKeep = false; }
}
window.addEventListener('beforeunload', e => { if (!canKeep && unsent) { e.preventDefault(); e.returnValue = ''; } });

// 已有的结论（文件里带的、草稿里的）→ 页面上的选择
function derive(cid) {
  const c = CASES[cid], recs = c.points.map(p => store.get(K(cid, p.cp, p.sha)));
  if (!c.points.length || recs.some(r => !r)) return;
  if (recs.some(r => r.verdict === '不通过')) {
    ui.choice[cid] = 'fail';
    c.points.forEach((p, i) => { if (recs[i].verdict === '不通过') { ui.flag[fk(cid, p.cp)] = true; ui.reason[fk(cid, p.cp)] = recs[i].reason; } });
  } else ui.choice[cid] = 'pass';
}
ORDER.forEach(cid => { if (!ui.choice[cid]) derive(cid); });

// ---- 审核状态 ----
const flagged = cid => CASES[cid].points.filter(p => ui.flag[fk(cid, p.cp)]);
const failReady = cid => { const f = flagged(cid); return f.length > 0 && f.every(p => (ui.reason[fk(cid, p.cp)] || '').trim()); };
function pointRec(cid, p) {
  const r = store.get(K(cid, p.cp, p.sha));
  if (r) return r;
  if (p.stale) return {verdict: '需重审', old: p.stale};
  return null;
}
function caseState(c) {
  if (c.pending) return {label: '不用审', k: 'skip', note: ''};
  if (!c.points.length) return {label: '无截图可审', k: 'skip', note: '一个监测点都没跑到'};
  if (ui.choice[c.id] === 'fail' && !failReady(c.id))
    return {label: '不通过 · 待写原因', k: 'warn', note: flagged(c.id).length ? '勾选的监测点要写原因' : '勾出有问题的监测点并写原因'};
  const vs = c.points.map(p => (pointRec(c.id, p) || {}).verdict);
  const fail = vs.filter(v => v === '不通过').length, pass = vs.filter(v => v === '通过').length;
  const stale = vs.filter(v => v === '需重审').length, n = c.points.length;
  const unrun = c.unrun ? `另有 ${c.unrun} 个监测点未执行` : '';
  if (fail) return {label: '审核不通过', k: 'fail', note: ''};
  if (pass === n) return {label: '审核通过', k: 'pass', note: unrun};
  if (stale) return {label: '需重审', k: 'warn', note: `${stale} 个监测点的截图变了`};
  return {label: '未审核', k: 'skip', note: unrun};
}
const done = s => s.k === 'pass' || s.k === 'fail';
const chip = s => `<span class="chip ${s.k}">${esc(s.label)}</span>`;
const vchip = r => !r ? '<span class="chip skip">未审核</span>' : r.verdict === '通过' ? '<span class="chip pass">通过</span>'
  : r.verdict === '不通过' ? '<span class="chip fail">有问题</span>' : '<span class="chip warn">需重审</span>';
function counts() {
  const n = {pass: 0, fail: 0, todo: 0, none: 0, pending: []};
  RUN.cases.forEach(c => {
    const s = caseState(c);
    if (!c.points.length) n.none++; else if (s.k === 'pass') n.pass++; else if (s.k === 'fail') n.fail++; else n.todo++;
    if (ui.choice[c.id] === 'fail' && !failReady(c.id)) n.pending.push(c.id);
  });
  n.total = n.pass + n.fail + n.todo; return n;
}
function nextTodo(after) {   // 从 after 往后找下一条还没审的，找到底再从头找
  const i0 = after ? ORDER.indexOf(after) : -1;
  for (let k = 1; k <= ORDER.length; k++) {
    const c = CASES[ORDER[(i0 + k) % ORDER.length]];
    if (c.id !== after && c.points.length && !done(caseState(c))) return c.id;
  }
  return null;
}

// ---- 审核动作：只记结论和原因，改了立刻记下（不用逐条保存）；审核人最后签一次 ----
function put(cid, p, verdict, reason, t) {
  store.set(K(cid, p.cp, p.sha), {case: cid, cp: p.cp, sha256: p.sha, verdict, reason: reason || '', time: t});
}
function commit(cid) {   // 按页面上的选择重写这条用例的记录
  const c = CASES[cid], t = now(), ch = ui.choice[cid];
  c.points.forEach(p => store.delete(K(cid, p.cp, p.sha)));
  if (ch === 'pass') c.points.forEach(p => put(cid, p, '通过', '', t));
  else if (ch === 'fail' && failReady(cid))
    c.points.forEach(p => ui.flag[fk(cid, p.cp)] ? put(cid, p, '不通过', ui.reason[fk(cid, p.cp)].trim(), t) : put(cid, p, '通过', '', t));
  unsent = true; keep(); render();
}
function clearMarks(cid) { CASES[cid].points.forEach(p => { delete ui.flag[fk(cid, p.cp)]; delete ui.reason[fk(cid, p.cp)]; }); }
function choosePass(cid) {
  if (flagged(cid).some(p => (ui.reason[fk(cid, p.cp)] || '').trim()) &&
      !confirm('这条用例有标记为「有问题」的监测点，确定改成通过？')) return;
  ui.choice[cid] = 'pass'; clearMarks(cid); commit(cid); toast(`${cid} 通过`);
}
function chooseFail(cid) {
  ui.choice[cid] = 'fail'; commit(cid);
  const first = document.querySelector(`#rv-${CSS.escape(cid)} .rvrow input[data-role=flag]`);
  if (first && !flagged(cid).length) first.focus();
}
function resetCase(cid) { delete ui.choice[cid]; clearMarks(cid); commit(cid); }
function setFlag(cid, cp, on) {
  const k = fk(cid, cp);
  if (on) { ui.flag[k] = true; ui.choice[cid] = 'fail'; } else { delete ui.flag[k]; delete ui.reason[k]; }
  commit(cid);
}

// ---- 渲染 ----
const EL = {};   // 每条用例要更新的元素，只查一次
RUN.cases.forEach(c => {
  const view = document.querySelector(`.view[data-view="${CSS.escape(c.id)}"]`);
  EL[c.id] = {row: document.querySelector(`tr[data-id="${CSS.escape(c.id)}"]`), view, box: view.querySelector('.rvcase'),
    states: view.querySelectorAll('.casestate'), next: view.querySelector('.nexttodo'),
    sts: Object.fromEntries([...view.querySelectorAll('.cpreview')].map(e => [e.dataset.cp, e.querySelector('.st')])),
    ctl: [...view.querySelectorAll('[data-role]')]};
});
function sync(cid) {   // 两处输入（截图旁、底部审核区）显示同一份状态
  const el = EL[cid], ch = ui.choice[cid];
  el.ctl.forEach(x => {
    const k = x.dataset.k;
    if (x.dataset.role === 'flag') x.checked = !!ui.flag[k];
    else {
      if (x !== document.activeElement) x.value = ui.reason[k] || '';
      if (x.classList.contains('why')) x.hidden = !ui.flag[k]; else x.disabled = !ui.flag[k];
      x.classList.toggle('need', !!ui.flag[k] && !(ui.reason[k] || '').trim());
    }
  });
  if (!el.box || !el.box.querySelector('.rvbtns')) return;
  el.box.querySelector('.rvb.ok').setAttribute('aria-pressed', ch === 'pass');
  el.box.querySelector('.rvb.ng').setAttribute('aria-pressed', ch === 'fail');
  el.box.querySelector('.reset').hidden = !ch && !CASES[cid].points.some(p => store.has(K(cid, p.cp, p.sha)));
  el.box.querySelector('.rvpanel').hidden = ch !== 'fail';
  const s = caseState(CASES[cid]);
  el.box.classList.toggle('is-pass', s.k === 'pass'); el.box.classList.toggle('is-fail', s.k === 'fail');
  el.box.querySelector('.rvhint').textContent = ch === 'fail' && !failReady(cid) ? s.note + '。' : '';
}
function render() {
  const n = counts();
  RUN.cases.forEach(c => {
    const s = caseState(c), el = EL[c.id];
    const issues = c.points.map(p => [p, pointRec(c.id, p)]).filter(([, r]) => r && r.verdict === '不通过');
    el.row.dataset.rv = s.k;
    el.row.querySelector('.rv').innerHTML = chip(s) + (issues.length
      ? `<div class="sub bad">${issues.map(([p, r]) => `${esc(p.cp)}：${esc(r.reason)}`).join('；')}</div>`
      : s.note ? `<div class="sub">${esc(s.note)}</div>` : '');
    el.states.forEach(e => e.innerHTML = chip(s) + (s.note ? ` <span class="muted">${esc(s.note)}</span>` : ''));
    for (const [cp, st] of Object.entries(el.sts)) st.innerHTML = vchip(pointRec(c.id, c.points.find(x => x.cp === cp)));
    if (el.next) {
      const nx = nextTodo(c.id);
      el.next.href = nx ? `#${nx}` : '#home';
      el.next.textContent = nx ? `下一条未审：${nx} →` : '都审完了，回总览签名保存 →';
      el.next.classList.toggle('primary', done(s));
    }
    sync(c.id);
  });
  document.getElementById('t-rv-pass').textContent = n.pass;
  document.getElementById('t-rv-fail').textContent = n.fail;
  document.getElementById('t-rv-todo').textContent = n.todo;
  const reviewed = n.pass + n.fail;
  document.querySelectorAll('.pdone').forEach(e => e.textContent = reviewed);
  document.querySelectorAll('.ptotal').forEach(e => e.textContent = n.total);
  document.querySelector('.pbar i').style.width = n.total ? `${reviewed / n.total * 100}%` : '0';
  const nx = nextTodo(null), go = document.getElementById('goTodo');
  go.hidden = !nx; go.href = nx ? `#${nx}` : '#home';
  go.textContent = reviewed ? `接着审：${nx} →` : `开始审核：${nx} →`;
  document.querySelector('.ptext').textContent = !n.total ? '没有可审的截图'
    : nx ? `已审 ${reviewed} / ${n.total} 条` : `${n.total} 条都审完了`;
  const fin = document.getElementById('finishBtn');
  fin.classList.toggle('primary', reviewed > 0 && unsent);
  fin.textContent = unsent && reviewed ? '完成审核（签名并保存）' : '完成审核';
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

// ---- 完成审核：签一次名，下载新的审阅包（审核结论和签名写在文件里；原文件不变） ----
const fin = document.getElementById('finish'), signer = document.getElementById('signer');
function openFinish() {
  const n = counts();
  fin.querySelector('.sum').innerHTML =
    `<div class="muted">${esc(RUN.title)}　可审 ${n.total} 条${n.none ? `（另有 ${n.none} 条未转化或没有截图，不用审）` : ''}</div><div class="tiles">` +
    `<div class="tile pass"><b>${n.pass}</b><span>通过</span></div><div class="tile fail"><b>${n.fail}</b><span>不通过</span></div>` +
    `<div class="tile warn"><b>${n.todo}</b><span>还没审</span></div></div>` +
    (n.pending.length ? `<div class="callout fail">选了「不通过」但还没写原因：${n.pending.map(id =>
      `<a href="#rv-${esc(id)}" data-go="${esc(id)}">${esc(id)}</a>`).join('、')}。写完才能保存。</div>`
      : n.todo ? `<div class="callout warn">还有 ${n.todo} 条没审。也可以先保存发出去，之后接着审、再保存一份（同一个监测点以最新的结论为准）。</div>`
      : '<div class="callout ok">全部审完了。</div>');
  fin.querySelectorAll('[data-go]').forEach(a => a.onclick = e => {
    e.preventDefault(); fin.hidden = true; location.hash = a.dataset.go;
    setTimeout(() => document.getElementById(`rv-${a.dataset.go}`).scrollIntoView({block: 'center'}), 50); });
  fin.querySelector('.rverr').textContent = '';
  document.getElementById('doFinish').disabled = n.pending.length > 0;
  if (!signer.value) { try { signer.value = localStorage.getItem('ek-reviewer') || ''; } catch (e) {} }
  fin.hidden = false; signer.focus();
}
function download(text, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], {type: 'text/html'})); a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
function doFinish() {
  const name = signer.value.trim();
  if (counts().pending.length) return;
  if (!name) { fin.querySelector('.rverr').textContent = '请填审核人姓名。'; signer.focus(); return; }
  try { localStorage.setItem('ek-reviewer', name); } catch (e) {}
  const signed = now();
  const reviews = RUN.cases.flatMap(c => c.points.map(p => store.get(K(c.id, p.cp, p.sha))).filter(Boolean)
    .map(r => ({...r, reviewer: r.reviewer || name})));   // 新下的结论记在签名人名下；沿用的保留原审核人
  const payload = JSON.stringify({reviewer: name, signed, reviews}).replace(/</g, '\\u003c');
  const text = '<!doctype html>\n' + PRISTINE.replace(
    /(<script type="application\/json" id="ek-reviews">)[\s\S]*?(<\/script>)/, (m, a, b) => a + payload + b);
  const file = `${RUN.stem}-已审-${name.replace(/[\\/:*?"<>|\s]+/g, '_')}-${signed.replace(/\D/g, '').slice(0, 12)}.html`;
  download(text, file);
  unsent = false; keep(); fin.hidden = true; render();
  toast(`已下载「${file}」，审核结论和签名都在这个文件里，把它发出去即可。`);
}

// ---- 总览筛选 ----
let mode = 'all', q = '';
function applyFilter() {
  let shown = 0;
  document.querySelectorAll('.overview tbody tr').forEach(tr => {
    const hit = mode === 'all' || (mode === 'runbad' && !['pass', 'pending'].includes(tr.dataset.run)) ||
      (mode === 'pending' && tr.dataset.run === 'pending') ||
      (mode === 'todo' && tr.dataset.run !== 'pending' && tr.dataset.rv !== 'pass' && tr.dataset.rv !== 'fail') ||
      (mode === 'rvbad' && tr.dataset.rv === 'fail');
    tr.hidden = !hit || (q && !tr.textContent.toLowerCase().includes(q));
    if (!tr.hidden) shown++;
  });
  document.getElementById('empty').hidden = shown > 0;
}
document.querySelectorAll('.seg button').forEach(b => b.onclick = () => {
  mode = b.dataset.f; document.querySelectorAll('.seg button').forEach(x => x.classList.toggle('on', x === b)); applyFilter();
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
  const s = lbShots[cur], p = CASES[cid].points.find(x => x.cp === s.cp), r = pointRec(cid, p);
  lb.querySelector('.pic').innerHTML = `<img src="${imgData(cid + '/' + s.cp)}" alt="监测点 ${esc(s.cp)} 截图">`;
  lb.querySelector('.pos').textContent = `${cid}　监测点 ${s.cp}　·　${cur + 1} / ${lbShots.length}`;
  lb.querySelector('aside').innerHTML =
    `<div class="lbl"><span class="cpid">${esc(s.cp)}</span><span class="chip ${s.kind}">运行${esc(s.status)}</span>${vchip(r)}</div>` +
    `<h3>步骤 ${s.step} · 操作</h3><div>${esc(s.action)}</div><h3>预期</h3><div class="expect">${esc(s.expect)}</div>` +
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
  if (e.key === 'Escape' && !fin.hidden) { fin.hidden = true; return; }
  if ((e.target instanceof Element && e.target.closest('input,textarea')) || e.ctrlKey || e.metaKey || e.altKey || lb.hidden) return;
  if (e.key === 'ArrowLeft') showShot(lbCase, cur - 1);
  else if (e.key === 'ArrowRight') showShot(lbCase, cur + 1);
  else if (e.key === 'Escape') hideShot();
  else if (e.key === 'n' || e.key === 'N') {
    const cp = lbShots[cur].cp; hideShot(); setFlag(lbCase, cp, true);
    const why = document.querySelector(`#cp-${CSS.escape(lbCase)}-${CSS.escape(cp)} input.why`);
    if (why) { why.scrollIntoView({block: 'center'}); why.focus(); }
  }
});

// ---- 绑定 ----
document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => showShot(b.dataset.case, +b.dataset.shot));
document.getElementById('finishBtn').onclick = openFinish;
document.getElementById('doFinish').onclick = doFinish;
document.getElementById('cancelFinish').onclick = () => fin.hidden = true;
signer.addEventListener('keydown', e => { if (e.key === 'Enter') doFinish(); });
fin.addEventListener('click', e => { if (e.target === fin) fin.hidden = true; });
document.querySelectorAll('.rvcase').forEach(box => {
  const cid = box.dataset.case;
  if (!box.querySelector('.rvbtns')) return;
  box.querySelector('.rvb.ok').onclick = () => choosePass(cid);
  box.querySelector('.rvb.ng').onclick = () => chooseFail(cid);
  box.querySelector('.reset').onclick = () => { if (confirm('清除这条用例的审核结论？')) resetCase(cid); };
});
document.querySelectorAll('[data-role=flag]').forEach(cb => cb.onchange = () => {
  const [cid, cp] = cb.dataset.k.split('|'); setFlag(cid, cp, cb.checked);
  if (cb.checked) { const tx = cb.closest('.cpreview, .rvrow').querySelector('[data-role=reason]'); if (tx) tx.focus(); }
});
document.querySelectorAll('[data-role=reason]').forEach(tx => tx.oninput = () => {
  const [cid] = tx.dataset.k.split('|'); ui.reason[tx.dataset.k] = tx.value; commit(cid);
});
if (SAVED.signed) { const b = document.getElementById('signed'); b.textContent = `已签名：${SAVED.reviewer} · ${SAVED.signed}`; b.hidden = false; }
render(); route();
if (SAVED.signed && !restored) setTimeout(() => toast(`这份审阅包由 ${SAVED.reviewer} 在 ${SAVED.signed} 签名保存。`), 300);
else if (restored) setTimeout(() => { const n = counts(); toast(`已接着上次的进度：已审 ${n.pass + n.fail} / ${n.total} 条。`); }, 300);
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


def code_map(code: dict, records: list[dict]) -> tuple[dict, dict]:
    """从用例函数源码里切出每个监测点的「检查语句」和每一步的「操作语句」。

    靠的是框架在收集阶段记下的监测点行号（refs）和 Python 语法树，不靠 AI 和人工标注：
      检查语句  行号落在 refs 上的那条语句（多行调用整条取出）
      操作语句  上一步最后一个检查之后、这一步第一个检查之前的语句
    返回 ({监测点: [(行号, 代码)]}, {步骤号: [(行号, 代码)]})。
    """
    src, start, refs = code.get("source") or "", code.get("start") or 1, code.get("refs") or {}
    src = textwrap.dedent(src)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}, {}
    fn = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))), None)
    if fn is None or not fn.body:
        return {}, {}
    lines = src.splitlines()
    indent = fn.body[0].col_offset

    def seg(stmts):
        out = []
        for a, b in stmts:
            for i in range(a, b + 1):
                text = lines[i - 1]
                out.append((start + i - 1, text[indent:] if text[:indent].strip() == "" else text.strip()))
        return out

    at = {line - start + 1: cp for cp, line in refs.items()}
    step_of = {r["cp"]: r["step"] for r in records}
    checks, actions, pending = {}, {}, []
    for node in fn.body:
        if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) \
                and isinstance(node.value.value, str):
            continue  # 文档字符串
        span = (node.lineno, node.end_lineno)
        cp = next((at[i] for i in range(span[0], span[1] + 1) if i in at), None)
        if cp is None:
            pending.append(span)
            continue
        step = step_of.get(cp)
        if step is not None and step not in actions:
            actions[step] = seg(pending)
            checks[cp] = seg([span])
        else:  # 同一步两个检查之间的语句，算在后一个检查前面
            checks[cp] = seg(pending + [span])
        pending = []
    return checks, actions


def run_chip(outcome: str) -> str:
    return f'<span class="chip {RUN_KIND.get(outcome, "skip")}">{E(outcome)}</span>'


def code_html(snippet: list[tuple[int, str]]) -> str:
    return ('<pre class="code">' + "".join(f'<div><span class="ln">{n}</span><span>{E(t)}</span></div>' for n, t in snippet)
            + "</pre>")


PROGRESS = '<span class="prog">已审 <b class="pdone">0</b> / <span class="ptotal">0</span> 条</span>'


# ---------------- 总览 ----------------

def overview_view(run: dict) -> str:
    cases = run["cases"]
    pending = [c for c in cases if c["outcome"] == "未转化"]
    ran = [c for c in cases if c["outcome"] != "未转化"]
    run_ok = sum(c["outcome"] == "通过" for c in ran)
    rows = []
    for i, c in enumerate(cases, 1):
        sub = ""
        if c["outcome"] == "未转化":
            sub = c.get("stage", "")
        elif c["outcome"] != "通过":
            bad = next((r for r in c.get("records", []) if RUN_KIND.get(r["status"]) == "fail"), None)
            sub = (f'失败于 {bad["cp"]}：{bad["expect"]}' if bad
                   else (c.get("error") or "").strip().splitlines()[0][:80] if c.get("error") else "")
        sub_cls = "sub" if c["outcome"] == "未转化" else "sub bad"
        sub_html = f'<div class="{sub_cls}">{E(sub)}</div>' if sub else ""
        took = "—" if c["outcome"] == "未转化" else "%.1fs" % c.get("duration", 0)
        rows.append(
            f'<tr data-id="{E(c["id"])}" data-run="{RUN_KIND.get(c["outcome"], "skip")}">'
            f'<td class="muted">{i}</td><td class="id"><a href="#{E(c["id"])}">{E(c["id"])}</a></td>'
            f'<td>{E(c.get("title", ""))}</td><td>{run_chip(c["outcome"])}{sub_html}</td>'
            f'<td class="rv"></td><td class="muted">{took}</td></tr>')
    env = "".join(f"<span>{E(k)} {E(str(v))}</span>" for k, v in run.get("env", {}).items() if v)
    suite = (f'<span>套件清单 <code>{E(run["suite_file"])}</code></span>' if run.get("suite_file") else "")
    tiles = (f'<div class="tile"><b>{len(cases)}</b><span>套件里的用例</span></div>'
             f'<div class="tile pass"><b>{run_ok}</b><span>运行通过</span></div>'
             f'<div class="tile fail"><b>{len(ran) - run_ok}</b><span>运行未通过</span></div>'
             f'<div class="tile pending"><b>{len(pending)}</b><span>未转化（没运行）</span></div>'
             f'<div class="tile pass"><b id="t-rv-pass">0</b><span>审核通过</span></div>'
             f'<div class="tile fail"><b id="t-rv-fail">0</b><span>审核不通过</span></div>'
             f'<div class="tile warn"><b id="t-rv-todo">0</b><span>还没审</span></div>')
    return (f'<section class="view" data-view="home"><header class="top"><div class="in">'
            f'<nav class="crumb"><b>{E(run["title"])}</b><span class="signed" id="signed" hidden></span></nav>'
            f'<div class="actions">{PROGRESS}<button class="btn" id="finishBtn">完成审核</button></div></div></header>'
            f'<main class="wrap"><h1>{E(run["title"])}</h1>'
            f'<div class="meta"><span>{E(run["started"])} 开始，耗时 {run["seconds"]}s</span>{suite}{env}</div>'
            f'<div class="callout warn" id="nokeep" hidden>这个浏览器不允许保存草稿：审完之前不要关页面。</div>'
            f'<div class="progress"><b>审核进度</b><div class="pbar"><i></i></div><span class="ptext muted"></span>'
            f'<a class="btn primary" id="goTodo" href="#home">开始审核 →</a></div>'
            f'<div class="tiles">{tiles}</div>'
            f'<div class="howto"><b>怎么审</b><ol>'
            f'<li>点「开始审核」进入第一条。每条从上往下看：对应套件里哪一条 → 原始用例 → 每一步的预期和截图。</li>'
            f'<li>看完在页面最下面选「通过」或「不通过」；不通过就勾出有问题的监测点、写原因（截图旁边也能直接勾）。结论自动记下，不用逐条保存。</li>'
            f'<li>点「下一条未审」继续。中途关掉没关系，用同一个浏览器再打开会接着上次的进度。</li>'
            f'<li>全部审完点右上角「完成审核」，签一次名，下载新的审阅包发出去。「未转化」的用例没运行，不用审。</li></ol></div>'
            f'<div class="toolbar"><div class="seg"><button class="on" data-f="all">全部</button>'
            f'<button data-f="runbad">运行未通过</button><button data-f="pending">未转化</button>'
            f'<button data-f="todo">还没审</button><button data-f="rvbad">审核不通过</button></div>'
            f'<input id="q" placeholder="按编号或标题筛选"></div>'
            f'<div class="tablewrap"><table class="overview"><thead><tr><th>#</th><th>编号</th><th>标题</th><th>运行结果</th>'
            f'<th>人工审核</th><th>耗时</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
            f'<div class="empty" id="empty" hidden>没有符合条件的用例</div></div></main></section>')


# ---------------- 用例 ----------------

def _suite_card(run: dict, case: dict, index: int) -> str:
    """这一页对应套件里的哪一条：套件清单第几条 → 用例编号 → 形式化用例 → 用例代码。"""
    ids = [c["id"] for c in run["cases"]]
    node = re.sub(r"\[.*\]$", "", case.get("nodeid") or "")
    code = (f'<code>{E(node)}</code>' if node else '<span class="pend">还没写</span>')
    spec = f'<code>{E(case.get("spec_file") or "—")}</code>'
    if case["outcome"] == "未转化" and not case.get("checkpoints"):
        spec = '<span class="pend">还没翻译</span>'
    suite = E(run.get("suite_file") or "")
    return (f'<div class="suitecard"><span class="lab">对应套件条目</span>'
            f'<span>套件「{E(run.get("suite") or run["title"])}」第 <b>{ids.index(case["id"]) + 1}</b> / {len(ids)} 条'
            + (f'（<code>{suite}</code>）' if suite else "") + '</span>'
            f'<span>用例 <b>{E(case["id"])}</b></span><span>形式化用例 {spec}</span><span>代码 {code}</span></div>')


def _original_card(case: dict, steps: dict, step_from: dict, failed_steps: set) -> str:
    orig = case.get("original") or {}
    items = case.get("original_items") or {}
    cid = case["id"]
    blocks = []
    for key, text in orig.items():
        numbered = {int(k): v for k, v in (items.get(key) or {}).items()}
        if numbered and steps:
            lis = []
            for n, v in sorted(numbered.items()):
                cov = [sn for sn in sorted(steps) if n in step_from[sn]]
                tag = ("<span class=\"cov\">→" + "".join(
                    f'<a href="#{E(cid)}/s{sn}" class="{"fail" if sn in failed_steps else ""}">步骤{sn}{" ✘" if sn in failed_steps else ""}</a>'
                    for sn in cov) + "</span>" if cov else '<span class="cov none">没被覆盖</span>')
                lis.append(f'<li><span class="n">{n}</span><span>{E(v)}</span>{tag}</li>')
            blocks.append(f'<h3>{E(key)}</h3><ol class="olist">{"".join(lis)}</ol>')
        else:
            blocks.append(f'<h3>{E(key)}</h3><pre class="rawpre">{E(str(text).strip())}</pre>')
    hint = ('<div class="muted">「→ 步骤 n」表示这一条翻译成了第几步，✘ 表示那一步运行失败；运行前已检查每一条都被覆盖。</div>'
            if steps else "")
    return f'<div class="card"><h2>原始用例（原文）</h2>{hint}{"".join(blocks) or "<p class=muted>没有附原文。</p>"}</div>'


def _pre_card(case: dict) -> str:
    fixtures = case.get("fixtures") or {}
    pre = "".join(f'<li>{E(p)}{f" → <code>{E(fixtures[p])}</code>" if fixtures.get(p) else ""}</li>'
                  for p in case.get("preconditions", [])) or "<li>无</li>"
    return (f'<div class="card"><h2>前提条件（翻译后）</h2>'
            f'<div class="muted">每条都在词表里登记过，箭头后面是负责建立它的公共 setup / teardown（fixture），写一次全部用例共用。</div>'
            f'<ul class="prelist">{pre}</ul></div>')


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
    env = run.get("env", {})
    ran = case["outcome"] != "未转化"
    return (f'<section class="view" data-view="{E(cid)}" hidden><header class="top"><div class="in">'
            f'<nav class="crumb"><a href="#home">{E(run["title"])}</a><span>›</span><b>{E(cid)}</b></nav>'
            f'<div class="actions">{PROGRESS}{nav}</div></div></header><main class="wrap">'
            f'<div class="muted">第 {index + 1} / {len(cases)} 条</div>'
            f'<h1><span class="id">{E(cid)}</span>{E(case.get("title", ""))}</h1>'
            f'<div class="meta"><span class="pair"><span class="lab">运行结果</span>{run_chip(case["outcome"])}</span>'
            + (f'<span class="pair"><span class="lab">人工审核</span><span class="casestate"></span></span>'
               f'<span>被测版本 {E(str(env.get("被测版本", "—")))}</span><span>耗时 {case.get("duration", 0):.1f}s</span>'
               if ran else "")
            + f'</div>{_suite_card(run, case, index)}{body}<div class="bottomnav">{nav}</div></main></section>')


def pending_view(run: dict, case: dict, index: int) -> str:
    """未转化的用例：只有原文（或者只有形式化步骤），没运行，没有截图，不用审。"""
    cps = case.get("checkpoints") or {}
    steps: dict[int, list] = {}
    for cp, spec in cps.items():
        steps.setdefault(spec["step"], []).append((cp, spec))
    translated = ""
    if steps:
        translated = ('<div class="card" style="margin-top:16px"><h2>形式化步骤（已翻译，代码还没写）</h2><ol class="tlist">'
                      + "".join(f'<li><b>{E(items[0][1]["action"])}</b><ul>'
                                + "".join(f'<li><code>{E(cp)}</code> {E(sp["expect"])}</li>' for cp, sp in items)
                                + "</ul></li>" for _, items in sorted(steps.items())) + "</ol></div>")
    body = (f'<div class="callout pending"><b>这条用例还没转化：{E(case.get("stage", ""))}。</b>'
            f'套件里照常列出，这一轮没有运行，所以没有截图，也不用审。转化完成后下一轮会自动跑。</div>'
            f'<div class="grid2">{_original_card(case, {}, {}, set())}{_pre_card(case)}</div>{translated}')
    return _page(run, case, index, body)


def case_view(run: dict, case: dict, index: int) -> str:
    """顺序：对应套件条目 → 原文 → 每一步的预期和截图（逐条对应）→ 审核结论。先看完证据，最后才下结论。"""
    if case["outcome"] == "未转化":
        return pending_view(run, case, index)
    cid = case["id"]
    records = case.get("records", [])
    code = case.get("code", {})
    lines = code.get("refs", {})
    checks_code, actions_code = code_map(code, records)
    shot_at = {cp: i for i, cp in enumerate(r["cp"] for r in records if r.get("file"))}
    steps: dict[int, list[dict]] = {}
    for r in records:
        steps.setdefault(r["step"], []).append(r)
    step_from = {sn: case["checkpoints"].get(rs[0]["cp"], {}).get("from") or [] for sn, rs in steps.items()}
    failed_steps = {sn for sn, rs in steps.items() if any(RUN_KIND.get(r["status"]) == "fail" for r in rs)}

    items = case.get("original_items") or {}
    ops = {int(k): v for k, v in (items.get("操作步骤") or {}).items()}
    exps = {int(k): v for k, v in (items.get("期望结果") or {}).items()}
    fname = code.get("file", "").split("/")[-1]
    rows = []
    for sn in sorted(steps):
        recs = steps[sn]
        src = "".join((f'<div><span class="t">操作{n}</span>{E(ops[n])}</div>' if n in ops else "")
                      + (f'<div><span class="t">期望{n}</span>{E(exps[n])}</div>' if n in exps else "")
                      for n in step_from[sn])
        act = actions_code.get(sn)
        where = (f'<details class="codeline"><summary>对应代码：{E(fname)} 第 {act[0][0]} 行</summary>{code_html(act)}</details>'
                 if act else '<div class="codeline muted">对应代码：没有单独的操作语句（操作写在检查里，或由前提条件完成）</div>')
        rows.append(
            f'<div class="steprow" id="cp-{E(cid)}-s{sn}"><div class="c c-text">'
            f'<div class="lbl"><span class="num">{sn}</span>步骤 {sn} · 操作</div><div class="act">{E(recs[0]["action"])}</div>'
            + (f'<div class="from">{src}</div>' if src else "") + f'{where}</div></div>')
        for r in recs:
            cp = r["cp"]
            k = RUN_KIND.get(r["status"], "skip")
            snippet = checks_code.get(cp)
            ra = (f'<dl class="ra"><dt>判定</dt><dd>{E(r.get("rule") or "—")}</dd>'
                  f'<dt>实际</dt><dd class="{"bad" if k == "fail" else ""}">{E(r.get("actual") or "—")}</dd></dl>')
            where = (f'<details class="codeline"><summary>对应代码：{E(fname)} 第 {lines.get(cp, "—")} 行'
                     + (f' · 截图 {E(r["file"])}' if r.get("file") else "") + '</summary>'
                     + (code_html(snippet) if snippet else "")
                     + (f'<dl class="tr"><dt>sha256</dt><dd><code>{E(r["sha256"])}</code></dd>'
                        f'<dt>标注</dt><dd>{E(r.get("highlight") or "—")}</dd></dl>' if r.get("file") else "")
                     + '</details>')
            if r.get("file"):
                key = f"{E(cid)}|{E(cp)}"
                shot = (f'<figure class="shot"><button data-case="{E(cid)}" data-shot="{shot_at[cp]}" title="点击看大图">'
                        f'<img loading="lazy" data-img="{E(cid)}/{E(cp)}" alt="监测点 {E(cp)} 截图"></button></figure>'
                        f'<div class="cpreview" data-cp="{E(cp)}"><span class="st"></span>'
                        f'<label class="flagbox"><input type="checkbox" data-role="flag" data-k="{key}">这个监测点有问题</label>'
                        f'<input type="text" class="why" data-role="reason" data-k="{key}" hidden '
                        f'placeholder="哪里有问题（必填），例如：框错了元素 / 预期写错 / 判定不该只看「可见」"></div>')
            else:
                shot = '<div class="noshot">未执行，没有截图<br>前面的监测点已经失败，这一条没有跑到</div>'
            flag = {"fail": '<div class="failnote">✘ 在这里失败</div>', "skip": ""}.get(k, "")
            rows.append(
                f'<article class="cprow is-{k}" id="cp-{E(cid)}-{E(cp)}">'
                f'<div class="c c-text">{flag}<div class="lbl"><span class="cpid">{E(cp)}</span>监测点 · 预期'
                f'<span class="chip {k}">运行{E(r["status"])}</span></div>'
                f'<div class="expect">{E(r["expect"])}</div>{ra}{where}</div>'
                f'<div class="c c-shot">{shot}</div></article>')
    chain = (f'<h2>逐条对应：预期 → 截图</h2><div class="muted">一行一个监测点：左边是翻译后的预期和判定结果，右边是这一条检查截的图。'
             f'每个监测点恰好一次检查、一张截图（运行前后框架都核对过），对应的代码行写在左下角，点开能看。'
             f'这些内容全部由代码从用例文件和运行记录生成。</div>'
             f'<div class="chain"><div class="chainhead"><div><b>文字</b>原文 → 翻译后的步骤和预期 → 判定</div>'
             f'<div><b>截图</b>这一条检查截的图</div></div>{"".join(rows)}</div>')

    points = [r for r in records if r.get("file")]
    checklist = "".join(
        f'<div class="rvrow"><label><input type="checkbox" data-role="flag" data-k="{E(cid)}|{E(r["cp"])}">'
        f'<code>{E(r["cp"])}</code> {E(r["expect"])}</label>'
        f'<input type="text" data-role="reason" data-k="{E(cid)}|{E(r["cp"])}" disabled '
        f'placeholder="哪里有问题（必填）"></div>' for r in points)
    review = (f'<div class="card rvcase" id="rv-{E(cid)}" data-case="{E(cid)}">'
              f'<div class="rvhead"><b>人工审核</b><span class="casestate"></span></div>'
              f'<div class="muted" style="margin-top:4px">看完上面的原文和截图再下结论：监测点找得对不对、判定合不合理。'
              f'和运行通过与否无关，运行失败的用例也可以「通过」（失败成立、证据正确）。</div>'
              + (f'<div class="rvbtns"><button class="rvb ok" aria-pressed="false">✓ 通过</button>'
                 f'<button class="rvb ng" aria-pressed="false">✗ 不通过</button>'
                 f'<button class="linkbtn reset" hidden>清除结论</button></div>'
                 f'<div class="rvpanel" hidden><div class="muted">勾出有问题的监测点并写原因，没勾的视为通过。</div>{checklist}'
                 f'<div class="rvhint"></div></div>' if points else
                 '<div class="muted" style="margin-top:8px">没有截图，无法审核。</div>')
              + '<div class="rvnext"><span class="muted">结论自动记下，不用单独保存；全部审完在总览签一次名。</span>'
                '<a class="btn nexttodo" href="#home">下一条未审 →</a></div></div>')

    callouts = ""
    if case.get("error"):
        bad = next((r for r in records if RUN_KIND.get(r["status"]) == "fail"), None)
        where = (f'在监测点 <a href="#{E(cid)}/{E(bad["cp"])}">{E(bad["cp"])}</a>（{E(bad["expect"])}）失败。'
                 if bad else "在第一个监测点之前就出错了。")
        callouts += (f'<div class="callout fail"><b>运行失败：</b>{where}'
                     f'<details><summary>原始报错</summary><pre>{E(case["error"])}</pre></details></div>')
    if case.get("problems"):
        callouts += ('<div class="callout warn"><b>证据问题</b><ul>'
                     + "".join(f"<li>{E(p)}</li>" for p in case["problems"]) + "</ul></div>")
    body = (f'{callouts}<div class="grid2">{_original_card(case, steps, step_from, failed_steps)}{_pre_card(case)}</div>'
            f'{chain}{review}')
    return _page(run, case, index, body)


# ---------------- 文件 ----------------

def build_doc(run_dir: Path, reviews: list[dict]) -> tuple[str, dict]:
    """一轮运行 → 一个自包含 HTML（审阅包）。每张截图只嵌一份。"""
    run = load_run(run_dir)
    cases = run["cases"]
    embedded, meta_cases, blobs = [], [], []
    for c in cases:
        points = []
        for r in c.get("records", []):
            if not r.get("file"):
                continue
            data = base64.b64encode((run_dir / _safe(c["id"]) / r["file"]).read_bytes()).decode()
            blobs.append(f'<script type="text/plain" id="img:{E(c["id"])}/{E(r["cp"])}">{data}</script>')
            m = match_review(reviews, c["id"], r["cp"], r["sha256"])
            if m and m["state"] == "valid":
                embedded.append({k: v for k, v in m.items() if k != "state"})
            points.append({"cp": r["cp"], "sha": r["sha256"],
                           "stale": {k: m.get(k, "") for k in ("verdict", "reviewer", "time")} if m and m["state"] == "stale" else None})
        shots = [{"cp": r["cp"], "step": r["step"], "action": r["action"], "expect": r["expect"],
                  "rule": r.get("rule", ""), "actual": r.get("actual", ""), "status": r["status"],
                  "kind": RUN_KIND.get(r["status"], "skip")}
                 for r in c.get("records", []) if r.get("file")]
        meta_cases.append({"id": c["id"], "title": c.get("title", ""), "outcome": c["outcome"], "points": points,
                           "pending": c.get("stage", "") if c["outcome"] == "未转化" else "",
                           "unrun": sum(1 for r in c.get("records", []) if not r.get("file")),
                           "expects": {r["cp"]: r["expect"] for r in c.get("records", [])}, "shots": shots})
    meta = {"doc_id": hashlib.sha1(f'{run["title"]}|{run["started"]}'.encode()).hexdigest()[:12],
            "title": run["title"], "started": run["started"], "stem": _safe(run_dir.name), "cases": meta_cases}
    saved = {"reviewer": "", "signed": "", "reviews": embedded}
    views = overview_view(run) + "".join(case_view(run, c, i) for i, c in enumerate(cases))

    def j(obj):  # 放进 <script> 里的 JSON：把 < 转义，避免提前结束标签
        return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")

    doc = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light">'
           f'<link rel="icon" href="data:,"><title>{E(run["title"])}</title><style>{CSS}</style></head><body>'
           f'{views}{LIGHTBOX}{FINISH}'
           f'<script type="application/json" id="ek-run">{j(meta)}</script>'
           f'<script type="application/json" id="ek-reviews">{j(saved)}</script>'
           f'{"".join(blobs)}<script>{JS}</script></body></html>')
    ran = [c for c in cases if c["outcome"] != "未转化"]
    ok = sum(c["outcome"] == "通过" for c in ran)
    return doc, {"title": run["title"], "started": run["started"], "total": len(cases), "ran": len(ran), "ok": ok,
                 "pending": len(cases) - len(ran), "shots": len(blobs)}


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
        extra = f"，另有 {s['pending']} 条未转化" if s["pending"] else ""
        rows.append(f'<tr><td><a href="{f.name}"><b>{E(s["title"])}</b></a></td><td class="muted">{E(s["started"])}</td>'
                    f'<td>{run_chip("通过") if s["ok"] == s["ran"] else run_chip("失败")}　{s["ok"]} / {s["ran"]} 条通过{extra}</td>'
                    f'<td><a class="btn" href="{f.name}">打开</a> <a class="btn" href="{f.name}" download>下载（{size:.1f} MB）</a></td></tr>')
    index = (f'<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
             f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light">'
             f'<link rel="icon" href="data:,"><title>测试运行</title><style>{CSS}</style></head><body><main class="wrap"><h1>测试运行</h1>'
             f'<div class="muted">一轮运行只跑一个套件，生成一个审阅包（单个 HTML，图片内嵌）。下载后用浏览器打开，逐条给结论，'
             f'全部审完点「完成审核」签一次名，得到新的审阅包发出去。这里列的是 CI 里互相独立的几轮运行，'
             f'「注入缺陷」那一轮故意改坏了被测系统，用来展示失败时报告的样子。</div>'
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
    args = ap.parse_args(argv)
    for f in build(args.runs, args.out, args.reviews):
        print(f"审阅包：{f}（{f.stat().st_size / 1024 / 1024:.1f} MB）")
    print(f"入口：{args.out / 'index.html'}")


if __name__ == "__main__":
    main()
