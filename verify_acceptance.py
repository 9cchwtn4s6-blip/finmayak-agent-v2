"""Comprehensive Playwright acceptance & release-polish checks for FinMayak & Mr. Fund."""

import io
import json
import math
import os
import re
import struct
import sys
import time
import urllib.request
import wave
from pathlib import Path
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import expect, sync_playwright


BASE = os.getenv("FINMAYAK_BASE_URL", "http://127.0.0.1:8000")
OUTPUT = Path("reference/qa")


def make_sine_wav(duration_sec: float = 0.45, sample_rate: int = 16000) -> bytes:
    """Create a valid PCM WAV clip for browser <audio> playback and CSP verification."""
    n_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(9000 * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def offline_context(browser, **kwargs):
    """Create a browser context locked to deterministic offline agent mode to keep acceptance tests free of live API calls."""
    ctx = browser.new_context(**kwargs)
    ctx.add_init_script("""
      if (!sessionStorage.getItem('finmayak.contest.v2')) {
        sessionStorage.setItem('finmayak.contest.v2', JSON.stringify({ forceOffline: true }));
      }
    """)
    return ctx


def open_widget(page):
    page.set_default_timeout(12000)
    launcher = page.get_by_role("button", name="Мистер Тренд", exact=True)
    launcher.click()
    dialog = page.get_by_role("dialog", name="Мистер Тренд")
    expect(dialog).to_be_visible()
    return launcher, dialog


def check_health_and_fingerprint(browser):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from server import compute_build_fingerprint

    local_fp = compute_build_fingerprint()
    with urllib.request.urlopen(f"{BASE}/api/health", timeout=5) as resp:
        assert resp.status == 200
        health = json.loads(resp.read().decode("utf-8"))
    assert health.get("status") == "ok", health
    assert health.get("snapshot_date") == "10.12.2026", health
    assert health.get("fund_count") == 376, health
    assert not health.get("stale_process"), f"Server running stale process: {health}"
    assert health.get("disk_fingerprint") == local_fp, health
    assert health.get("build_fingerprint") == local_fp, (
        f"Server fingerprint {health.get('build_fingerprint')} != local {local_fp}"
    )

    ctx = offline_context(browser, viewport={"width": 1280, "height": 800}, locale="ru-RU")
    page = ctx.new_page()
    page.goto(f"{BASE}/", wait_until="networkidle")
    dom_fp = page.locator(".mr-fund").get_attribute("data-build-fingerprint")
    assert dom_fp == local_fp, f"DOM fingerprint {dom_fp} != local {local_fp}"
    ctx.close()
    print(f"FINGERPRINT_OK: {local_fp}")
    return local_fp


def assert_start_above_fold(page, dialog, viewport_height):
    start_form = dialog.locator("form[data-start-chat]")
    start_input = dialog.locator("#mr-fund-start-question")
    submit_btn = start_form.locator("button[type='submit']")
    expect(start_input).to_be_visible()
    expect(submit_btn).to_be_visible()

    scroll_box = dialog.locator(".mr-fund-scroll").bounding_box()
    input_box = start_input.bounding_box()
    btn_box = submit_btn.bounding_box()
    scroll_top = dialog.locator(".mr-fund-scroll").evaluate("el => el.scrollTop")

    assert scroll_top == 0, f"Expected start screen un-scrolled, got scrollTop={scroll_top}"
    assert input_box and btn_box and scroll_box
    assert input_box["y"] >= 0 and btn_box["y"] + btn_box["height"] <= viewport_height, (
        f"Start input/button clipped outside {viewport_height}px viewport: {input_box} / {btn_box}"
    )
    assert btn_box["y"] + btn_box["height"] <= scroll_box["y"] + scroll_box["height"] + 2, (
        f"Start composer below fold of .mr-fund-scroll: btn={btn_box}, scroll={scroll_box}"
    )


def check_free_text_sync_and_two_way_compare(browser):
    ctx = offline_context(browser, viewport={"width": 1440, "height": 900}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    launcher, dialog = open_widget(page)
    assert_start_above_fold(page, dialog, 900)
    page.screenshot(path=OUTPUT / "acceptance-start-desktop.png")

    # 1. Start free-text input -> deferred shortlist until risk known, computes 6,3%
    dialog.locator("#mr-fund-start-question").fill("У меня 100 000, хочу 120 000 через три года")
    dialog.locator("form[data-start-chat] button[type=submit]").click()

    log = dialog.get_by_role("log")
    expect(log).to_contain_text("6,3%")
    expect(log).to_contain_text("временным колебаниям")
    assert dialog.locator("[data-agent-card] a").count() == 0

    # 2. Relative horizon change -> 4,7% (keeps 100 000 -> 120 000)
    q_input = dialog.get_by_label("Ваш вопрос")
    send_btn = dialog.get_by_role("button", name="Отправить")
    q_input.fill("А если на год дольше?")
    send_btn.click()
    expect(log).to_contain_text("4,7%")

    # 3. Choose moderate risk via quick reply -> preliminary shortlist with real clickable links
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    expect(dialog.locator("[data-agent-card]")).to_be_visible()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Предварительно")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Сравнить 3 фонда")
    expect(dialog.locator("[data-agent-card] .mf-plot:visible a[href^='/funds/']:visible")).to_have_count(3)
    assert " vs " not in dialog.locator("[data-agent-card]").inner_text()

    # Complete liquidity via quick reply -> confirms selection
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Подбор по условиям")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("48 мес.")
    expect(log).to_contain_text("4,7%")
    page.screenshot(path=OUTPUT / "acceptance-result-desktop.png")

    # 4. Ask "Почему эти варианты?" -> gets condition-grounded explanation
    q_input.fill("Почему эти варианты?")
    send_btn.click()
    expect(log).to_contain_text("Государственные облигации")
    expect(log).to_contain_text("INFL")

    # 5. Reopen persistence -> close and reopen directly restores explain chat & active card
    dialog.get_by_role("button", name="Закрыть диалог").click()
    expect(dialog).to_be_hidden()
    _, dialog = open_widget(page)
    expect(dialog.get_by_role("log")).to_contain_text("4,7%")
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)

    # 6. Two-way INFL/SUGB comparison & bidirectional table <-> chat <-> guide <-> card sync
    q_input = dialog.get_by_label("Ваш вопрос")
    send_btn = dialog.get_by_role("button", name="Отправить")
    q_input.fill("Сравни INFL и SUGB")
    send_btn.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Сравнение:")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("INFL")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("SUGB")

    # Open table inside compare mode
    dialog.get_by_role("button", name="Сравнить 2 фонда в таблице").click()
    expect(dialog.locator("[data-priority='drawdown']")).to_be_visible()
    dialog.locator("[data-priority='drawdown']").click()
    expect(dialog.locator("[data-comparison-result] a").first).to_contain_text("SUGB")

    # Switch back to explain chat -> agentState NOW knows criterion='drawdown' and order [SUGB, INFL]
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q_input = dialog.get_by_label("Ваш вопрос")
    send_btn = dialog.get_by_role("button", name="Отправить")
    q_input.fill("А у второго какая просадка?")
    send_btn.click()
    expect(dialog.get_by_role("log")).to_contain_text("INFL")
    expect(dialog.get_by_role("log")).to_contain_text("19,80%")

    # Switch priority to expenses via chat -> order becomes [INFL, SUGB] -> second's drawdown is 4,08%
    q_input.fill("Мне важнее расходы")
    send_btn.click()
    expect(dialog.get_by_role("log")).to_contain_text("Порядок изменился")
    q_input.fill("А у второго какая просадка?")
    send_btn.click()
    expect(dialog.get_by_role("log")).to_contain_text("SUGB")
    expect(dialog.get_by_role("log")).to_contain_text("4,08%")

    # Navigate to fund card link and back
    card_link = dialog.locator("[role=log] a[href='/funds/191']:visible").last
    card_link.click()
    page.wait_for_url("**/funds/191")
    page.wait_for_load_state("networkidle")
    expect(page.locator(".contest-fund-return")).to_be_visible()
    page.go_back()
    page.wait_for_url(f"{BASE}/")

    # Go to /guide -> verify chat fields (100000, 120000, 48, moderate) synced into guide, edit months -> sync back
    page.goto(f"{BASE}/guide", wait_until="networkidle")
    guide = page.locator("#app finmayak-goal")
    guide.locator("[data-edit='3']").click()
    guide.locator("input[name='value']").fill("60")
    guide.get_by_role("button", name="Дальше").click()
    expect(guide).to_contain_text("60 мес.")

    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("60 мес.")

    assert not errors, errors
    ctx.close()


