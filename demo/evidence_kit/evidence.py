"""监测点证据：断言、高亮截图、校验截图，三件事绑成一个调用。

用例代码只写 ev.check / ev.check_url / ev.check_data，第一个参数是监测点编号（"步骤.序号"，
来自形式化用例）。每个监测点恰好一张截图，文件名由编号决定（2.1 → 02-01.png）。
截图时机、滚动、高亮、哈希，以及「截图里到底有没有框、框是不是画在元素上」都在这里做，
写代码的人（或 AI）绕不开，也不用操心。
"""
from __future__ import annotations

import hashlib
import html
import io
import shutil
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import Locator, expect

PASS, FAIL, ACT = (22, 163, 74), (220, 38, 38), (31, 91, 216)
CURRENT: "Evidence | None" = None  # 正在跑的用例的证据收集器（步骤层的 press() 用它留点击证据）
# 这几种高亮方式算「截图里确实标出了重点」
GOOD_HIGHLIGHTS = ("元素框", "顶层框", "横幅")

def _shown(check):
    """文字 / 包含 / 输入值：预期说的是「页面上显示」，所以先要看得见。
    Playwright 的 to_have_text 不管元素可不可见，隐藏着的文字也会判通过（demo 里 TC-008 就这样假通过过）。"""
    def run(loc, v):
        expect(loc.first).to_be_visible()
        check(loc, v)
    return run


_ASSERT = {
    "visible": lambda loc, v: expect(loc).to_be_visible() if v else expect(loc).to_be_hidden(),
    "text": _shown(lambda loc, v: expect(loc).to_have_text(v)),
    "contains": _shown(lambda loc, v: expect(loc).to_contain_text(v)),
    "value": _shown(lambda loc, v: expect(loc).to_have_value(v)),
    "count": lambda loc, v: expect(loc).to_have_count(v),
}

# 「判定」由代码按固定句式生成，和断言一一对应，不让人或 AI 自由发挥
_RULE = {
    "visible": lambda v: "可见" if v else "不存在或不可见",
    "text": lambda v: f"文字等于「{v}」",
    "contains": lambda v: f"文字包含「{v}」",
    "value": lambda v: f"输入值等于「{v}」",
    "count": lambda v: f"数量等于 {v}",
}


def _actual(kind: str, locator: Locator) -> str:
    """「实际」由代码从页面上读出来，和判定放在一起，评审一眼能比。"""
    try:
        if kind == "count":
            return str(locator.count())
        if locator.count() == 0:
            return "找不到元素"
        first = locator.first
        if kind == "visible":
            return "可见" if first.is_visible() else "不可见"
        if kind == "value":
            return f"「{first.input_value(timeout=500)}」"
        return f"「{' '.join(first.inner_text(timeout=500).split())}」"
    except Exception:  # noqa: BLE001
        return "读取不到"

# 等字体加载完、等页面上有限次的动画/过渡播完（最多 3 秒），截到的才是稳定状态
_SETTLE = """async el => {
  await el.ownerDocument.fonts?.ready;
  const finite = el.ownerDocument.getAnimations()
    .filter(a => a.effect?.getTiming().iterations !== Infinity);
  await Promise.race([
    Promise.all(finite.map(a => a.finished.catch(() => {}))),
    new Promise(r => setTimeout(r, 3000))]);
}"""

# 滚到视口中间（躲开吸顶头部），查遮挡，再用 outline 画框：outline 不占布局，不会把页面挤歪
_MARK = """(el, a) => {
  el.scrollIntoView({block: 'center', inline: 'center'});
  const r = el.getBoundingClientRect();
  const cx = Math.min(Math.max(r.left + r.width / 2, 0), innerWidth - 1);
  const cy = Math.min(Math.max(r.top + r.height / 2, 0), innerHeight - 1);
  const hit = document.elementFromPoint(cx, cy);
  const occluded = !!hit && !el.contains(hit) && !hit.contains(el);
  const top = hit ? hit.tagName.toLowerCase() + (hit.id ? '#' + hit.id : '') : '';
  el.dataset.evOld = el.style.cssText;
  el.style.outline = `4px solid ${a.color}`;
  el.style.outlineOffset = '2px';
  const tag = document.createElement('div');
  tag.className = '__ev';
  tag.textContent = a.label;
  const y = r.bottom + 40 > innerHeight ? r.top - 36 : r.bottom + 10;
  Object.assign(tag.style, {position: 'fixed', left: Math.max(0, r.left - 6) + 'px',
    top: Math.min(Math.max(y, 0), innerHeight - 26) + 'px', background: a.color, color: '#fff',
    font: '13px/20px sans-serif', padding: '2px 8px', zIndex: 2147483647,
    pointerEvents: 'none', whiteSpace: 'nowrap'});
  document.documentElement.appendChild(tag);
  return {occluded, top};
}"""

