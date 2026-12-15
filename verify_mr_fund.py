"""Exercise Mr. Fund on the running localhost build and capture the dialog."""

import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


BASE = os.getenv("FINMAYAK_BASE_URL", "http://127.0.0.1:8000")
OUTPUT = Path("reference/qa")


def open_widget(page):
    page.set_default_timeout(10000)
    launcher = page.get_by_role("button", name="Мистер Тренд", exact=True)
    launcher.click()
    dialog = page.get_by_role("dialog", name="Мистер Тренд")
    expect(dialog).to_be_visible()
    return launcher, dialog


def answer_goal(dialog, amount, target, *, enter=True):
    if enter:
        dialog.get_by_role("button", name="Подобрать по цели").click()
    guide = dialog.locator("finmayak-goal")
    guide.locator('[data-option="save"]').click()
    for label, value in (("Первоначальный взнос, ₽", amount), ("Желаемая сумма, ₽", target)):
        guide.get_by_label(label).fill(value)
        guide.get_by_role("button", name="Дальше").click()
    guide.get_by_label("Срок в месяцах").fill("12")
    expect(guide.locator(".contest-rate")).to_contain_text("в год")
    if amount == "100000":
        expect(guide.locator(".contest-rate")).to_contain_text("20")
        guide.get_by_label("Срок в месяцах").fill("36")
        expect(guide.locator(".contest-rate")).to_contain_text("6,3%")
    guide.get_by_role("button", name="Дальше").click()
    for option in ("rare", "moderate", "drawdown"):
        guide.locator(f'[data-option="{option}"]').click()
    return guide


def check_desktop(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="ru-RU")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    closed_actor = page.locator(".mr-fund-launcher .mr-fund-actor")
    closed_video = closed_actor.locator("video")
    bubble = page.get_by_role("complementary", name="Подсказка Мистера Фонда")
    expect(bubble.get_by_role("button", name="Подобрать фонд")).to_be_visible()
    assert closed_actor.bounding_box()["x"] > 1200
    expect(closed_video).to_have_attribute("src", "/static/mr-fund/offer.webm")
    expect(closed_video).to_be_visible()
    assert closed_video.evaluate("""video => {
        const canvas = document.createElement('canvas');
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        const context = canvas.getContext('2d');
        context.drawImage(video, 0, 0);
        const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
        return pixels[3] === 0 && pixels.some((channel, index) => index % 4 === 3 && channel === 255);
    }""")
    expect(closed_video).to_be_hidden(timeout=7000)
    page.screenshot(path=OUTPUT / "mr-fund-launcher.png")
    launcher, dialog = open_widget(page)
    expect(dialog.get_by_role("heading", name="Выбор фонда", exact=True)).to_be_focused()
    expect(dialog.get_by_label("Ваш вопрос о фондах")).to_be_visible()
    presenter = dialog.locator(".mr-fund-presenter")
    large_actor = presenter.locator(".mr-fund-actor")
    expect(large_actor).to_be_visible()
    expect(dialog).not_to_have_attribute("data-flight", "")
    assert large_actor.bounding_box()["width"] > 260
    expect(dialog.locator(".mr-fund-header img")).to_have_count(0)
    assert dialog.locator(".mr-fund-actor").bounding_box()["x"] > dialog.locator(".mr-fund-panel").bounding_box()["x"]
    page.screenshot(path=OUTPUT / "mr-fund-desktop.png")
    voice = dialog.get_by_role("button", name="Озвучка ответов")
    voice.click()
    expect(voice).to_have_attribute("aria-pressed", "true")
    audio = page.locator(".mr-fund audio")
    assert audio.evaluate("""audio => new Promise(resolve => {
        if (audio.currentTime > 0.1) return resolve(true);
        audio.addEventListener('timeupdate', () => resolve(audio.currentTime > 0), { once: true });
        setTimeout(() => resolve(false), 3500);
    })""")
    dialog.get_by_role("button", name="Подобрать по цели").click()
    expect(audio).to_have_attribute("src", "/static/mr-fund/voice-question-1.mp3")
    expect(large_actor.locator("video")).to_have_attribute("src", "/static/mr-fund/tablet.webm")
    expect(dialog.get_by_text("Какая у вас задача?")).to_be_visible()
    expect(presenter).to_have_attribute("data-state", "question")
    page.screenshot(path=OUTPUT / "mr-fund-question.png")
    voice.click()
    expect(voice).to_have_attribute("aria-pressed", "false")
    expect(audio).to_have_js_property("paused", True)
    guide = answer_goal(dialog, "100000", "120000", enter=False)
    result = guide.locator('[data-outcome="offer"]')
    expect(result.get_by_role("heading", name="Фонды для сравнения")).to_be_visible()
    assert 1 <= result.locator(".contest-fund-list a").count() <= 3
    expect(dialog.locator("video")).to_have_attribute("src", "/static/mr-fund/guide.webm")
    expect(dialog.locator("video")).to_have_js_property("muted", True)
    expect(dialog.locator("video")).to_be_visible()
    page.screenshot(path=OUTPUT / "mr-fund-offer.png")
    result.get_by_role("button", name="Сравнить здесь").click()
    expect(dialog.get_by_text("Что получаю и чем жертвую")).to_be_visible()
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Объясни по-простому").click()
    # Deterministic reference wording is checked here. Cloud conversations run separately.
    toggle = dialog.locator("[data-toggle-offline]")
    if toggle.count() and toggle.get_attribute("aria-pressed") == "true":
        toggle.click()
    dialog.get_by_role("button", name="Что такое пай?").click()
    expect(dialog.get_by_role("log")).to_contain_text(re.compile(r"дол[юя] в общем"))
    dialog.get_by_label("Ваш вопрос").fill("А есть гарантия?")
    dialog.get_by_role("button", name="Отправить").click()
    expect(dialog.get_by_role("log")).to_contain_text("стоимость пая может снизиться")
    expect(presenter).to_have_attribute("data-state", "answer")
    page.screenshot(path=OUTPUT / "mr-fund-chat.png")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(launcher).to_be_focused()
    expect(bubble).to_be_hidden()
    assert not errors, errors
    page.close()


