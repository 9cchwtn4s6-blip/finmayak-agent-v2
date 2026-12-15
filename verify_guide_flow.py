"""Exercise the actual guide, not synthetic API responses. No client data is sent."""
import os
from playwright.sync_api import sync_playwright, expect
from verify_mr_fund import open_widget

URL = os.environ.get("FINMAYAK_BASE_URL", "http://127.0.0.1:8831")


def check(browser, width):
    p = browser.new_page(viewport={"width": width, "height": 844},
                         has_touch=width < 700, is_mobile=width < 700, locale="ru-RU")
    errors, evaluations = [], []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("request", lambda r: evaluations.append(r.url) if "/api/evaluate" in r.url else None)
    p.goto(URL, wait_until="domcontentloaded")
    _, d = open_widget(p)
    expect(d).not_to_have_attribute("data-flight", "")
    d.locator(".mr-fund-action[data-mode=goal]").click()
    guide = d.locator("finmayak-goal")
    line = d.locator(".mr-fund-presenter-text")
    state = lambda: p.evaluate("JSON.parse(sessionStorage.getItem('finmayak.contest.v2')).agentState")
    click = lambda field, value: guide.locator(f'[data-{field}="{value}"]:visible').first.click()
    click("option", "cushion")
    click("preset", 100000)
    guide.locator('button[type="submit"]').click()
    expect(line).to_contain_text("стартовые")
    click("action", "skip")
    click("preset", 12)
    guide.locator('button[type="submit"]').click()
    click("option", "anytime")
    click("option", "low")
    assert not evaluations, evaluations
    click("option", "drawdown")
    expect(guide.locator('[data-outcome="offer"]')).to_be_visible(timeout=20000)
    assert len(evaluations) == 1
    assert len(state()["fund_ids"]) >= 2
    assert not state()["paused"]
    print(browser.browser_type.name, width, line.inner_text(), state()["fund_ids"], flush=True)
    guide.locator(".goal-review summary").click()
    click("edit", 5)
    click("option", "none")
    expect(guide.locator('[data-outcome="no-match"]')).to_be_visible(timeout=20000)
    expect(line).to_contain_text("не готовы к потерям")
    assert state()["paused"] and not state()["fund_ids"]
    assert not p.evaluate("JSON.parse(localStorage.getItem('compare.funds.v1'))")
    click("edit", 5)
    click("option", "moderate")
    expect(guide.locator('[data-outcome="offer"]')).to_be_visible(timeout=20000)
    assert not state()["paused"] and state()["fund_ids"]
    d.locator("[data-mr-compare]").click()
    expect(d.locator("[data-comparison-result] a").first).to_be_visible(timeout=20000)
    d.locator("[data-close]").click()
    expect(p.locator(".mr-fund-launcher .mr-fund-actor")).to_have_count(1)
    assert not errors, errors
    p.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        check(browser, 1366)
        check(browser, 390)
        browser.close()
        browser = pw.webkit.launch()
        check(browser, 393)
        browser.close()