_UNMARK = """el => {
  el.style.cssText = el.dataset.evOld || '';
  delete el.dataset.evOld;
  el.ownerDocument.querySelectorAll('.__ev').forEach(n => n.remove());
}"""

# 元素框被祖先的 overflow 裁掉时，在主文档最上层按元素坐标再画一个框
_OVERLAY = """a => {
  const box = document.createElement('div');
  box.className = '__ev';
  Object.assign(box.style, {position: 'fixed', left: (a.x - 6) + 'px', top: (a.y - 6) + 'px',
    width: (a.w + 12) + 'px', height: (a.h + 12) + 'px', border: `4px solid ${a.color}`,
    boxSizing: 'border-box', zIndex: 2147483647, pointerEvents: 'none'});
  const tag = document.createElement('div');
  tag.className = '__ev';
  tag.textContent = a.label;
  Object.assign(tag.style, {position: 'fixed', left: Math.max(0, a.x - 6) + 'px',
    top: Math.min(a.y + a.h + 10, innerHeight - 26) + 'px', background: a.color, color: '#fff',
    font: '13px/20px sans-serif', padding: '2px 8px', zIndex: 2147483647, pointerEvents: 'none'});
  document.documentElement.append(box, tag);
}"""

# 点击之前装上：监听 body 子树里新出现的提示条（AntD message 这类只活几秒，等后面的 ev.check 再看就晚了）
_TOAST_LISTEN = """() => {
  if (window.__ekToasts) { window.__ekToasts.length = 0; return; }  // 每次点击前清空，只记这一次点击后的
  window.__ekToasts = [];
  const SEL = '[role="alert"], .ant-message, .ant-notification, .el-message, .el-notification, .toast, [class*="toast"], [class*="message"]';
  const grab = (n) => {
    if (!(n instanceof Element)) return;
    const els = [...(n.matches(SEL) ? [n] : []), ...n.querySelectorAll(SEL)];
    for (const el of els) {
      const text = (el.innerText || '').trim().slice(0, 200);
      if (!text) continue;
      const r = el.getBoundingClientRect();
      if (!window.__ekToasts.some(t => t.text === text))
        window.__ekToasts.push({text, x: r.x, y: r.y, w: r.width, h: r.height});
    }
  };
  new MutationObserver(muts => muts.forEach(m => m.addedNodes.forEach(grab)))
    .observe(document.body, {subtree: true, childList: true});
}"""

# 没有可框的元素（元素不存在 / 期望它不存在 / 数量 / 地址类检查）：顶部横幅写清楚检查了什么
_BANNER = """a => {
  const d = document.createElement('div');
  d.className = '__ev';
  d.textContent = a.label;
  Object.assign(d.style, {position: 'fixed', left: '8px', top: '8px', background: a.color,
    color: '#fff', font: '14px/22px sans-serif', padding: '3px 10px', borderRadius: '4px',
    zIndex: 2147483647, boxShadow: '0 1px 4px rgba(0,0,0,.3)'});
  document.documentElement.appendChild(d);
}"""

_CLEAR = "() => document.querySelectorAll('.__ev').forEach(n => n.remove())"


