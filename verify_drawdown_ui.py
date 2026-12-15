"""Exercise the local drawdown illustrations with real catalogue responses."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_mr_fund import open_widget, answer_goal

URL = os.getenv("FINMAYAK_BASE_URL", "http://127.0.0.1:8821")
OUTPUT = Path("reference")


def check(browser, width, height):
    p = browser.new_page(viewport=dict(width=width, height=height), locale="ru-RU",
                         is_mobile=width < 700, has_touch=width < 700,
                         reduced_motion="reduce" if width == 360 else "no-preference")
    errors = []
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.goto(URL, wait_until="domcontentloaded")
    _, dialog = open_widget(p)
    if width == 360:
        assert dialog.locator(".mf-beacon g").evaluate("e=>getComputedStyle(e).animationName") == "none"
    guide = answer_goal(dialog, "100000", "120000")
    example = guide.locator("details.fm-loss")
    example.locator("summary").click()
    amount = example.locator("[data-loss-base]")
    results = example.locator(".fm-loss-results")
    expect(results).to_contain_text("₽")
    assert amount.input_value().split() == ["100", "000"]
    before = p.evaluate("sessionStorage.getItem('finmayak.contest.v2')")
    amount.fill("-1")
    expect(results).to_be_hidden()
    expect(example.get_by_role("alert")).to_be_visible()
    amount.fill("200 000")
    expect(results).to_be_visible()
    for row in results.locator("strong").all():
        value = row.inner_text().replace("−", "").replace("₽", "").replace(",", ".")
        assert abs(float("".join(value.split())) - 2000 * float(row.get_attribute("data-loss-pct"))) <= .0051
    assert before == p.evaluate("sessionStorage.getItem('finmayak.contest.v2')")
    example.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
    p.wait_for_timeout(500)
    p.screenshot(path=OUTPUT / f"uxmoney{width}.png")
    assert dialog.locator(".mr-fund-scroll").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    guide.locator("[data-chart-metric=fee]").click()
    expect(example).to_have_count(0)
    guide.locator("[data-chart-metric=drawdown]").click()
    guide.locator("[data-mr-compare]").click()
    expect(dialog.locator(".mf-plot:visible .fm-loss")).to_be_visible()
    p.goto(URL + "/compare?funds=200,143,180&criterion=drawdown", wait_until="domcontentloaded")
    zero = p.locator("details.fm-loss").first
    zero.locator("summary").click()
    zero.locator("[data-loss-base]").fill("100000")
    zero.locator("[data-dip]").press("ArrowRight")
    expect(zero.locator("[data-dip-label]")).to_have_text("2%")
    expect(zero.locator("[data-loss-pct]")).to_have_text("−2 000 ₽")
    assert p.evaluate("""async () => {
      const {lossExample} = await import('/static/finmayak-contest.js');
      const a = {id:'1',drawdown:2,drawdown_date:'01.01.2026',drawdown_months:36};
      return [{drawdown:null},{drawdown:-1},{drawdown_months:12},{drawdown_date:'02.01.2026'}]
        .every(changes=>lossExample([a,{...a,id:'2',...changes}])==='');
    }""")
    assert not errors, errors
    print(width, "OK", flush=True)
    p.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for size in [(390, 844), (360, 720), (768, 1024), (1366, 850)]:
            check(browser, *size)
        browser.close()