def check_p0_diff_budget_stale_and_set_removal(browser):
    # P0-1: Multi-field profile diff (36m -> 24m, 100k -> 50k, keeps goal 120k, 54,9%)
    ctx = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.locator("#mr-fund-start-question").fill("У меня 100 000, хочу 120 000 через три года")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    page.wait_for_function(
        "() => { const st = (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}); return st.preliminary === false && !st.awaiting_slot; }",
        timeout=5000,
    )
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)

    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("У меня 50 000 и я хочу на два года")
    send.click()

    log = dialog.get_by_role("log")
    expect(log).to_contain_text("100 000 ₽ → 50 000 ₽")
    expect(log).to_contain_text("36 → 24 мес.")
    expect(log).to_contain_text("120 000 ₽")
    expect(log).to_contain_text("54,9%")
    log_text = log.inner_text()
    assert "взнос и цель сохранены" not in log_text.lower(), f"False diff claim in: {log_text}"

    # P0-4 & P0-2: Unrealistic 100 -> 1B clears stale card, then exact structured 115 adjustment -> unconfirmed_budget
    q.fill("У меня 100 ₽, хочу 1 миллиард за 12 месяцев")
    send.click()
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']")).to_have_count(0)
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Невозможно подобрать фонд на заданных условиях")
    # Only feasible target/term changes belong here. Do not propose a huge lump sum.
    adj_items = dialog.locator("[data-agent-card] .mr-fund-adj-item")
    assert adj_items.count() >= 1
    expect(dialog.locator("[data-adj-field=amount]")).to_have_count(0)
    assert "в год" in dialog.locator("[data-agent-card]").inner_text()

    target_adj = dialog.locator("[data-adj-field='target']").first
    expect(target_adj).to_contain_text("115")
    target_adj.click()
    # Liquidity wasn't changed or is already asked/done; ensure card shows unconfirmed_budget banner
    avail_box = dialog.locator("[data-agent-card] .mr-fund-avail-box")
    expect(avail_box).to_be_visible()
    expect(avail_box).to_contain_text("100 ₽")
    card_text = dialog.locator("[data-agent-card]").inner_text()
    assert "Подбор по условиям" not in card_text, f"Must not match funds for 100 ₽ budget: {card_text}"
    assert "Предварительно" not in card_text, f"Must not match funds for 100 ₽ budget: {card_text}"
    ctx.close()

    # P0-6 & P0-3: Empty-session "Подбери фонд" + Chat remove ("Убери INFL") + Chrome manual 2->1->0 removal
    ctx = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.locator("#mr-fund-start-question").fill("Подбери фонд")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    expect(dialog.get_by_role("log")).to_contain_text("Начнём подбор без сложных терминов")
    assert dialog.locator("[data-quick-reply]").count() >= 3

    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Сравни INFL и SUGB")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Сравнение:")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("INFL")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("SUGB")

    q.fill("Мне подходят оба. Убери INFL")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("Убрал INFL")
    expect(dialog.get_by_role("log")).to_contain_text("SUGB")
    expect(dialog.locator("[data-agent-card]")).to_be_hidden()

    # Manual compare mode: add INFL alongside SUGB, then manually remove INFL (2->1) and verify no stale 2-fund card on reopen
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Сравнить фонды").click()
    search = dialog.get_by_role("searchbox", name="Найти фонд")
    search.fill("INFL")
    dialog.locator("[data-add='191']").click()
    expect(dialog.locator("[data-comparison-result] a")).to_have_count(2)

    # Remove INFL manually (2->1) -> hides 2-fund comparison table and keeps only 1 selected chip (SUGB)
    dialog.locator("[data-remove='191']").first.click()
    expect(dialog.locator("[data-remove]")).to_have_count(1)
    expect(dialog.locator("[data-remove='152']")).to_be_visible()
    expect(dialog.locator("[data-comparison-result]")).to_be_hidden()

    # Switch to explain chat, close dialog, reopen -> old 2-fund comparison must NOT come back
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Объясни по-простому").click()
    expect(dialog.locator("[data-agent-card]")).to_be_hidden()
    dialog.get_by_role("button", name="Закрыть диалог").click()
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Сравнить фонды").click()
    expect(dialog.locator("[data-remove]")).to_have_count(1)
    expect(dialog.locator("[data-comparison-result]")).to_be_hidden()

    # Remove last fund SUGB (1->0)
    dialog.locator("[data-remove='152']").first.click()
    expect(dialog.locator("[data-remove]")).to_have_count(0)
    expect(dialog.locator("[data-comparison-result]")).to_be_hidden()
    dialog.get_by_role("button", name="Закрыть диалог").click()
    _, dialog = open_widget(page)
    expect(dialog.locator("[data-remove]")).to_have_count(0)
    expect(dialog.locator("[data-comparison-result]")).to_be_hidden()

    assert not errors, errors
    ctx.close()