class Evidence:
    """一条用例的证据收集器。由插件的 ev fixture 按形式化用例创建，用例代码里直接用。

    checkpoints: {"2.1": {"step": 2, "action": 操作, "expect": 预期}}，来自形式化用例。
    """

    def __init__(self, page, outdir: Path, checkpoints: dict[str, dict]):
        self.page = page
        self.outdir = outdir
        self.checkpoints = checkpoints
        self.records: list[dict] = []
        self._seq = 0
        self._positive_ok = False  # 已有通过的正向检查才允许做否定检查（visible=False / count=0）
        self._toasts: list[dict] = []  # press(expect_toast=True) 在点击瞬间记下的短命提示
        shutil.rmtree(outdir, ignore_errors=True)  # 不让上一次的旧截图混进来
        outdir.mkdir(parents=True, exist_ok=True)

    # ---- 点击留证 ----

    def press(self, locator: Locator, name: str, *, timeout: float = 10000, expect_toast: bool = False):
        """点击：点之前把要点的元素框出来截一张（蓝框「点击【name】」），再点。

        点完之后页面变成什么样，由紧跟着的 ev.check 截图确认（一次点击 = 点击时一张 + 点击后一张）。
        元素找不到 / 不唯一 / 不可点 → 截一张红图（横幅写清楚），整条用例判失败，不往下假装执行。
        记在下一个还没检查的监测点所在的步骤里（cp 记作「步骤.a序号」）。
        expect_toast=True：点击之前装好监听，点击后出现的短命提示（toast）一出现就截图、记下文字，
        之后用 ev.check_toast 判定（toast 消失了也能判）。
        """
        nxt = next((c for c in self.checkpoints if c not in {r["cp"] for r in self.records}), None)
        step = self.checkpoints[nxt]["step"] if nxt else max(s["step"] for s in self.checkpoints.values())
        self._seq += 1
        cp = f"{step}.a{self._seq}"
        page = locator.page

        def ready():
            expect(locator).to_have_count(1, timeout=timeout)
            expect(locator).to_be_visible(timeout=timeout)
            expect(locator).to_be_enabled(timeout=timeout)
        error = _run_any(ready)
        handle = None if error else _handle(locator)
        if not error and handle is None:
            error = "元素在截图前消失了"
        why = _why_not(locator) if error else ""
        color = FAIL if error else ACT
        css = "rgb(%d,%d,%d)" % color
        label = f"点击【{name}】" + (f"  ✘ {why}" if error else "")
        highlight = "横幅"
        if handle is None:
            page.evaluate(_BANNER, {"color": css, "label": label})
            png = _snap(page)
            page.evaluate(_CLEAR)
            highlight = "横幅（找不到要点的元素）"
        else:
            handle.evaluate(_SETTLE)
            info = handle.evaluate(_MARK, {"color": css, "label": label})
            box = handle.bounding_box()
            png = _snap(page)
            handle.evaluate(_UNMARK)
            highlight = "元素框" if box and _frame_seen(png, box, color) else None
            if highlight is None and box:
                page.evaluate(_OVERLAY, {"x": box["x"], "y": box["y"], "w": box["width"],
                                         "h": box["height"], "color": css, "label": label})
                png = _snap(page)
                page.evaluate(_CLEAR)
                highlight = "顶层框" if _frame_seen(png, box, color) else "截图里找不到高亮框"
            if info["occluded"]:
                highlight = f"被遮挡（最上层是 {info['top']}），截图里看不到这个元素"
        if not error:
            if expect_toast:
                page.evaluate(_TOAST_LISTEN)  # 监听要在点击之前装好， toast 一出现就能抓到
            error = _run_any(lambda: locator.click(timeout=timeout))
        name_file = f"{step:02d}-a{self._seq:02d}.png"
        (self.outdir / name_file).write_bytes(png)
        spec = self.checkpoints[nxt] if nxt else {"action": "（收尾）"}
        self.records.append({
            "cp": cp, "kind": "click", "step": step, "action": spec["action"],
            "expect": f"点击【{name}】（点击前截图，蓝框是要点的元素）",
            "rule": "要点的元素唯一、可见、可点", "actual": "已点击" if not error else (f"{why}：{error}" if why else error),
            "status": "失败" if error else "通过", "error": error,
            "file": name_file, "sha256": hashlib.sha256(png).hexdigest(), "highlight": highlight,
        })
        if error:
            raise AssertionError(f"点击【{name}】失败：{error}")
        if expect_toast:
            self._record_toasts(page, step)

    def _record_toasts(self, page, step: int):
        """点击后等 toast：一出现就把它框出来截图，文字留给 ev.check_toast 判定。

        这类提示只活几秒（AntD message 约 3 秒），等后面的 ev.check 再看早就没了（KH136 实测）。
        """
        deadline = time.monotonic() + 3.0
        seen = []
        while time.monotonic() < deadline and not seen:
            seen = page.evaluate("() => window.__ekToasts || []")
            if not seen:
                time.sleep(0.05)
        name_file = f"{step:02d}-t{self._seq:02d}.png"
        if not seen:
            page.evaluate(_BANNER, {"color": "rgb(%d,%d,%d)" % FAIL,
                                    "label": "点击后 3 秒内没有出现提示（toast）"})
            png = _snap(page)
            page.evaluate(_CLEAR)
            (self.outdir / name_file).write_bytes(png)
            self.records.append({"cp": f"{step}.t{self._seq}", "kind": "toast", "step": step,
                                 "action": "点击后的提示", "expect": "点击后出现提示（toast）",
                                 "rule": "点击后 3 秒内出现提示", "actual": "没有出现",
                                 "status": "失败", "error": "没有出现提示",
                                 "file": name_file, "sha256": hashlib.sha256(png).hexdigest(),
                                 "highlight": "横幅"})
            return
        time.sleep(0.3)  # 等可能紧跟的第二条（比如「正在保存」→「已保存」）
        seen = page.evaluate("() => window.__ekToasts || []")
        first = seen[0]
        page.evaluate(_OVERLAY, {"x": first["x"], "y": first["y"], "w": first["w"],
                                 "h": first["h"], "color": "rgb(%d,%d,%d)" % ACT,
                                 "label": "提示（toast）"})
        png = _snap(page)
        page.evaluate(_CLEAR)
        (self.outdir / name_file).write_bytes(png)
        known = {t["text"] for t in self._toasts}
        for t in seen:
            if t["text"] not in known:
                self._toasts.append({"text": t["text"], "file": name_file})
        self.records.append({"cp": f"{step}.t{self._seq}", "kind": "toast", "step": step,
                             "action": "点击后的提示", "expect": "点击后出现提示（toast）",
                             "rule": "出现瞬间截图，文字留给 ev.check_toast 判定",
                             "actual": "；".join(t["text"] for t in seen),
                             "status": "通过", "error": None,
                             "file": name_file, "sha256": hashlib.sha256(png).hexdigest(),
                             "highlight": "顶层框"})

    # ---- 三种监测点 ----

    def check(self, cp: str, locator: Locator, *, focus: Locator | None = None, **want):
        """页面元素：先断言（Playwright 自带等待），再高亮截图；失败也截，截完再抛。

        want 只能给一个：visible / text / contains / value / count。
        focus：要框出来的元素和断言对象不是同一个时用（例如数行数时框住整个表格）。
        """
        self._begin(cp)
        if len(want) != 1 or next(iter(want)) not in _ASSERT:
            raise TypeError(f"ev.check 需要且只能给一个期望：{' / '.join(_ASSERT)}")
        (kind, value), = want.items()
        error = _run(lambda: _ASSERT[kind](locator, value))
        # 否定检查（visible=False / count=0）必须跟在已通过的正向检查之后：
        # 前一步失败了、页面根本不对，「X 不存在」照样成立（DeepSeek 钻过的假绿）
        negative = (kind == "visible" and value is False) or (kind == "count" and value == 0)
        if negative and not self._positive_ok:
            error = ("否定检查（验证某物不存在）之前，要先通过一个正向检查："
                     "否则前一步失败了、页面根本不对，「X 不存在」照样成立")
        banner = focus is None and (kind == "count" or (kind == "visible" and not value))
        note = ""
        if banner:
            note = (f"数量 {value}" if not error else "数量不符") if kind == "count" else \
                   ("已不存在" if not error else "仍然存在")
        self._shoot(cp, focus or locator, error, rule=_RULE[kind](value), actual=_actual(kind, locator),
                    banner_only=banner, note=note)
        if error is None and not negative:
            self._positive_ok = True
        self._end(cp, error)

    def check_url(self, cp: str, page, pattern, *, focus: Locator | None = None):
        """页面地址（跳转类）：断言 URL；截图上用横幅写出实际地址，给了 focus 就同时框住它。"""
        self._begin(cp)
        error = _run(lambda: expect(page).to_have_url(pattern))
        note = "地址不符" if error else "地址正确"
        shown = getattr(pattern, "pattern", pattern)
        url = page.url if len(page.url) <= 60 else "…" + page.url[-60:]
        self._shoot(cp, focus or page.locator("body"), error, rule=f"地址匹配 {shown}", actual=url,
                    banner_only=focus is None, note=note)
        if error is None:
            self._positive_ok = True
        self._end(cp, error)

    def check_data(self, cp: str, title: str, rows: list[dict], match, count: int = 1):
        """非页面操作（用例库 / 数据库 / 接口）：把查到的数据渲染成表格，高亮命中的行再截图。

        截图像素里带醒目水印「非界面证据」：这是渲染出来的数据表格，不是被测系统的界面，
        报告里也单列一类（kind="data"），不会和界面截图混着看。
        """
        self._begin(cp)
        hits = [i for i, r in enumerate(rows) if match(r)]
        error = None if len(hits) == count else f"期望命中 {count} 行，实际 {len(hits)} 行"
        if count == 0 and not self._positive_ok:  # 和页面检查一样：否定检查前要先有通过的正向检查
            error = ("否定检查（验证某物不存在）之前，要先通过一个正向检查："
                     "否则前一步失败了，「不存在」照样成立")
        page = self.page.context.new_page()
        try:
            page.set_content(_table(title, rows, hits))
            target = page.locator("tr.hit").first if len(hits) == 1 else page.locator("table")
            self._shoot(cp, target, error, rule=f"「{title}」中符合条件的行数等于 {count}",
                        actual=f"{len(hits)} 行")
            self.records[-1]["kind"] = "data"
        finally:
            page.close()
        if error is None and count != 0:
            self._positive_ok = True
        self._end(cp, error)

    def check_toast(self, cp: str, *, contains: str):
        """短命提示（toast）：用 press(..., expect_toast=True) 在点击瞬间记下的文本判定。

        toast 消失之后也能判——文字和「出现瞬间」的截图在点击时已经留下了，
        「toast 检查前那次点击不许等待」这种要人记的规矩不需要了。
        """
        self._begin(cp)
        hit = next((t for t in self._toasts if not t.get("used") and contains in t["text"]), None)
        if hit is not None:
            hit["used"] = True
            spec = self.checkpoints[cp]
            f = self.outdir / hit["file"]
            self.records.append({
                "cp": cp, "kind": "check", "step": spec["step"], "action": spec["action"],
                "expect": spec["expect"], "rule": f"提示（toast）包含「{contains}」",
                "actual": f"「{hit['text']}」", "status": "通过", "error": None,
                "file": hit["file"],
                "sha256": hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None,
                "highlight": "顶层框"})
            self._positive_ok = True
            self._end(cp, None)
            return
        seen = "；".join(t["text"] for t in self._toasts) or "（没有出现任何提示）"
        error = (f"没有出现包含「{contains}」的提示（toast）；出现过的：{seen}。"
                 f"toast 要由 press(..., expect_toast=True) 在点击瞬间记录")
        self._shoot(cp, self.page.locator("body"), error, rule=f"提示（toast）包含「{contains}」",
                    actual=seen, banner_only=True, note="没有出现这样的提示")
        self._end(cp, error)

    def capture_failure(self, message: str):
        """用例在两个监测点之间出错（按钮点不到、页面崩了）：给下一个没跑到的监测点截一张红图，
        写清楚卡在哪。仍然是一个监测点一张图，不多出一张「过程图」。由插件在 teardown 调用。"""
        if any(r["status"] == "失败" for r in self.records):
            return  # 失败发生在某个监测点上，那张红图已经有了
        done = {r["cp"] for r in self.records}
        cp = next((c for c in self.checkpoints if c not in done), None)
        if cp is None or self.page.is_closed():
            return
        try:
            self._shoot(cp, self.page.locator("body"), f"没走到这个监测点：{message}",
                        rule="（未到达）", actual=f"前面的操作出错：{message[:120]}",
                        banner_only=True, note="前面的操作出错，没走到这里")
        except Exception:  # noqa: BLE001  页面已经不可用，就只在清单里标「未执行」
            pass

    # ---- 内部 ----

    def _begin(self, cp):
        if cp not in self.checkpoints:
            raise AssertionError(f"监测点 {cp} 不在这条用例的形式化描述里（specs/*.yaml）")
        if any(r["cp"] == cp for r in self.records):
            raise AssertionError(f"监测点 {cp} 已经截过图：一个监测点只对应一张截图")

    def _end(self, cp, error):
        if error:
            raise AssertionError(f"{cp} {self.checkpoints[cp]['expect']}：{error}")

    def _shoot(self, cp, locator, error, *, rule, actual, banner_only=False, note=""):
        """图上的标注少而精：框 + 「编号 ✔/✘」；没有元素可框时横幅只写一句短话。
        预期、实际值、失败原因等长文字只进清单，由报告放在图片旁边。"""
        page = locator.page
        spec = self.checkpoints[cp]
        color = FAIL if error else PASS
        css = "rgb(%d,%d,%d)" % color
        label = f"{cp} {'✘' if error else '✔'}"
        name = _filename(cp)
        handle = None if banner_only else _handle(locator)
        if not banner_only and handle is None:
            note = "页面上找不到要框的元素"
        if handle is not None and not handle.is_visible():
            handle, note = None, "要框的区域不可见"

        if handle is None:
            page.evaluate(_BANNER, {"color": css, "label": f"{label}  {note}".strip()})
            # 本来就该用横幅的（数量、不存在、地址）算合格；本该框元素却框不了的，不算，收尾对账会报出来
            png, highlight = _snap(page), "横幅" if banner_only else f"横幅（{note}）"
            page.evaluate(_CLEAR)
        else:
            handle.evaluate(_SETTLE)
            info = handle.evaluate(_MARK, {"color": css, "label": label})
            box = handle.bounding_box()
            png = _snap(page)
            handle.evaluate(_UNMARK)
            highlight = "元素框" if box and _frame_seen(png, box, color) else None
            if highlight is None and box:
                page.evaluate(_OVERLAY, {"x": box["x"], "y": box["y"], "w": box["width"],
                                         "h": box["height"], "color": css, "label": label})
                png = _snap(page)
                page.evaluate(_CLEAR)
                highlight = "顶层框" if _frame_seen(png, box, color) else None
            if info["occluded"]:
                highlight = f"被遮挡（最上层是 {info['top']}），截图里看不到这个元素"
            elif highlight is None:
                highlight = "截图里找不到高亮框"

        (self.outdir / name).write_bytes(png)
        self.records.append({
            "cp": cp, "step": spec["step"], "action": spec["action"], "expect": spec["expect"],
            "rule": rule, "actual": actual, "status": "失败" if error else "通过", "error": error,
            "file": name, "sha256": hashlib.sha256(png).hexdigest(), "highlight": highlight,
        })

    def audit(self, test_failed: bool) -> list[str]:
        """对账：监测点、记录、磁盘上的截图三者必须一一对应，每张图上都必须有重点。"""
        problems = []
        done = {r["cp"] for r in self.records}
        for cp, spec in self.checkpoints.items():
            if cp in done:
                continue
            if test_failed:  # 前面的监测点失败了，后面的没跑到：明确标出来，不是悄悄少一张
                self.records.append({"cp": cp, "step": spec["step"], "action": spec["action"],
                                     "expect": spec["expect"], "rule": "", "actual": "", "status": "未执行",
                                     "error": None, "file": None, "sha256": None, "highlight": None})
            else:
                problems.append(f"{cp}（{spec['expect']}）：没有检查，也没有截图")
        for r in self.records:
            if r["file"] and r["highlight"] not in GOOD_HIGHLIGHTS:
                problems.append(f"{r['cp']}（{r['expect']}）：{r['highlight']}，见 {r['file']}")
        expected_files = {r["file"] for r in self.records if r["file"]}
        for extra in sorted({p.name for p in self.outdir.glob("*.png")} - expected_files):
            problems.append(f"多出来的截图 {extra}：不对应任何监测点")
        # 按步骤排；同一步骤内保持发生顺序（点击 → 点击后的检查），没执行的排在本步骤最后
        order = list(self.checkpoints)
        pos = {id(r): i for i, r in enumerate(self.records)}
        self.records.sort(key=lambda r: (r["step"], r["status"] == "未执行",
                                         order.index(r["cp"]) if r["status"] == "未执行" else pos[id(r)]))
        return problems


