"""证据目录 → 多级静态 HTML 报告。报告完全由代码从 run.json / manifest.json 生成，不经过 AI。

    python -m evidence_kit.report out/regression -o site              # 一轮：总览 → 用例详情
    python -m evidence_kit.report out/smoke out/regression -o site    # 多轮：再加一层入口页

一级（总览）：版本、统计、每条用例一行；每个监测点一个圆点，点圆点直接跳到那张截图。
二级（用例）：原始用例原文 ↔ 翻译结果（几步、几个监测点、几处代码、几张截图）；
            按步骤展开，每个监测点「文字说明 | 截图」并排；点图放大，← → 切换，Esc 关闭；
            用例代码可展开，监测点所在行已标出。顶部固定：上一条 / 返回总览 / 下一条。
产物是纯静态文件、相对链接：双击能开，可整目录打包（同时生成 snapshot.zip），放内网静态服务器或 Pages。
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
KIND = {"通过": "pass", "失败": "fail", "出错": "fail", "证据不完整": "warn", "未执行": "skip"}

CSS = """
:root{--bg:#f5f6f8;--card:#fff;--line:#e3e6ea;--text:#1d2129;--muted:#6b7280;--soft:#f0f2f5;
--pass:#16a34a;--pass-bg:#e8f6ee;--fail:#dc2626;--fail-bg:#fdecec;--warn:#b45309;--warn-bg:#fdf3e1;
--skip:#9ca3af;--skip-bg:#f1f2f4;--accent:#2563eb;--accent-bg:#eaf1fe;--hl:#fff7cc}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--line:#2a2f38;--text:#e6e8eb;--muted:#9aa3ae;
--soft:#20242b;--pass-bg:#12301f;--fail-bg:#3a1717;--warn-bg:#3a2a10;--skip-bg:#23262c;--accent:#6ea0ff;--accent-bg:#1b2740;--hl:#3a3413}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.65 -apple-system,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
.top{position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--card) 92%,transparent);backdrop-filter:blur(6px);
border-bottom:1px solid var(--line)}
.top .in{max-width:1240px;margin:0 auto;padding:10px 16px;display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.crumb{display:flex;gap:6px;align-items:center;flex-wrap:wrap;color:var(--muted);font-size:13px}
.crumb b{color:var(--text)}
.pager{display:flex;gap:6px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:4px;border:1px solid var(--line);background:var(--card);color:var(--text);
border-radius:6px;padding:4px 12px;font-size:13px;cursor:pointer;white-space:nowrap}
.btn:hover{background:var(--soft);text-decoration:none} .btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn[aria-disabled=true]{opacity:.4;pointer-events:none}
.wrap{max-width:1240px;margin:0 auto;padding:20px 16px 60px}
.kicker{color:var(--muted);font-size:13px}
h1{font-size:24px;line-height:1.35;margin:4px 0 8px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
h1 .id{font-family:Consolas,monospace;color:var(--muted);font-weight:600}
h2{font-size:17px;margin:28px 0 12px} h3{font-size:13px;color:var(--muted);margin:14px 0 6px;font-weight:600}
.meta{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:2px 18px}
.chip{display:inline-flex;align-items:center;gap:4px;padding:0 9px;border-radius:999px;font-size:12px;line-height:22px;font-weight:600;white-space:nowrap}
.chip::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.chip.pass{color:var(--pass);background:var(--pass-bg)} .chip.fail{color:var(--fail);background:var(--fail-bg)}
.chip.warn{color:var(--warn);background:var(--warn-bg)} .chip.skip{color:var(--skip);background:var(--skip-bg)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.callout{border-radius:10px;padding:12px 16px;margin:12px 0;font-size:13px}
.callout.fail{background:var(--fail-bg);border:1px solid color-mix(in srgb,var(--fail) 35%,transparent)}
.callout.warn{background:var(--warn-bg);border:1px solid color-mix(in srgb,var(--warn) 35%,transparent)}
.callout pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;font:12px/1.5 Consolas,monospace}
.orig pre{margin:0;white-space:pre-wrap;font:inherit;background:var(--soft);border-radius:6px;padding:8px 12px}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:2px 0 10px}
.flow .n{background:var(--soft);border-radius:6px;padding:4px 10px;font-size:13px} .flow .n b{font-size:16px;margin-right:2px}
.flow .arrow{color:var(--muted)}
.map{margin:0;padding-left:20px} .map li{margin:4px 0} .map .cps{display:flex;flex-wrap:wrap;gap:6px;margin-top:3px}
.cplink{display:inline-flex;gap:6px;align-items:center;font-size:12.5px;border:1px solid var(--line);border-radius:6px;padding:1px 8px;color:var(--text)}
.dot{width:9px;height:9px;border-radius:50%;display:inline-block;background:var(--skip)}
.dot.pass{background:var(--pass)} .dot.fail{background:var(--fail)} .dot.warn{background:var(--warn)}
.step{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:14px 0;overflow:hidden}
.stephead{display:flex;gap:12px;align-items:flex-start;padding:12px 16px;background:var(--soft);border-bottom:1px solid var(--line)}
.stephead .num{flex:0 0 auto;width:28px;height:28px;border-radius:50%;background:var(--text);color:var(--card);
display:grid;place-items:center;font-weight:700;font-size:13px}
.stephead .lab{font-size:12px;color:var(--muted)} .stephead .act{font-size:15px;font-weight:600}
.cp{display:grid;grid-template-columns:minmax(260px,1fr) minmax(0,1.6fr);gap:18px;padding:16px;border-top:1px solid var(--line);scroll-margin-top:70px}
.cp:first-of-type{border-top:0} .cp:target{background:var(--hl)}
.cptitle{display:flex;gap:8px;align-items:center;margin-bottom:4px}
.cpid{font:700 15px Consolas,monospace}
.expect{font-size:15px;font-weight:600;margin:2px 0 10px}
dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:13px}
dt{color:var(--muted)} dd{margin:0;word-break:break-all}
dd code{font:12px Consolas,monospace;background:var(--soft);padding:0 4px;border-radius:4px}
.shot{margin:0} .shot button{display:block;width:100%;padding:0;border:1px solid var(--line);border-radius:8px;overflow:hidden;cursor:zoom-in;background:var(--soft)}
.shot img{display:block;width:100%;height:auto}
.shot figcaption{font-size:12px;color:var(--muted);margin-top:4px}
.noshot{display:grid;place-items:center;min-height:140px;border:1px dashed var(--line);border-radius:8px;color:var(--muted);text-align:center;padding:16px}
details.code{margin-top:24px} details.code summary{cursor:pointer;font-weight:600}
.src{margin:10px 0 0;background:var(--soft);border-radius:8px;padding:10px 0;overflow-x:auto;font:12.5px/1.6 Consolas,monospace}
.src div{white-space:pre;padding:0 14px 0 0} .src span.ln{display:inline-block;width:48px;text-align:right;color:var(--muted);padding-right:12px;user-select:none}
.src div.mark{background:var(--hl)} .src i{font-style:normal;color:var(--accent);margin-left:10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:16px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.tile b{display:block;font-size:22px} .tile span{color:var(--muted);font-size:12px}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0 10px}
.toolbar input{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--text);border-radius:6px;padding:4px 10px;min-width:220px}
.seg button{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--card);color:var(--text);padding:4px 12px;cursor:pointer}
.seg button:first-child{border-radius:6px 0 0 6px} .seg button:last-child{border-radius:0 6px 6px 0;border-left:0}
.seg button.on{background:var(--text);color:var(--card)}
.tablewrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:middle}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft)}
tbody tr:last-child td{border-bottom:0} tbody tr:hover{background:var(--soft)}
tr{scroll-margin-top:70px} tr:target{background:var(--hl)!important}
td.id a{font:600 13px Consolas,monospace}
.dots{display:flex;gap:5px;flex-wrap:wrap} .dots a{display:inline-flex} .dots .dot{width:12px;height:12px}
.lb{position:fixed;inset:0;z-index:50;background:rgba(10,12,16,.86);display:grid;grid-template-rows:auto 1fr;padding:12px}
.lb[hidden]{display:none}
.lb .bar{display:flex;justify-content:space-between;align-items:center;color:#fff;gap:8px;padding:0 4px 10px}
.lb .bar .btn{background:#2a2f38;border-color:#3a404b;color:#fff}
.lb .body{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:14px;min-height:0}
.lb .pic{min-height:0;display:grid;place-items:center} .lb .pic img{max-width:100%;max-height:100%;object-fit:contain;border-radius:6px;background:#fff}
.lb aside{background:var(--card);color:var(--text);border-radius:10px;padding:14px 16px;overflow:auto}
@media (max-width:900px){.grid2{grid-template-columns:1fr}.cp{grid-template-columns:1fr}.lb .body{grid-template-columns:1fr;grid-template-rows:1fr auto}.lb aside{max-height:40vh}}
"""

CASE_JS = r"""
const shots = DATA.shots;
const lb = document.getElementById('lb');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
let cur = -1;
function open(i) {
  cur = (i + shots.length) % shots.length;
  const s = shots[cur];
  lb.querySelector('.pic').innerHTML = `<img src="${s.src}" alt="${esc(s.cp)}">`;
  lb.querySelector('.pos').textContent = `${s.cp}　${cur + 1} / ${shots.length}`;
  lb.querySelector('aside').innerHTML =
    `<div class="cptitle"><span class="cpid">${esc(s.cp)}</span><span class="chip ${s.kind}">${esc(s.status)}</span></div>` +
    `<h3>第 ${s.step} 步 · 操作</h3><div>${esc(s.action)}</div>` +
    `<h3>预期</h3><div class="expect">${esc(s.expect)}</div>` +
    `<dl><dt>判定</dt><dd>${esc(s.rule)}</dd><dt>实际</dt><dd>${esc(s.actual)}</dd>` +
    `<dt>截图标注</dt><dd>${esc(s.highlight)}</dd><dt>代码</dt><dd><code>${esc(s.code)}</code></dd>` +
    `<dt>截图哈希</dt><dd><code>${esc(s.sha)}</code></dd></dl>`;
  lb.hidden = false;
  history.replaceState(null, '', '#' + 'cp-' + s.cp);
}
function close() { lb.hidden = true; }
document.querySelectorAll('[data-shot]').forEach(b => b.onclick = () => open(+b.dataset.shot));
lb.querySelector('.prev').onclick = () => open(cur - 1);
lb.querySelector('.next').onclick = () => open(cur + 1);
lb.querySelector('.close').onclick = close;
lb.onclick = e => { if (e.target === lb || e.target.classList.contains('pic')) close(); };
document.addEventListener('keydown', e => {
  if (e.target.closest('input,textarea')) return;
  if (!lb.hidden) {
    if (e.key === 'ArrowLeft') open(cur - 1);
    else if (e.key === 'ArrowRight') open(cur + 1);
    else if (e.key === 'Escape') close();
    return;
  }
  const go = e.key === 'ArrowLeft' ? DATA.prev : e.key === 'ArrowRight' ? DATA.next : null;
  if (go) location.href = go;
});
"""

INDEX_JS = r"""
const rows = [...document.querySelectorAll('tbody tr')];
let mode = 'all', q = '';
function apply() {
  rows.forEach(tr => tr.hidden = (mode === 'bad' && tr.dataset.k === 'pass') ||
    (q && !tr.textContent.toLowerCase().includes(q)));
}
document.querySelectorAll('.seg button').forEach(b => b.onclick = () => {
  mode = b.dataset.f;
  document.querySelectorAll('.seg button').forEach(x => x.classList.toggle('on', x === b));
  apply();
});
document.getElementById('q').oninput = e => { q = e.target.value.trim().toLowerCase(); apply(); };
"""


def chip(outcome: str) -> str:
    return f'<span class="chip {KIND.get(outcome, "skip")}">{E(outcome)}</span>'


def page(title: str, top: str, body: str, data=None, js: str = "") -> str:
    script = ""
    if data is not None:
        payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        script += f"<script>const DATA = {payload};</script>"
    if js:
        script += f"<script>{js}</script>"
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{E(title)}</title><style>{CSS}</style></head><body>"
            f'<header class="top"><div class="in">{top}</div></header>'
            f'<main class="wrap">{body}</main>{script}</body></html>')


def load_run(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    for case in run["cases"]:
        m = run_dir / _safe(case["id"]) / "manifest.json"
        case.update(json.loads(m.read_text(encoding="utf-8")) if m.exists() else {"records": []})
    return run


# ---------------- 二级：用例详情 ----------------

def case_page(run, case, index, prev_c, next_c, home) -> str:
    cid = case["id"]
    records = case.get("records", [])
    code = case.get("code", {})
    refs = {k: f"{code.get('file', '')}:{v}" for k, v in code.get("refs", {}).items()}
    img = f"../img/{_safe(cid)}/"
    shots, shot_index = [], {}
    for r in records:
        if r.get("file"):
            shot_index[r["cp"]] = len(shots)
            shots.append({"src": img + r["file"], "cp": r["cp"], "step": r["step"], "action": r["action"],
                          "expect": r["expect"], "status": r["status"], "kind": KIND.get(r["status"], "skip"),
                          "rule": r.get("rule", ""), "actual": r.get("actual", ""),
                          "highlight": r.get("highlight"), "code": refs.get(r["cp"], ""), "sha": r.get("sha256")})

    prev_href = f"{_safe(prev_c['id'])}.html" if prev_c else None
    next_href = f"{_safe(next_c['id'])}.html" if next_c else None
    back = f"../index.html#{_safe(cid)}"
    top = (f'<nav class="crumb">{_home_link(home, "../../")}<a href="{back}">{E(run["title"])}</a>'
           f'<span>›</span><b>{E(cid)}</b></nav>{_pager(prev_c, next_c, back, prev_href, next_href)}')

    # 原文 ↔ 翻译
    orig = case.get("original") or {}
    orig_html = "".join(f"<h3>{E(k)}</h3><pre>{E(str(v).strip())}</pre>" for k, v in orig.items()) \
        or '<p class="kicker">形式化用例里没有附原文</p>'
    orig_steps = len([s for s in str(orig.get("操作步骤", "")).splitlines() if s.strip()])
    steps = _group_steps(records)
    n_cp = len(case.get("checkpoints", {}))
    n_shot = len(shots)
    n_skip = sum(r["status"] == "未执行" for r in records)
    flow = (f'<div class="flow"><span class="n">原文 <b>{orig_steps or "—"}</b> 步</span><span class="arrow">→</span>'
            f'<span class="n">翻译成 <b>{len(steps)}</b> 步 · <b>{n_cp}</b> 个监测点</span><span class="arrow">→</span>'
            f'<span class="n">代码 <b>{len(refs)}</b> 处检查</span><span class="arrow">→</span>'
            f'<span class="n">截图 <b>{n_shot}</b> 张{f" · 未执行 {n_skip}" if n_skip else ""}</span></div>')
    pre = "".join(f"<li>{E(p)}</li>" for p in case.get("preconditions", [])) or "<li>无</li>"
    mapping = "".join(
        f'<li>{E(s["action"])}<div class="cps">'
        + "".join(f'<a class="cplink" href="#cp-{E(r["cp"])}"><span class="dot {KIND.get(r["status"], "skip")}"></span>'
                  f'{E(r["cp"])} {E(r["expect"])}</a>' for r in s["records"])
        + "</div></li>" for s in steps)
    trans = (f'<div class="card"><h2 style="margin-top:0">翻译成可执行的步骤</h2>{flow}'
             f'<h3>前提条件（已登记，由 fixture 自动建立并确认）</h3><ul class="map">{pre}</ul>'
             f'<h3>步骤 → 监测点</h3><ol class="map">{mapping}</ol></div>')

    # 步骤与证据
    blocks = []
    for s in steps:
        cps = []
        for r in s["records"]:
            k = KIND.get(r["status"], "skip")
            rows = [("判定", E(r.get("rule") or "—")), ("实际", E(r.get("actual") or "—"))]
            if r.get("highlight"):
                rows.append(("截图标注", E(r["highlight"])))
            if refs.get(r["cp"]):
                rows.append(("代码", f'<code>{E(refs[r["cp"]])}</code>'))
            if r.get("sha256"):
                rows.append(("截图", f'{E(r["file"])} · <code title="{E(r["sha256"])}">sha256 {E(r["sha256"][:12])}…</code>'))
            dl = "".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in rows)
            if r.get("file"):
                pic = (f'<figure class="shot"><button data-shot="{shot_index[r["cp"]]}" title="点击放大">'
                       f'<img loading="lazy" src="{img}{E(r["file"])}" alt="{E(r["cp"])} 截图"></button>'
                       f'<figcaption>点击放大，放大后 ← → 切换监测点</figcaption></figure>')
            else:
                pic = '<div class="noshot">未执行<br>前面的监测点已经失败，这一步没有跑到，所以没有截图</div>'
            cps.append(f'<article class="cp" id="cp-{E(r["cp"])}"><div>'
                       f'<div class="cptitle"><span class="cpid">{E(r["cp"])}</span>'
                       f'<span class="chip {k}">{E(r["status"])}</span></div>'
                       f'<div class="expect">{E(r["expect"])}</div><dl>{dl}</dl></div>{pic}</article>')
        blocks.append(f'<section class="step"><div class="stephead"><span class="num">{s["step"]}</span>'
                      f'<div><div class="lab">第 {s["step"]} 步 · 操作</div><div class="act">{E(s["action"])}</div>'
                      f'</div></div>{"".join(cps)}</section>')

    callouts = ""
    if case.get("error"):
        callouts += f'<div class="callout fail"><b>失败信息</b><pre>{E(case["error"])}</pre></div>'
    if case.get("problems"):
        items = "".join(f"<li>{E(p)}</li>" for p in case["problems"])
        callouts += f'<div class="callout warn"><b>证据问题</b><ul>{items}</ul></div>'

    src = _source_block(code)
    env = run.get("env", {})
    body = (f'<div class="kicker">{E(run["title"])} · 第 {index + 1} / {len(run["cases"])} 条</div>'
            f'<h1><span class="id">{E(cid)}</span>{E(case.get("title", ""))}{chip(case["outcome"])}</h1>'
            f'<div class="meta"><span>被测版本 {E(str(env.get("被测版本", "—")))}</span>'
            f'<span>形式化用例 {E(case.get("spec_file", ""))}</span><span>代码 {E(code.get("file", ""))}</span>'
            f'<span>耗时 {case.get("duration", 0):.1f}s</span></div>{callouts}'
            f'<div class="grid2" style="margin-top:18px"><div class="card orig"><h2 style="margin-top:0">原始用例（原文）</h2>'
            f'{orig_html}</div>{trans}</div>'
            f'<h2>步骤与证据（每个监测点一张截图）</h2>{"".join(blocks)}{src}'
            f'<div class="pager" style="justify-content:space-between;margin-top:28px">'
            f'{_pager(prev_c, next_c, back, prev_href, next_href)}</div>')
    lightbox = ('<div class="lb" id="lb" hidden><div class="bar"><span class="pos"></span><span>'
                '<button class="btn prev">← 上一张</button> <button class="btn next">下一张 →</button> '
                '<button class="btn close">关闭 Esc</button></span></div>'
                '<div class="body"><div class="pic"></div><aside></aside></div></div>')
    data = {"shots": shots, "prev": prev_href, "next": next_href}
    return page(f"{cid} {case.get('title', '')}", top, body + lightbox, data, CASE_JS)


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


def _pager(prev_c, next_c, back, prev_href, next_href) -> str:
    p = (f'<a class="btn" href="{prev_href}" title="{E(prev_c["id"])} {E(prev_c.get("title", ""))}">← 上一条 {E(prev_c["id"])}</a>'
         if prev_c else '<a class="btn" aria-disabled="true">← 上一条</a>')
    n = (f'<a class="btn" href="{next_href}" title="{E(next_c["id"])} {E(next_c.get("title", ""))}">下一条 {E(next_c["id"])} →</a>'
         if next_c else '<a class="btn" aria-disabled="true">下一条 →</a>')
    return f'<div class="pager">{p}<a class="btn primary" href="{back}">返回总览</a>{n}</div>'


def _home_link(home, prefix) -> str:
    return f'<a href="{prefix}index.html">全部运行</a><span>›</span>' if home else ""


# ---------------- 一级：这一轮的总览 ----------------

def build_run(run_dir: Path, out: Path, home: bool = False) -> dict:
    run = load_run(run_dir)
    out.mkdir(parents=True, exist_ok=True)
    cases = run["cases"]
    recs = [r for c in cases for r in c.get("records", [])]
    stats = {"用例": len(cases), "通过": sum(c["outcome"] == "通过" for c in cases),
             "未通过": sum(c["outcome"] != "通过" for c in cases), "监测点": len(recs),
             "监测点通过": sum(r["status"] == "通过" for r in recs),
             "截图": sum(1 for r in recs if r.get("file"))}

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
            case_page(run, case, i, prev_c, next_c, home), encoding="utf-8")

    rows = []
    for c in cases:
        cid, href = _safe(c["id"]), f'cases/{_safe(c["id"])}.html'
        dots = "".join(f'<a href="{href}#cp-{E(r["cp"])}" title="{E(r["cp"])} {E(r["status"])}：{E(r["expect"])}">'
                       f'<span class="dot {KIND.get(r["status"], "skip")}"></span></a>' for r in c.get("records", []))
        orig_steps = len([s for s in str((c.get("original") or {}).get("操作步骤", "")).splitlines() if s.strip()])
        n_steps = len({r["step"] for r in c.get("records", [])})
        shots = sum(1 for r in c.get("records", []) if r.get("file"))
        rows.append(
            f'<tr id="{cid}" data-k="{KIND.get(c["outcome"], "skip")}"><td class="id"><a href="{href}">{E(c["id"])}</a></td>'
            f'<td><a href="{href}" style="color:inherit">{E(c.get("title", ""))}</a></td><td>{chip(c["outcome"])}</td>'
            f'<td><div class="dots">{dots}</div></td>'
            f'<td>{orig_steps or "—"} 步 → {n_steps} 步 · {len(c.get("checkpoints", {}))} 个监测点</td>'
            f'<td>{shots} / {len(c.get("checkpoints", {}))}</td><td>{c.get("duration", 0):.1f}s</td></tr>')
    env = "".join(f"<span>{E(k)} {E(str(v))}</span>" for k, v in run.get("env", {}).items())
    tiles = "".join(f'<div class="tile"><b>{v}</b><span>{E(k)}</span></div>' for k, v in stats.items())
    top = (f'<nav class="crumb">{_home_link(home, "../")}<b>{E(run["title"])}</b></nav>'
           + ('<div class="pager"><a class="btn" href="../index.html">← 返回全部运行</a></div>' if home else ""))
    body = (f'<div class="kicker">测试运行总览</div><h1>{E(run["title"])}</h1>'
            f'<div class="meta"><span>开始 {E(run["started"])}</span><span>结束 {E(run["finished"])}</span>'
            f'<span>耗时 {run["seconds"]}s</span>{env}</div><div class="tiles">{tiles}</div>'
            f'<div class="toolbar"><div class="seg"><button class="on" data-f="all">全部 {len(cases)}</button>'
            f'<button data-f="bad">未通过 {stats["未通过"]}</button></div>'
            f'<input id="q" placeholder="按编号或标题筛选"></div>'
            f'<div class="tablewrap"><table><thead><tr><th>编号</th><th>标题</th><th>结果</th>'
            f'<th>监测点（点圆点直达截图）</th><th>原文 → 翻译</th><th>截图 / 监测点</th><th>耗时</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')
    (out / "index.html").write_text(page(run["title"], top, body, None, INDEX_JS), encoding="utf-8")
    return {"title": run["title"], "started": run["started"], "stats": stats}


# ---------------- 入口 ----------------

def build(run_dirs: list[Path], out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
    if len(run_dirs) == 1:
        build_run(run_dirs[0], out)
    else:
        runs = [(d, build_run(d, out / _safe(d.name), home=True)) for d in run_dirs]
        rows = "".join(
            f'<tr><td><a href="{_safe(d.name)}/index.html"><b>{E(s["title"])}</b></a></td><td>{E(s["started"])}</td>'
            f'<td>{chip("通过") if not s["stats"]["未通过"] else chip("失败")}</td>'
            f'<td>{s["stats"]["通过"]} / {s["stats"]["用例"]}</td>'
            f'<td>{s["stats"]["监测点通过"]} / {s["stats"]["监测点"]}</td><td>{s["stats"]["截图"]}</td></tr>'
            for d, s in runs)
        top = '<nav class="crumb"><b>全部运行</b></nav><div class="pager"><a class="btn" href="snapshot.zip">下载离线快照 zip</a></div>'
        body = (f'<div class="kicker">点运行名称进入总览，再点用例编号看原文、步骤和截图</div><h1>测试运行</h1>'
                f'<div class="tablewrap" style="margin-top:16px"><table><thead><tr><th>运行</th><th>开始</th>'
                f'<th>结果</th><th>用例通过</th><th>监测点通过</th><th>截图</th></tr></thead>'
                f'<tbody>{rows}</tbody></table></div>')
        (out / "index.html").write_text(page("测试运行", top, body), encoding="utf-8")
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
    args = ap.parse_args(argv)
    build(args.runs, args.out)
    print(f"报告已生成：{args.out / 'index.html'}")


if __name__ == "__main__":
    main()