def check_compare_pages_and_screenshots(browser):
    for label, viewport, shot_name, mobile in (
        ("desktop", {"width": 1440, "height": 900}, "acceptance-compare-desktop.png", False),
        ("mobile", {"width": 390, "height": 844}, "acceptance-compare-mobile.png", True),
    ):
        ctx = offline_context(
            browser,
            viewport=viewport,
            is_mobile=mobile,
            has_touch=mobile,
            locale="ru-RU",
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(f"{BASE}/compare?funds=152%2C191&criterion=drawdown&period=3y", wait_until="networkidle")
        expect(page.get_by_role("dialog", name="Мистер Тренд")).to_be_hidden()

        comp_res = page.locator("[data-comparison-result]")
        expect(comp_res).to_be_visible()
        expect(comp_res).to_contain_text("SUGB")
        expect(comp_res).to_contain_text("INFL")
        expect(page.locator("[data-priority='drawdown'][aria-pressed='true']")).to_be_visible()
        expect(page.locator("[data-priority='drawdown'][aria-pressed='true']")).to_contain_text("Меньше историческая просадка")
        expect(page.locator("main")).to_contain_text("3 года")

        matrix = comp_res.locator(".contest-mini-matrix")
        expect(matrix).to_be_visible()
        matrix_text = matrix.inner_text()
        assert "SUGB" in matrix_text and "INFL" in matrix_text, matrix_text
        assert matrix_text.index("SUGB") < matrix_text.index("INFL"), matrix_text

        expect(comp_res.locator("details.contest-inline")).to_be_visible()
        expect(page.locator("[data-comparison-result] a[href^='/funds/']").first).to_be_visible()
        assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"), (
            f"Horizontal overflow on /compare at {label}"
        )

        hint_close = page.get_by_role("button", name="Скрыть подсказки Мистера Фонда")
        if hint_close.is_visible():
            hint_close.click()
        page.screenshot(path=OUTPUT / shot_name)
        if mobile:
            page.locator(".contest-share summary").click()
            # Verify mobile touch targets in the lower comparison / mascot area are reachable cleanly
            for target_loc in (
                comp_res.locator("summary", has_text="Объясни по-простому"),
                page.locator("[data-copy]"),
                page.locator(".mr-fund-launcher"),
            ):
                target_loc.scroll_into_view_if_needed()
                box = target_loc.bounding_box()
                assert box and box["width"] > 10 and box["height"] > 10
                hit = page.evaluate(
                    "([x, y]) => { const el = document.elementFromPoint(x, y); return el ? el.outerHTML.slice(0, 120) : ''; }",
                    [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
                )
                assert hit, f"No element hittable at center of {target_loc}"
            page.locator(".mr-fund-launcher").tap()
            expect(page.get_by_role("dialog", name="Мистер Тренд")).to_be_visible()
            page.get_by_role("button", name="Закрыть диалог").click()
        assert not errors, errors
        ctx.close()


def check_tts_wav_playback_csp_and_queue(browser):
    ctx = offline_context(browser, viewport={"width": 1280, "height": 800}, locale="ru-RU")
    page = ctx.new_page()
    csp_or_console_errors = []
    page.on("pageerror", lambda e: csp_or_console_errors.append(str(e)))
    page.on("console", lambda m: csp_or_console_errors.append(m.text) if m.type == "error" else None)

    tts_requests = []
    wav_bytes = make_sine_wav(0.45)

    def handle_tts(route):
        payload = route.request.post_data_json or {}
        tts_requests.append(payload.get("text", ""))
        route.fulfill(status=200, content_type="audio/wav", body=wav_bytes)

    page.route("**/api/tts", handle_tts)
    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)

    # Enable audio BEFORE asking dynamic query -> must hit /api/tts and play WAV blob cleanly
    dialog.get_by_role("button", name="Озвучка ответов").click()
    expect(dialog.get_by_role("button", name="Озвучка ответов")).to_have_attribute("aria-pressed", "true")

    dialog.locator("#mr-fund-start-question").fill("Сравни INFL и SUGB")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    expect(dialog.get_by_role("log")).to_contain_text("INFL")

    audio = page.locator(".mr-fund audio")
    expect(audio).to_have_attribute("src", re.compile(r"^blob:"))
    played_ok = audio.evaluate("""el => new Promise(resolve => {
        const start = performance.now();
        const check = () => {
            if (el.currentTime > 0.02 || el.ended) return resolve(true);
            if (performance.now() - start > 3000) return resolve(false);
            setTimeout(check, 50);
        };
        check();
    })""")
    assert played_ok, "Mock WAV audio did not advance currentTime"
    assert len(tts_requests) >= 1, "Expected /api/tts call for Сравни INFL и SUGB"
    assert any("INFL" in r or "инфл" in r.lower() for r in tts_requests)

    # Turning off audio stops playback cleanly
    dialog.get_by_role("button", name="Озвучка ответов").click()
    expect(audio).to_have_js_property("paused", True)

    # Also verify built static demo voice files serve HTTP 200 without 404/CSP issues
    manifest_resp = page.request.get(f"{BASE}/static/mr-fund/voice-manifest.json")
    assert manifest_resp.status == 200
    manifest_data = manifest_resp.json()
    ready_urls = [
        item["file"]
        for item in manifest_data.get("entries", [])
        if str(item.get("status", "")).startswith("ready") and item.get("file")
    ]
    assert len(ready_urls) >= 5, f"Expected ready static audio files in manifest, got {len(ready_urls)}"
    for audio_url in ready_urls[:5]:
        r = page.request.get(f"{BASE}{audio_url}")
        assert r.status == 200 and len(r.body()) > 100, f"Static audio failed: {audio_url} -> {r.status}"

    assert not csp_or_console_errors, f"Console/CSP errors: {csp_or_console_errors}"
    ctx.close()


def check_concurrency_cancel_retry_and_mobile_layouts(browser):
    # 1. Cancel-in-flight + Causal FIFO dependent rapid messages + Mobile result screenshot
    ctx = offline_context(browser, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ru-RU")
    page = ctx.new_page()
    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    assert_start_above_fold(page, dialog, 844)
    page.screenshot(path=OUTPUT / "acceptance-start-mobile.png")

    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")

    # 1a. Hold request and click [data-cancel-turn] -> mark cancelled & block late leakage
    held_cancel = []

    def hold_once(route):
        if not held_cancel:
            held_cancel.append(route)
            return
        route.continue_()

    page.route("**/api/agent", hold_once)
    q.fill("Что такое просадка?")
    send.click()
    user_badges = dialog.get_by_role("log").locator(".mr-fund-turn-state")
    expect(user_badges.last).to_contain_text("Ожидает ответа")
    cancel_btn = dialog.locator("[data-cancel-turn]")
    expect(cancel_btn).to_be_visible()
    cancel_btn.click()
    expect(user_badges.last).to_contain_text("Отменён")
    for r in held_cancel:
        try:
            r.continue_()
        except Exception:
            pass
    page.wait_for_timeout(150)
    assert "от предыдущего пика" not in dialog.get_by_role("log").inner_text()
    page.unroute("**/api/agent")

    # 1b. Causal FIFO queue for dependent rapid turns:
    # Turn 1 held while Turn 2 ("А если на год дольше?") is sent -> Turn 2 stays "В очереди…" until Turn 1 commits,
    # then Turn 2 automatically fires with committed profile and computes 48 мес. & 4,7%!
    held_fifo = []
    fifo_calls = {"n": 0}

    def hold_first_fifo(route):
        fifo_calls["n"] += 1
        if fifo_calls["n"] == 1:
            held_fifo.append(route)
            return
        route.continue_()

    page.route("**/api/agent", hold_first_fifo)
    q.fill("У меня 100 000, хочу 120 000 через три года")
    send.click()
    expect(user_badges.last).to_contain_text("Ожидает ответа")
    q.fill("А если на год дольше?")
    send.click()
    expect(user_badges.last).to_contain_text("В очереди")
    for r in held_fifo:
        r.continue_()
    expect(dialog.get_by_role("log")).to_contain_text("6,3%")
    expect(dialog.get_by_role("log")).to_contain_text("4,7%")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("48 мес.")
    page.unroute("**/api/agent")

    # Finish risk + liquidity on mobile to capture recalculated result screenshot
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    page.wait_for_function(
        "() => { const st = (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}); return st.preliminary === false && !st.awaiting_slot; }",
        timeout=5000,
    )
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("48 мес.")
    expect(dialog.get_by_role("log")).to_contain_text("4,7%")
    page.screenshot(path=OUTPUT / "acceptance-result-mobile.png")

    composer_box = dialog.locator(".mr-fund-composer").bounding_box()
    assert composer_box and composer_box["y"] + composer_box["height"] <= 844

    # Network failure + retry check
    page.route("**/api/agent", lambda route: route.abort())
    q.fill("А есть гарантия?")
    send.click()
    expect(dialog.locator("[data-chat-status]")).to_contain_text("Ответ временно недоступен")
    page.unroute("**/api/agent")
    dialog.get_by_role("button", name="Повторить").click()
    expect(dialog.get_by_role("log")).to_contain_text("стоимость пая может снизиться")
    ctx.close()

    # 2. Responsive widths 320, 390, 768, 1440 px + keyboard Tab / Escape
    for width in (320, 390, 768, 1440):
        c = offline_context(browser, viewport={"width": width, "height": 844}, locale="ru-RU")
        p = c.new_page()
        for route_path in ("/", "/guide", "/compare?funds=152%2C191&criterion=drawdown"):
            p.goto(f"{BASE}{route_path}", wait_until="networkidle")
            assert not p.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"), (
                f"Page overflow on {route_path} at {width}px"
            )
            l, d = open_widget(p)
            assert d.locator(".mr-fund-scroll").evaluate("el => el.scrollWidth <= el.clientWidth"), (
                f"Dialog scroll overflow at {width}px on {route_path}"
            )
            p.keyboard.press("Tab")
            p.keyboard.press("Escape")
            expect(d).to_be_hidden()
            expect(l).to_be_focused()
        c.close()


