"""复现常见截图写法的问题（不是 pytest）：

    python tools/naive_repro.py              # 用 Playwright 自带的 Chromium
    PW_CHANNEL=msedge python tools/naive_repro.py

页面：长页面 + 吸顶头部，点保存后 400ms 出结果、再 1.5s 淡入；浏览器 2 倍缩放。
"""
import io
import os

from PIL import Image
from playwright.sync_api import expect, sync_playwright

VIEW_H = 700
PAGE = """<!doctype html><meta charset="utf-8">
<style>
body{margin:0;font:16px/1.5 "Microsoft YaHei","WenQuanYi Zen Hei",sans-serif}
header{position:sticky;top:0;height:60px;background:#334;color:#fff;padding:0 16px;line-height:60px}
.spacer{height:1200px;background:linear-gradient(#f4f4f4,#d8d8d8)}
main{padding:16px}
#result{min-height:28px;margin-top:12px;font-size:20px;color:#111;opacity:0;transition:opacity 1.5s}
#result.show{opacity:1}
</style>
<header>吸顶头部</header><div class="spacer"></div>
<main><input id="name" value="保存用例"> <button id="save">保存</button><!--GAP--><div id="result"></div></main>
<div class="spacer"></div>
<script>
document.getElementById('save').onclick = () => setTimeout(() => {
  const r = document.getElementById('result');
  r.textContent = '已保存：' + document.getElementById('name').value;
  r.classList.add('show');
}, 400);
</script>"""


def ink(png, box, scale):
    """结果区域里深色像素的占比：文字看得清就高，看不见就接近 0。"""
    img = Image.open(io.BytesIO(png)).convert("L")
    x, y, w, h = (int(v * scale) for v in (box["x"], box["y"], box["width"], box["height"]))
    region = img.crop((x, y, x + w, y + h))
    return sum(1 for p in region.tobytes() if p < 100) / max(1, region.width * region.height)


with sync_playwright() as p:
    browser = p.chromium.launch(channel=os.environ.get("PW_CHANNEL") or None)
    ctx = browser.new_context(viewport={"width": 1000, "height": VIEW_H}, device_scale_factor=2)
    page = ctx.new_page()

    page.set_content(PAGE.replace("<!--GAP-->", '<div style="height:420px">（结果显示在按钮下方较远处）</div>'))
    page.click("#save")
    box = page.locator("#result").bounding_box()
    print(f"问题1 点击后结果元素在 y={box['y']:.0f}，视口高 {VIEW_H} → 视口截图里"
          f"{'没有' if box['y'] >= VIEW_H else '有'}它（点击只把按钮滚进视口）")

    page.set_content(PAGE)
    page.locator("main").evaluate("el => el.scrollIntoView({block: 'center'})")
    result = page.locator("#result")
    page.click("#save")
    s1 = page.screenshot()
    box = result.bounding_box()
    print(f"问题2 点完立刻截图           结果区文字像素 {ink(s1, box, 2):.1%}")
    expect(result).to_have_text("已保存：保存用例")
    s2 = page.screenshot()
    print(f"问题3 断言通过后立刻截图     结果区文字像素 {ink(s2, box, 2):.1%}  ← 断言过了，图上还看不清")
    s3 = page.screenshot(animations="disabled")
    print(f"对照  断言后截图 + 关动画    结果区文字像素 {ink(s3, box, 2):.1%}")

    scroll_y = page.evaluate("scrollY")
    print(f"问题4 拿 bounding_box 在整页截图上画框：框会画在 ({box['x']:.0f}, {box['y']:.0f})，"
          f"元素在整页图里其实是 ({box['x'] * 2:.0f}, {(box['y'] + scroll_y) * 2:.0f})"
          f"——漏加滚动距离 {scroll_y}、漏乘缩放 2")
    browser.close()