def press(locator: Locator, name: str, *, timeout: float = 10000, expect_toast: bool = False) -> None:
    """步骤层用的点击：用例运行中（有 ev）就点击留证；前提条件 fixture 里（还没有 ev）就直接点。"""
    if CURRENT is None:
        locator.click(timeout=timeout)
        return
    CURRENT.press(locator, name, timeout=timeout, expect_toast=expect_toast)


def _run_any(fn) -> str | None:
    """和 _run 一样，但 Playwright 的超时 / 严格模式错误也算失败原因（点击前检查用）。"""
    try:
        fn()
        return None
    except Exception as e:  # noqa: BLE001
        return _short(e)


def _why_not(locator: Locator) -> str:
    try:
        n = locator.count()
        if n == 0:
            return "找不到"
        if n > 1:
            return f"匹配到 {n} 个，不唯一"
        return "不可见" if not locator.is_visible() else ("不可点（disabled）" if not locator.is_enabled() else "点击失败")
    except Exception:  # noqa: BLE001
        return "读取不到"


def _run(fn) -> str | None:
    try:
        fn()
        return None
    except AssertionError as e:
        return _short(e)


def _handle(locator):
    try:
        return locator.element_handle(timeout=1000)
    except Exception:  # noqa: BLE001  元素不存在也要留证据，走横幅
        return None


