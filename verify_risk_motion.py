"""Verify the visible two-part notice, navigation and motion in the local widget."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_mr_fund import open_widget


URL = os.environ.get("FINMAYAK_BASE_URL", "http://127.0.0.1:8821")


def notice(root):
    summary = root.locator(".fm-risk summary")
    expect(summary).to_have_count(1)
    expect(summary).to_be_visible()
    expect(summary).to_contain_text("не гарантирует доход")
    expect(summary).to_contain_text("не призыв к совершению сделок")
    summary.focus()
    summary.press("Enter")
    expect(root.locator(".fm-risk[open] > div")).to_contain_text("индивидуальной инвестиционной")
    summary.press("Enter")
    expect(root.locator(".fm-risk[open]")).to_have_count(0)


def check(browser, width, height, reduce=False):
    page = browser.new_page(viewport=dict(width=width, height=height), locale="ru-RU",
                            is_mobile=width < 700, has_touch=width < 700,
                            reduced_motion="reduce" if reduce else "no-preference")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(URL, wait_until="domcontentloaded")
    page.evaluate("""sessionStorage.setItem('finmayak.contest.v2', JSON.stringify({forceOffline:true}))""")
    _, dialog = open_widget(page)
    if reduce:
        assert not dialog.evaluate("d=>d.getAnimations({subtree:true}).some(a=>a.playState==='running')")
        expect(dialog.locator(".mf-trail")).to_have_count(0)
    else:
        expect(dialog).not_to_have_attribute("data-flight", "")
        expect(dialog.locator(".mf-trail")).to_have_count(0)
    if height < 600:
        expect(dialog.locator(".mr-fund-action[data-mode=explain]")).to_be_in_viewport(ratio=1)
    expect(dialog.locator(".mf-plinth")).to_be_visible()
    assert dialog.evaluate("""d=>{
      const actor = d.querySelector('.mr-fund-actor').getBoundingClientRect();
      const base = d.querySelector('.mf-plinth').getBoundingClientRect();
      return Math.abs(base.left + base.width/2 - actor.left - actor.width/2) < 3 &&
        Math.abs(base.top + base.height/2 - actor.top - actor.height*.82) < 9;
    }""")
    page.screenshot(path=Path("reference") / f"studio-final{width}.png")
    notice(dialog)
    dialog.locator(".mr-fund-action[data-mode=goal]").click()
    dialog.locator("[data-option=save]").click()
    expect(dialog.locator("[data-goal-question]")).to_have_attribute("data-direction", "forward")
    dialog.locator("[data-action=back]").click()
    expect(dialog.locator("[data-goal-question]")).to_have_attribute("data-direction", "back")
    notice(dialog)
    dialog.locator(".mr-fund-toolbar [data-mode=start]").click()
    dialog.locator(".mr-fund-action[data-mode=explain]").click()
    field = dialog.locator("#mr-fund-question")
    field.fill("Что такое пай?")
    field.press("Enter")
    dialog.locator("[role=log] [data-role=agent]").first.wait_for()
    field.fill("Мой черновик")
    if width < 700:
        toggle = dialog.locator(".mf-stage-toggle")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.click()
        expect(dialog.locator(".mr-fund-presenter-text")).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "true")
        toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        field.focus()
        dialog.locator(".mr-fund-scroll").evaluate("e => e.scrollTo({top:e.scrollHeight,behavior:'instant'})")
        # Simulate the visual viewport shrinking above an onscreen keyboard.
        page.evaluate("""() => {
          Object.defineProperty(visualViewport,'height',{configurable:true,value:320});
          visualViewport.dispatchEvent(new Event('resize'));
        }""")
        expect(toggle).to_be_hidden()
        page.wait_for_timeout(400)
        footer = dialog.locator("footer").bounding_box()
        box = field.bounding_box()
        assert footer["y"] + footer["height"] <= 321, footer
        assert 0 < box["y"] < box["y"] + box["height"] <= footer["y"], box
        assert dialog.locator(".mr-fund-scroll").evaluate("e=>e.scrollHeight-e.scrollTop-e.clientHeight<8")
        page.screenshot(path=Path("reference") / f"risk-keyboard{width}.png")
        page.evaluate("""() => {
          delete visualViewport.height;
          visualViewport.dispatchEvent(new Event('resize'));
        }""")
    notice(dialog)
    expect(field).to_have_value("Мой черновик")
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth+1")
    dialog.evaluate("""d=>{
      d.querySelector('[data-mode=start]').click();
      d.querySelector('[data-close]').click();
    }""")
    expect(dialog).to_be_hidden()
    expect(page.locator("html")).not_to_have_attribute("data-mf-transition", "back")
    expect(page.locator(".mr-fund-launcher .mr-fund-actor")).to_have_count(1)
    # Navigate while opening, then close and reopen before the entrance ends.
    page.evaluate("""() => {
      document.querySelector('.mr-fund-launcher').click();
      document.querySelector('.mr-fund-dialog [data-close]').click();
    }""")
    expect(page.locator(".mr-fund-launcher .mr-fund-actor")).to_have_count(1)
    expect(page.locator(".mf-trail")).to_have_count(0)
    page.goto(URL + "/guide", wait_until="domcontentloaded")
    notice(page.locator("main"))
    page.goto(URL + "/compare?funds=200,143,180&criterion=drawdown", wait_until="domcontentloaded")
    notice(page.locator("main"))
    assert not errors, errors
    print(browser.browser_type.name, width, "OK", flush=True)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        check(chrome, 390, 844)
        check(chrome, 320, 568, reduce=True)
        check(chrome, 1366, 850)
        chrome.close()
        safari_engine = pw.webkit.launch()
        check(safari_engine, 393, 852)
        safari_engine.close()