def measure_demo_rehearsal(browser):
    """Run timed interactive demo rehearsal matching DEMO.md sections."""
    ctx = offline_context(browser, viewport={"width": 1440, "height": 900}, locale="ru-RU")
    page = ctx.new_page()
    timings = {}
    t_all = time.perf_counter()

    # Section 1 (0:00-0:25): Home + free-text start
    t0 = time.perf_counter()
    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.locator("#mr-fund-start-question").fill("У меня 100 000, хочу 120 000 через три года")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    expect(dialog.get_by_role("log")).to_contain_text("6,3%")
    timings["section_1_start_sec"] = round(time.perf_counter() - t0, 2)

    # Section 2 (0:25-1:25): Clarification, recalculation, risk + liquidity confirmation
    t0 = time.perf_counter()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("А если на год дольше?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("4,7%")
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Подбор по условиям")
    q.fill("Почему эти варианты?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("INFL")
    timings["section_2_goal_confirm_sec"] = round(time.perf_counter() - t0, 2)

    # Section 3 (1:25-2:30): INFL vs SUGB compare + bidirectional priority switch + /funds/191 + Back
    t0 = time.perf_counter()
    q.fill("Сравни INFL и SUGB")
    send.click()
    dialog.get_by_role("button", name="Сравнить 2 фонда в таблице").click()
    dialog.locator("[data-priority='drawdown']").click()
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("А у второго какая просадка?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("19,80%")
    q.fill("Мне важнее расходы")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("Порядок изменился")
    q.fill("А у второго какая просадка?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("4,08%")
    dialog.locator("[role=log] a[href='/funds/191']:visible").last.click()
    page.wait_for_url("**/funds/191")
    page.wait_for_load_state("networkidle")
    page.go_back()
    page.wait_for_url(f"{BASE}/")
    timings["section_3_compare_sync_sec"] = round(time.perf_counter() - t0, 2)

    # Section 4 (2:30-3:15): No-loss restriction, educational compare, 100 -> 1B no_match & QQQZZZ
    t0 = time.perf_counter()
    expect(dialog).to_be_visible()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Мне точно нельзя потерять ни рубля")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("учебное сравнение")
    q.fill("Покажи учебное сравнение")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Учебное сравнение")
    q.fill("Что такое QQQZZZ?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("QQQZZZ")
    q.fill("Я передумал, начнём заново")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("без потерь")
    q.fill("У меня 100 ₽, хочу 1 миллиард за 12 месяцев")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Невозможно подобрать фонд на заданных условиях")
    timings["section_4_boundaries_sec"] = round(time.perf_counter() - t0, 2)

    timings["total_automated_sec"] = round(time.perf_counter() - t_all, 2)
    ctx.close()
    print(f"DEMO_TIMING_JSON: {json.dumps(timings, ensure_ascii=False)}")
    return timings


def check_p0_guarantee_invalidation_and_transitions(browser):
    """Exact Chrome 390px repro: confirmed shortlist -> no-loss restriction -> reopen/reload/guide/compare/resume."""
    ctx = offline_context(browser, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.locator("#mr-fund-start-question").fill("У меня 100 000, хочу 120 000 через три года")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()

    card = dialog.locator("[data-agent-card]")
    expect(card).to_contain_text("Подбор по условиям")
    expect(card).to_contain_text("INFL")
    expect(card).to_contain_text("SUGB")
    expect(card).to_contain_text("TBEU")
    expect(card.locator("a[href^='/funds/']:visible")).to_have_count(3)
    expect(card.get_by_role("button", name="Сравнить 3 фонда")).to_be_visible()

    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Мне точно нельзя потерять ни рубля")
    send.click()

    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")
    expect(card.locator("[data-guarantee-card]")).to_be_visible()
    expect(card).not_to_contain_text("Подбор по условиям")
    expect(card.get_by_role("button", name="Сравнить 3 фонда")).to_be_hidden()
    expect(card.locator("a[href^='/funds/']")).to_have_count(0)

    # Check storage persistence guarantees no stale recommendation or selection
    sess_json = page.evaluate("() => JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}')")
    assert sess_json.get("agentState", {}).get("risk_tolerance") == "none"
    assert sess_json.get("agentState", {}).get("fund_ids") == []
    assert sess_json.get("lastAgentPayload", {}).get("evaluation") is None
    assert sess_json.get("lastAgentPayload", {}).get("result_id", "").startswith("guard-")
    ls_sel = page.evaluate("() => JSON.parse(localStorage.getItem('compare.funds.v1') || '[]')")
    assert ls_sel == [], f"Expected cleared selection, got {ls_sel}"

    # Close & reopen widget -> old CTA MUST remain absent
    dialog.get_by_role("button", name="Закрыть диалог").click()
    _, dialog = open_widget(page)
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")
    expect(dialog.locator("[data-agent-card]")).not_to_contain_text("Сравнить 3 фонда")
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']")).to_have_count(0)

    # Full page reload -> reopen -> still restricted & no stale card
    page.reload(wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")
    expect(dialog.locator("[data-agent-card]")).not_to_contain_text("Сравнить 3 фонда")
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']")).to_have_count(0)

    # General educational question MUST NOT lift restriction or restore old card
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Что такое просадка?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("от предыдущего пика")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']")).to_have_count(0)

    # Open /guide -> restricted state reflected, no matched shortlist
    dialog.get_by_role("button", name="Закрыть диалог").click()
    page.goto(f"{BASE}/guide", wait_until="networkidle")
    guide = page.locator("#app finmayak-goal")
    expect(guide).to_contain_text("Невозможно подобрать фонд на заданных условиях")
    expect(guide.locator("[data-outcome='offer']")).to_be_hidden()

    # Open /compare, switch priority to drawdown, return to / & chat -> educational mode still active, criterion synced
    page.goto(f"{BASE}/compare?funds=152%2C191&criterion=fee", wait_until="networkidle")
    page.locator("[data-priority='drawdown']").click()
    expect(page.locator("[data-comparison-result] a").first).to_contain_text("SUGB")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("по просадке")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")

    # Explicit "Покажи учебное сравнение" -> explicitly labeled educational card
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Покажи учебное сравнение")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Учебное сравнение")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Учебный режим")

    # Explicitly relax risk -> resumes picking cleanly
    q.fill("Готов к небольшим колебаниям")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("без потерь")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Подбор по условиям")
    assert not errors, errors
    ctx.close()


def check_p1_goal_reset_target_clear_and_numeric_drawdown(browser):
    """Verify goal reset, 'Цель больше не важна', and numeric drawdown cap neutrality in Chrome + reopen + /guide."""
    ctx = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.locator("#mr-fund-start-question").fill("У меня 100 000, хочу 120 000 через три года")
    dialog.locator("form[data-start-chat] button[type=submit]").click()
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("цель 120 000 ₽")

    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")

    # 1. "Цель больше не важна" removes target, keeps amount & horizon & risk, syncs /guide
    q.fill("Цель больше не важна")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("120 000 ₽")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без цели")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("взнос 100 000 ₽")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("36 мес.")
    expect(dialog.get_by_role("log")).to_contain_text("Целевая сумма не указана")

    dialog.get_by_role("button", name="Закрыть диалог").click()
    page.goto(f"{BASE}/guide", wait_until="networkidle")
    guide = page.locator("#app finmayak-goal")
    expect(guide).to_contain_text("Без целевой суммы")
    expect(guide).not_to_contain_text("120 000,00")

    # 2. Numeric drawdown ("Я готов к просадке 5%") explains limitation neutrally & preserves restriction
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Мне точно нельзя потерять ни рубля")
    send.click()
    q.fill("Я готов к просадке 5%")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text("5%")
    expect(dialog.get_by_role("log")).to_contain_text("без потерь")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("без потерь")

    # 3. Reset goal via "Я передумал, начнём заново", then enter fresh 75k / 24m goal & confirm old goal never returns
    q.fill("Я передумал, начнём заново")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("100 000 ₽")
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("36 мес.")
    expect(dialog.locator("[data-agent-card]")).to_be_hidden()

    q.fill("У меня 75 000 ₽, хочу 90 000 ₽ на 2 года")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("взнос 75 000 ₽")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("цель 90 000 ₽")
    expect(dialog.locator("[data-profile-bar]")).to_contain_text("24 мес.")
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    page.wait_for_function(
        "() => { const st = (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}); return st.preliminary === false && !st.awaiting_slot; }",
        timeout=5000,
    )
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)

    dialog.get_by_role("button", name="Закрыть диалог").click()
    page.goto(f"{BASE}/guide", wait_until="networkidle")
    expect(guide).to_contain_text("75 000")
    expect(guide).to_contain_text("90 000")
    expect(guide).to_contain_text("24 мес.")
    expect(guide).not_to_contain_text("100 000")
    expect(guide).not_to_contain_text("120 000")

    assert not errors, errors
    ctx.close()


def check_tts_long_reply_and_offline_routes(browser):
    """Verify >2990-char replies segment without silent truncation, cancel cleanly, and local MP3 plays with external net off."""
    ctx = offline_context(browser, viewport={"width": 1280, "height": 800}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    long_tail = "КОНЕЦ_ДЛИННОГО_ОТВЕТА_99"
    sentence = "Показатель расходов фонда уже учтён в стоимости пая и публикуется по официальной отчётности за год. "
    long_reply = (sentence * 34).strip() + f" Финальный маркер проверки: {long_tail}."
    assert len(long_reply) > 3200

    tts_bodies = []
    wav_bytes = make_sine_wav(0.25)

    def fake_long_agent(route):
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({
                "reply": long_reply,
                "action": "explain_metric",
                "gesture": "explain",
                "state": {"criterion": "fee", "profile_version": 2, "result_id": "m-2"},
            }),
        )

    def fake_tts(route):
        payload = route.request.post_data_json or {}
        tts_bodies.append(payload.get("text", ""))
        route.fulfill(status=200, content_type="audio/wav", body=wav_bytes)

    page.route("**/api/tts", fake_tts)
    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Озвучка ответов").click()

    page.route("**/api/agent", fake_long_agent)
    dialog.locator("#mr-fund-start-question").fill("Длинный разбор показателей")
    dialog.locator("form[data-start-chat] button[type=submit]").click()

    expect(dialog.get_by_role("log")).to_contain_text(long_tail)
    # Wait for sequential segment requests covering head AND exact tail marker in order!
    for _ in range(50):
        if len(tts_bodies) >= 2 and long_tail in tts_bodies[-1]:
            break
        page.wait_for_timeout(100)
    assert len(tts_bodies) >= 2, f"Expected segmented /api/tts calls, got {len(tts_bodies)}"
    assert long_tail in tts_bodies[-1], f"End marker not in final segment: {tts_bodies}"

    # Verify cancellation & no overlap when toggling audio off and switching mode mid-segment
    tts_bodies.clear()
    wav_long = make_sine_wav(1.2)

    def fake_tts_slow_seg(route):
        payload = route.request.post_data_json or {}
        tts_bodies.append(payload.get("text", ""))
        route.fulfill(status=200, content_type="audio/wav", body=wav_long)

    page.unroute("**/api/tts")
    page.route("**/api/tts", fake_tts_slow_seg)
    dialog.get_by_role("button", name="Озвучка ответов").click()  # off
    dialog.get_by_role("button", name="Озвучка ответов").click()  # re-speak current long line
    for _ in range(25):
        if len(tts_bodies) >= 1:
            break
        page.wait_for_timeout(50)
    audio = page.locator(".mr-fund audio")
    expect(audio).to_have_attribute("src", re.compile(r"^blob:"))
    dialog.get_by_role("button", name="Все действия").click()
    count_at_switch = len(tts_bodies)
    page.wait_for_timeout(300)
    assert len(tts_bodies) == count_at_switch, "Aborted segment loop leaked extra /api/tts call after mode switch"
    expect(audio).to_have_attribute("src", "/static/mr-fund/voice-start.mp3")
    page.unroute("**/api/agent")
    page.unroute("**/api/tts")

    # External internet blocked (only 127.0.0.1 permitted) -> approved local MP3 plays cleanly
    page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1") or r.request.url.startswith("blob:") else r.abort())
    dialog.get_by_role("button", name="Подобрать по цели").click()
    expect(audio).to_have_attribute("src", "/static/mr-fund/voice-question-1.mp3")
    played = audio.evaluate("""el => new Promise(resolve => {
        if (el.currentTime > 0.02 || el.ended) return resolve(true);
        const start = performance.now();
        const check = () => {
            if (el.currentTime > 0.02 || el.ended) return resolve(true);
            if (performance.now() - start > 3000) return resolve(false);
            setTimeout(check, 50);
        };
        check();
    })""")
    assert played, "Local approved MP3 failed to play with external network offline"
    dialog.get_by_role("button", name="Озвучка ответов").click()
    expect(audio).to_have_js_property("paused", True)
    assert not errors, errors
    ctx.close()


def check_state01_educational_badge_persistence_and_screenshots(browser):
    """STATE-01: Educational comparison label stays visible across widget table, /compare, criteria switch, reload, card, Back, reopen; hidden on normal pairs."""
    ctx = offline_context(browser, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/guide", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Мне точно нельзя потерять ни рубля")
    send.click()
    expect(dialog.locator("[data-guarantee-card]")).to_be_visible()

    dialog.locator("[data-quick-reply='Покажи учебное сравнение']").click()
    open_edu_btn = dialog.locator("[data-mr-compare]")
    expect(open_edu_btn).to_contain_text("Открыть учебное сравнение")
    open_edu_btn.click()

    edu_badge = dialog.locator("[data-comparison] [data-educational-badge]")
    expect(edu_badge).to_be_visible()
    expect(edu_badge).to_contain_text("Учебное сравнение")
    expect(edu_badge).to_contain_text("Без рекомендации")
    expect(dialog.locator("#mr-fund-mode-title")).to_contain_text("Учебное сравнение")
    assert dialog.locator(".mr-fund-scroll").evaluate("el => el.scrollWidth <= el.clientWidth")
    page.screenshot(path=OUTPUT / "acceptance-edu-widget-mobile.png")

    full_link = dialog.locator("[data-full-comparison]")
    href = full_link.get_attribute("href")
    assert href and "edu=1" in href, f"Expected edu=1 in full comparison link: {href}"
    for forbidden in ("amount", "target", "months", "risk", "horizon"):
        assert forbidden not in href, f"Unexpected sensitive query key {forbidden} in URL: {href}"

    full_link.click()
    page.wait_for_url("**/compare**")
    assert "edu=1" in page.url, page.url
    page_edu = page.locator("[data-page-educational-badge]")
    expect(page_edu).to_be_visible()
    expect(page_edu).to_contain_text("Учебное сравнение")
    expect(page_edu).to_contain_text("Без рекомендации")
    expect(page.locator("[data-comparison-result]")).to_contain_text("Учебное сравнение")
    assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
    page.screenshot(path=OUTPUT / "acceptance-edu-compare-mobile.png")

    # Priority switch -> criterion=fee + edu=1 + badge survives
    page.locator("[data-priority='fee']").click()
    expect(page.locator("[data-comparison-result] a").first).to_contain_text("INFL")
    expect(page_edu).to_be_visible()
    expect(page.locator(".contest-comparison [data-educational-badge]")).to_be_visible()
    assert "edu=1" in page.url, page.url

    # Hard reload -> badge still visible
    page.reload(wait_until="networkidle")
    expect(page.locator("[data-page-educational-badge]")).to_be_visible()

    # Jump to fund card -> return link -> badge still visible
    page.locator("[data-comparison-result] a[href='/funds/191']").first.click()
    page.wait_for_url("**/funds/191")
    page.locator(".contest-fund-return").click()
    page.wait_for_url("**/compare**")
    expect(page.locator("[data-page-educational-badge]")).to_be_visible()

    # Go to fund card -> browser Back -> badge still visible
    page.locator("[data-comparison-result] a[href='/funds/191']").first.click()
    page.wait_for_url("**/funds/191")
    page.go_back()
    page.wait_for_url("**/compare**")
    expect(page.locator("[data-page-educational-badge]")).to_be_visible()

    # Reopen widget compare -> badge still visible
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Сравнить фонды").click()
    expect(dialog.locator("[data-comparison] [data-educational-badge]")).to_be_visible()
    expect(dialog.locator("#mr-fund-mode-title")).to_contain_text("Учебное сравнение")

    # Relax risk -> educational badge clears cleanly & normal compare shows NO educational badge
    dialog.get_by_role("button", name="Все действия").click()
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Готов к небольшим колебаниям")
    send.click()
    expect(dialog.locator("[data-profile-bar]")).not_to_contain_text("без потерь")
    ctx.close()

    # Normal manual comparison desktop check: NO educational badge
    ctx_desk = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    p_desk = ctx_desk.new_page()
    p_desk.goto(f"{BASE}/compare?funds=152%2C191&criterion=drawdown", wait_until="networkidle")
    expect(p_desk.locator("[data-comparison-result] a").first).to_contain_text("SUGB")
    expect(p_desk.locator("[data-page-educational-badge]")).to_be_hidden()
    expect(p_desk.locator("[data-educational-badge]")).to_be_hidden()
    assert "Учебное сравнение" not in p_desk.locator(".contest-compare-slot").inner_text()
    p_desk.screenshot(path=OUTPUT / "acceptance-manual-compare-desktop.png")
    ctx_desk.close()
    assert not errors, errors


def check_state02_guide_reset_and_single_manual_preserve(browser):
    """STATE-02 & STATE-03: /guide restart preserves 0, 1 (2->remove->1->reset), and 2 manual funds while resetting goal cleanly."""
    # Path A: 2 manual funds -> goal -> /guide Начать заново
    ctx = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/guide", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")
    q.fill("Сравни INFL и SUGB")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("Сравнение:")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("INFL")
    expect(dialog.locator("[data-agent-card]")).to_contain_text("SUGB")
    q.fill("У меня 100 000, хочу 120 000 через три года")
    send.click()
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    page.wait_for_function(
        "() => { const st = (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}); return st.preliminary === false && !st.awaiting_slot; }",
        timeout=5000,
    )
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)
    dialog.get_by_role("button", name="Закрыть диалог").click()

    pre_ver = page.evaluate("() => (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}).profile_version || 1")
    page.goto(f"{BASE}/guide", wait_until="networkidle")
    page.locator("[data-action='restart']").click()
    expect(page.locator("[data-goal-question]")).to_contain_text("Какая у вас задача")

    after_a = page.evaluate("""() => ({
      selection: JSON.parse(localStorage.getItem('compare.funds.v1') || '[]'),
      agentState: JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}
    })""")
    assert set(after_a["selection"]) == {"152", "191"}, after_a
    assert set(after_a["agentState"].get("manual_compare_ids") or []) == {"152", "191"}, after_a
    assert after_a["agentState"].get("fund_ids") == [], after_a
    assert after_a["agentState"].get("amount_rub") is None, after_a
    assert after_a["agentState"].get("result_id", "").startswith("reset-"), after_a
    assert int(after_a["agentState"].get("profile_version", 0)) > int(pre_ver), after_a

    page.reload(wait_until="networkidle")
    after_reload = page.evaluate("() => JSON.parse(localStorage.getItem('compare.funds.v1') || '[]')")
    assert set(after_reload) == {"152", "191"}, after_reload
    ctx.close()

    # Path B: 2 manual -> remove INFL in chat -> 1 -> goal -> /guide Начать заново -> preserves 1 fund ["152"]
    ctx_b = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    p_b = ctx_b.new_page()
    p_b.goto(f"{BASE}/guide", wait_until="networkidle")
    _, dlg_b = open_widget(p_b)
    dlg_b.get_by_role("button", name="Объясни по-простому").click()
    qb = dlg_b.get_by_label("Ваш вопрос")
    sb = dlg_b.get_by_role("button", name="Отправить")
    qb.fill("Сравни INFL и SUGB")
    sb.click()
    expect(dlg_b.locator("[data-agent-card]")).to_contain_text("INFL")
    qb.fill("Убери INFL")
    sb.click()
    expect(dlg_b.get_by_role("log")).to_contain_text("SUGB")
    qb.fill("У меня 100 000, хочу 120 000 через три года")
    sb.click()
    dlg_b.locator("[data-quick-reply]", has_text="Умеренное").click()
    dlg_b.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    expect(dlg_b.locator("[data-agent-card]")).to_contain_text("Подбор по условиям")
    dlg_b.get_by_role("button", name="Закрыть диалог").click()

    p_b.goto(f"{BASE}/guide", wait_until="networkidle")
    p_b.locator("[data-action='restart']").click()
    after_b = p_b.evaluate("""() => ({
      selection: JSON.parse(localStorage.getItem('compare.funds.v1') || '[]'),
      manual: (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}).manual_compare_ids || []
    })""")
    assert after_b["selection"] == ["152"], after_b
    assert after_b["manual"] == ["152"], after_b
    ctx_b.close()

    # Path C: 0 manual -> goal -> reset -> manual compare works cleanly
    ctx_c = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    p_c = ctx_c.new_page()
    p_c.goto(f"{BASE}/guide", wait_until="networkidle")
    guide = p_c.locator("#app finmayak-goal")
    guide.locator("[data-option='save']").click()
    guide.get_by_label("Первоначальный взнос, ₽").fill("100000")
    guide.get_by_role("button", name="Дальше").click()
    guide.get_by_label("Желаемая сумма, ₽").fill("120000")
    guide.get_by_role("button", name="Дальше").click()
    guide.get_by_label("Срок в месяцах").fill("36")
    guide.get_by_role("button", name="Дальше").click()
    guide.locator("[data-option='locked']").click()
    guide.locator("[data-option='moderate']").click()
    guide.locator("[data-option='drawdown']").click()
    guide.locator("[data-action='restart']").click()
    assert p_c.evaluate("() => JSON.parse(localStorage.getItem('compare.funds.v1') || '[]')") == []
    _, dlg_c = open_widget(p_c)
    dlg_c.get_by_role("button", name="Объясни по-простому").click()
    dlg_c.get_by_label("Ваш вопрос").fill("Сравни INFL и SUGB")
    dlg_c.get_by_role("button", name="Отправить").click()
    dlg_c.get_by_role("button", name="Сравнить 2 фонда в таблице").click()
    expect(dlg_c.locator("[data-educational-badge]")).to_be_hidden()
    ctx_c.close()
    assert not errors, errors


def check_hardening_followup_e2e(browser):
    """Verify live version/state preservation on repeated cached question, non-blocked salary query, and 3y INFL matching /funds/191."""
    ctx = offline_context(browser, viewport={"width": 1280, "height": 840}, locale="ru-RU")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    page.goto(f"{BASE}/", wait_until="networkidle")
    _, dialog = open_widget(page)
    dialog.get_by_role("button", name="Объясни по-простому").click()
    q = dialog.get_by_label("Ваш вопрос")
    send = dialog.get_by_role("button", name="Отправить")

    # 1. Compare pair -> ask "Что такое пай?" at early profile_version
    q.fill("Сравни INFL и SUGB")
    send.click()
    expect(dialog.locator("[data-agent-card]")).to_contain_text("INFL")
    q.fill("Что такое пай?")
    send.click()
    expect(dialog.get_by_role("log")).to_contain_text(re.compile(r"дол[юя] в общем"))

    # 2. Advance profile_version with full goal flow -> repeat identical "Что такое пай?" (hits server ResponseCache!)
    q.fill("У меня 100 000, хочу 120 000 через три года")
    send.click()
    dialog.locator("[data-quick-reply]", has_text="Умеренное").click()
    dialog.locator("[data-quick-reply]", has_text="Нет, готов ждать").click()
    page.wait_for_function(
        "() => { const st = (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {}); return st.preliminary === false && !st.awaiting_slot; }",
        timeout=5000,
    )
    expect(dialog.locator("[data-agent-card] a[href^='/funds/']:visible")).to_have_count(3)
    pre_repeat_state = page.evaluate(
        "() => (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {})"
    )
    pre_ver = int(pre_repeat_state.get("profile_version") or 1)
    assert pre_ver >= 4, pre_repeat_state

    agent_replies = []

    def capture_agent(resp):
        if resp.url.endswith("/api/agent") and resp.request.method == "POST":
            try:
                agent_replies.append(resp.json())
            except Exception:
                pass

    page.on("response", capture_agent)
    q.fill("Что такое пай?")
    send.click()
    # The reference answer hides the old shortlist. Verify the selected IDs below.
    expect(dialog.locator("[data-agent-card]")).to_be_hidden()
    expect(dialog.locator("p[data-role='agent']", has_text=re.compile(r"дол[юя] в общем"))).to_have_count(2)

    post_repeat_state = page.evaluate(
        "() => (JSON.parse(sessionStorage.getItem('finmayak.contest.v2') || '{}').agentState || {})"
    )
    assert int(post_repeat_state.get("profile_version") or 0) >= pre_ver, (pre_ver, post_repeat_state)
    assert post_repeat_state["fund_ids"] == pre_repeat_state["fund_ids"]
    assert post_repeat_state.get("result_id") == pre_repeat_state.get("result_id"), (pre_repeat_state, post_repeat_state)
    assert agent_replies and agent_replies[-1].get("cache_hit") is True, agent_replies

    # 3. Legitimate financial question mentioning salary ("зарплату") must NOT false-trigger RBAC denial
    q.fill("Мне перечислили зарплату, что такое пай?")
    send.click()
    expect(dialog.locator("p[data-role='agent']").last).to_contain_text(re.compile(r"часть общего портфеля|дол[юя] в общем"))
    assert "Недостаточно прав доступа" not in dialog.get_by_role("log").inner_text()

    # 4. Real INFL 3y return in chat matches exact period & date shown on /funds/191
    fund_191_html = page.request.get(f"{BASE}/funds/191").text()
    m_191 = re.search(r'<script[^>]*data-page="app"[^>]*>(.*?)</script>', fund_191_html, re.S)
    assert m_191, "Missing data-page app payload on /funds/191"
    fund_191_props = ((json.loads(m_191.group(1)).get("props") or {}).get("fund") or {})
    ret_map_191 = {row["period"]: row for row in (fund_191_props.get("returns") or []) if isinstance(row, dict)}
    r3y = ret_map_191["3y"]
    r1y = ret_map_191["1y"]
    fmt_pct = lambda v: f"{'+' if v >= 0 else ''}{v * 100:.2f}".replace(".", ",") + "%"
    fmt_dt = lambda s: f"{s[8:10]}.{s[5:7]}.{s[:4]}"
    expected_3y_pct = fmt_pct(float(r3y["return_fraction"]))
    expected_3y_dt = fmt_dt(str(r3y["as_of_date"]))
    unexpected_1y_pct = fmt_pct(float(r1y["return_fraction"]))

    q.fill("Какая доходность у INFL за 3 года?")
    send.click()
    infl_msg = dialog.locator("p[data-role='agent']").last
    expect(infl_msg).to_contain_text("3 года")
    expect(infl_msg).to_contain_text(expected_3y_pct)
    expect(infl_msg).to_contain_text(expected_3y_dt)
    assert unexpected_1y_pct not in infl_msg.inner_text()

    evidence = dialog.locator("[data-fund-evidence]")
    expect(evidence).to_contain_text("Историческая доходность за 3 года")
    expect(evidence).to_contain_text(expected_3y_pct)
    expect(evidence).not_to_contain_text(unexpected_1y_pct)

    q.fill("Покажи фонды с золотом")
    send.click()
    result_card = dialog.locator("[data-agent-card]")
    expect(result_card).to_contain_text("Результаты поиска")
    expect(result_card.locator("a[href^='/funds/']")).to_have_count(4)
    q.fill("А у самого подходящего какие расходы?")
    send.click()
    expect(dialog.locator("p[data-role='agent']").last).to_contain_text("Какой критерий вам важнее")
    expect(dialog.get_by_role("button", name="Сравнить по расходам", exact=True)).to_be_visible()
    expect(result_card).to_be_hidden()
    assert len(page.evaluate("JSON.parse(sessionStorage.getItem('finmayak.contest.v2')).agentState.last_search_ids")) == 4

    dialog.get_by_role("button", name="Закрыть диалог").click()
    page.goto(f"{BASE}/funds/191", wait_until="networkidle")
    body_191 = page.locator("body")
    expect(body_191).to_contain_text("Доходность за 3 года")
    expect(body_191).to_contain_text(expected_3y_pct)
    expect(body_191).to_contain_text(expected_3y_dt)

    assert not errors, errors
    ctx.close()


def check_idle_mascot_animation(browser) -> None:
    """Verify Mr. Fund visibly animates in idle dock and dialog presenter, while honoring reduced motion."""
    def _mean_pixel_delta(shot_a: bytes, shot_b: bytes) -> float:
        img_a = Image.open(io.BytesIO(shot_a)).convert("RGB")
        img_b = Image.open(io.BytesIO(shot_b)).convert("RGB")
        diff = ImageChops.difference(img_a, img_b)
        channel_means = ImageStat.Stat(diff).mean
        return sum(channel_means) / len(channel_means)

    ctx = offline_context(browser, viewport={"width": 1280, "height": 820})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

    webp_resp = page.request.get(f"{BASE}/static/mr-fund/idle.webp")
    assert webp_resp.status == 200, f"idle.webp status {webp_resp.status}"
    webm_resp = page.request.get(f"{BASE}/static/mr-fund/idle.webm")
    assert webm_resp.status == 200, f"idle.webm status {webm_resp.status}"

    page.goto(f"{BASE}/", wait_until="networkidle")
    actor = page.locator(".mr-fund-launcher .mr-fund-actor")
    img = actor.locator("img")
    expect(actor).to_have_attribute("data-idle-mode", "animated")
    expect(img).to_have_attribute("src", "/static/mr-fund/idle.webp")
    page.wait_for_function(
        "() => { const el = document.querySelector('.mr-fund-launcher .mr-fund-actor img'); return el && el.complete && el.naturalWidth === 384; }",
        timeout=5000,
    )
    # Wait for any initial offer hint clip to finish (or verify while video is hidden)
    dock_video = actor.locator("video")
    if dock_video.is_visible():
        expect(dock_video).to_be_hidden(timeout=7000)

    def motion_delta(node):
        # The idle rig breathes symmetrically. Two frames either side of an apex
        # can be identical. Sample several phases without lowering the threshold.
        frames = [node.screenshot()]
        for ms in (290, 420, 510, 375):
            page.wait_for_timeout(ms)
            frames.append(node.screenshot())
        return max(_mean_pixel_delta(a,b) for i,a in enumerate(frames) for b in frames[i+1:])

    dock_delta = motion_delta(actor)
    assert dock_delta > 0.25, f"Expected live idle dock animation delta > 0.25, got {dock_delta:.4f}"

    # Open dialog and confirm presenter mascot also continuously animates when idle
    page.locator(".mr-fund-launcher").click()
    dialog = page.locator("#mr-fund-dialog")
    expect(dialog).to_be_visible()
    stage_actor = dialog.locator(".mr-fund-presenter .mr-fund-actor")
    expect(stage_actor).to_have_attribute("data-idle-mode", "animated")
    expect(stage_actor.locator("img")).to_have_attribute("src", "/static/mr-fund/idle.webp")
    if stage_actor.locator("video").is_visible():
        expect(stage_actor.locator("video")).to_be_hidden(timeout=8000)

    stage_delta = motion_delta(stage_actor)
    assert stage_delta > 0.25, f"Expected live idle dialog presenter delta > 0.25, got {stage_delta:.4f}"
    ctx.close()

    # Verify prefers-reduced-motion keeps static standing sprite
    red_ctx = offline_context(browser, viewport={"width": 1280, "height": 820}, reduced_motion="reduce")
    red_page = red_ctx.new_page()
    red_page.goto(f"{BASE}/", wait_until="networkidle")
    red_actor = red_page.locator(".mr-fund-launcher .mr-fund-actor")
    expect(red_actor).to_have_attribute("data-idle-mode", "static")
    expect(red_actor.locator("img")).to_have_attribute("src", "/static/mr-fund/standing.webp")
    expect(red_actor.locator("video")).to_be_hidden()
    assert not errors, errors
    red_ctx.close()


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            check_health_and_fingerprint(browser)
            check_free_text_sync_and_two_way_compare(browser)
            check_p0_diff_budget_stale_and_set_removal(browser)
            check_p0_guarantee_invalidation_and_transitions(browser)
            check_p1_goal_reset_target_clear_and_numeric_drawdown(browser)
            check_state01_educational_badge_persistence_and_screenshots(browser)
            check_state02_guide_reset_and_single_manual_preserve(browser)
            check_compare_pages_and_screenshots(browser)
            check_tts_wav_playback_csp_and_queue(browser)
            check_tts_long_reply_and_offline_routes(browser)
            check_concurrency_cancel_retry_and_mobile_layouts(browser)
            check_hardening_followup_e2e(browser)
            check_idle_mascot_animation(browser)
            measure_demo_rehearsal(browser)
        finally:
            browser.close()
    print("ALL ACCEPTANCE BROWSER CHECKS PASSED")