def _snap(page) -> bytes:
    # 只截视口：坐标和元素位置一一对应；scale=css 让截图像素 = CSS 像素，不受系统缩放影响
    return page.screenshot(animations="disabled", caret="hide", scale="css")


def _frame_seen(png: bytes, box: dict, color) -> bool:
    """在元素四边外侧 4px 处取样：至少两边是高亮色，才算框真画在了这个元素上。"""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    samples = [(x + w / 2, y - 4), (x + w / 2, y + h + 4), (x - 4, y + h / 2), (x + w + 4, y + h / 2)]
    seen = 0
    for px, py in samples:
        if 0 <= px < img.width and 0 <= py < img.height:
            pixel = img.getpixel((int(px), int(py)))
            seen += sum(abs(a - b) for a, b in zip(pixel, color)) < 90
    return seen >= 2


def _filename(cp: str) -> str:
    step, idx = cp.split(".")
    return f"{int(step):02d}-{int(idx):02d}.png"


def _short(e: Exception) -> str:
    """Playwright 断言信息里只留第一行和「实际值」那行。"""
    lines = [s.strip() for s in str(e).splitlines() if s.strip()]
    keep = lines[:1] + [s for s in lines[1:] if s.startswith(("Actual value", "Expected"))]
    return "；".join(keep)


def _table(title: str, rows: list[dict], hits: list[int]) -> str:
    cols = list(rows[0]) if rows else ["（空）"]
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in cols)
    body = "".join(
        f'<tr class="{"hit" if i in hits else ""}">'
        + "".join(f"<td>{html.escape(str(r.get(c, '')))}</td>" for c in cols) + "</tr>"
        for i, r in enumerate(rows))
    return (
        '<!doctype html><meta charset="utf-8"><style>'
        'body{font:14px/1.6 "Microsoft YaHei","Noto Sans CJK SC",sans-serif;padding:24px}'
        ".wm{background:#b91c1c;color:#fff;font-weight:600;padding:8px 14px;border-radius:6px;"
        "margin-bottom:14px;font-size:15px}"
        "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px 12px}"
        "th{background:#f3f4f6}tr.hit{background:#fff7d6}</style>"
        f'<div class="wm">非界面证据：数据源「{html.escape(title)}」'
        "——这是按查询结果渲染的表格，不是被测系统的界面截图</div>"
        f"<h3>{html.escape(title)}</h3><table><tr>{head}</tr>{body}</table>")
