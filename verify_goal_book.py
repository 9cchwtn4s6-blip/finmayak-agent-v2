"""Opt-in live mobile test with synthetic messages. Requires a local server with GigaChat."""
import os
from verify_mr_fund import open_widget, sync_playwright, expect

URL = os.getenv("MR_FUND_LOCAL_URL", "http://127.0.0.1:8800")


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)

        def open_chat():
            page = ctx.new_page()
            page.set_default_timeout(7000)
            page.goto(URL)
            _, dialog = open_widget(page)
            dialog.get_by_role("button", name="Объясни по-простому").click()
            return page, dialog

        def ask(text="", switch=""):
            with page.expect_response("**/api/agent", timeout=35000) as response:
                if switch:
                    dialog.locator(f"[data-switch-goal={switch}]").click()
                else:
                    dialog.get_by_label("Ваш вопрос").fill(text)
                    dialog.get_by_role("button", name="Отправить").click()
            data = response.value.json()
            print(data["mode"], data.get("tools_called"), data.get("fallback_reason"), flush=True)
            page.wait_for_timeout(450)
            assert not data["model_failed"] and data["mode"] == "cloud"
            return data

        page, dialog = open_chat()
        first = ask("Две цели: квартира 500 000 ₽ на 5 лет и подушка 100 000 ₽ на 6 месяцев")
        assert first["state"]["active_goal"] == "reserve"
        expect(dialog.locator("[data-switch-goal=reserve]")).to_be_disabled()
        explanation = ask("Объясни простыми словами, что такое пай?")
        assert "cloud.verify_sources" in explanation["tools_called"]
        home = ask(switch="home")
        assert home["state"]["amount_rub"] == 500000
        changed = ask("Измени срок на 4 года")
        assert changed["state"]["horizon_months"] == 48
        dialog.locator(".mr-fund-memory summary").click()
        dialog.locator("[data-memory=save]").click()
        page, dialog = open_chat()
        dialog.locator(".mr-fund-memory summary").click()
        dialog.locator("[data-memory=load]").click()
        expect(dialog.locator("[data-switch-goal=home]")).to_be_disabled()
        restored = ask(switch="reserve")
        assert restored["state"]["amount_rub"] == 100000 and restored["state"]["horizon_months"] == 6
        assert restored["state"]["goals"]["home"]["horizon_months"] == 48
        assert restored["state"]["speech"] == "simple"
        compare = ask("Сравни SUGB и INFL по расходам и доходности за год и за три года, посчитай разницу и объясни")
        assert compare["tools_called"].count("calculator.difference") == 3
        assert compare["state"]["active_goal"] == "reserve"
        assert "verify.catalog" in compare["tools_called"]
        print("OK")
        browser.close()


if __name__ == "__main__":
    run()