def check_compare(browser):
    page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="ru-RU")
    page.goto(BASE)
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Сравнить фонды").click()
    search = dialog.get_by_role("searchbox", name="Найти фонд")
    for ticker, fund_id in (("SUGB", "152"), ("INFL", "191")):
        search.fill(ticker)
        dialog.locator(f'[data-add="{fund_id}"]').click()
    fund_links = dialog.locator("[data-comparison-result] a")
    expect(fund_links.first).to_contain_text("INFL")
    dialog.get_by_role("button", name="Меньше историческая просадка").click()
    expect(fund_links.first).to_contain_text("SUGB")
    dialog.get_by_role("button", name="Мне важнее расходы").click()
    expect(fund_links.first).to_contain_text("INFL")
    expect(dialog.get_by_role("log")).to_contain_text("Мистер Тренд")
    dialog.get_by_role("button", name="Закрыть диалог").click()
    _, dialog = open_widget(page)
    expect(fund_links).to_have_count(2)
    dialog.get_by_role("link", name="Открыть полное сравнение с графиком").click()
    page.wait_for_url("**/compare?*")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Сравнить фонды").click()
    expect(fund_links).to_have_count(2)
    page.goto(BASE + "/funds/191")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Разобрать этот фонд").click()
    expect(dialog.locator(".mr-fund-figures")).to_contain_text("Историческая просадка")
    expect(dialog.locator(".mr-fund-content h4")).to_contain_text("INFL")
    page.close()


def check_mobile(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                            locale="ru-RU", reduced_motion="reduce")
    page.goto(BASE + "/guide")
    expect(page.locator("#app finmayak-goal [data-option='save']")).to_be_visible()
    cookie = page.get_by_label("Уведомление об использовании cookie")
    expect(cookie).to_be_visible()
    bounds = page.locator(".mr-fund-launcher").bounding_box()
    assert bounds["x"] > 200
    assert bounds["y"] + bounds["height"] < cookie.bounding_box()["y"]
    _, dialog = open_widget(page)
    expect(dialog.locator(".mr-fund-presenter .mr-fund-actor")).to_be_visible()
    assert dialog.locator(".mr-fund-scroll").evaluate("(node) => node.scrollWidth <= node.clientWidth")
    page.screenshot(path=OUTPUT / "mr-fund-mobile.png")
    guide = answer_goal(dialog, "100", "1000000000")
    result = guide.locator('[data-outcome="no-match"]')
    expect(result.get_by_role("heading", name="Невозможно подобрать фонд на заданных условиях")).to_be_visible()
    expect(result.get_by_text("Что можно изменить")).to_be_visible()
    expect(dialog.locator("video")).not_to_have_attribute("src", "/static/mr-fund/explain.webm")
    assert result.locator("a[href^='/funds/']").count() == 0
    assert dialog.evaluate("(node) => node.scrollWidth <= node.clientWidth")
    page.screenshot(path=OUTPUT / "mr-fund-no-match.png")
    result.locator("[data-adjustment]").first.click()
    expect(guide.locator(".contest-rate")).not_to_contain_text("999")
    dialog.get_by_role("button", name="Закрыть диалог").click()
    expect(page.locator("#app finmayak-goal")).to_contain_text("Ваши ответы")
    page.close()


def check_hints(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    page.clock.install()
    page.goto(BASE)
    bubble = page.get_by_role("complementary", name="Подсказка Мистера Фонда")
    expect(bubble.get_by_role("button", name="Подобрать фонд")).to_be_visible()
    page.clock.fast_forward(8500)
    page.clock.fast_forward(14500)
    expect(bubble.get_by_role("button", name="Сравнить фонды")).to_be_visible()
    assert bubble.bounding_box()["x"] >= 0
    expect(page.locator(".mr-fund-launcher video")).to_be_hidden()
    page.screenshot(path=OUTPUT / "mr-fund-hint-mobile.png")
    bubble.get_by_role("button", name="Сравнить фонды").click()
    dialog = page.get_by_role("dialog", name="Мистер Тренд")
    expect(dialog.get_by_role("searchbox", name="Найти фонд")).to_be_visible()
    page.close()

    page = browser.new_page()
    page.goto(BASE + "/funds/191")
    bubble = page.get_by_role("complementary", name="Подсказка Мистера Фонда")
    expect(bubble.get_by_role("button", name="Разобрать этот фонд")).to_be_visible()
    bubble.get_by_role("button", name="Скрыть подсказки Мистера Фонда").click()
    expect(bubble).to_be_hidden()
    page.reload()
    expect(page.locator(".mr-fund-launcher")).to_be_visible()
    assert page.evaluate("JSON.parse(sessionStorage.getItem('finmayak.contest.v2')).mrFundHintsDismissed")
    expect(bubble).to_be_hidden()
    page.close()


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        check_desktop(browser)
        check_compare(browser)
        check_mobile(browser)
        check_hints(browser)
        browser.close()
    print("Проверены диалоги, подбор, сравнение и мобильная версия Мистера Фонда.")
