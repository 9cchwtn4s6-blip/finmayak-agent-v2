import asyncio
import csv
import io
import json
import unittest
from dataclasses import replace
from decimal import Decimal

from catalog import compare_selected, load_catalog
from dialogue import Session, interpret_offline, respond_context
from planner import GoalInput, compute_required_rate, evaluate_goal
import server


async def call_asgi(app, method: str, path: str, body: dict | bytes | None = None, *,
                    inertia: bool = False) -> tuple[int, dict, bytes]:
    if isinstance(body, (bytes, bytearray)):
        raw_body = bytes(body)
        headers = [(b"content-type", b"application/json")]
    elif body is not None:
        raw_body = json.dumps(body).encode("utf-8")
        headers = [(b"content-type", b"application/json")]
    else:
        raw_body = b""
        headers = []

    if inertia:
        headers.append((b"x-inertia", b"true"))
    path, _, query = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query.encode("ascii"),
        "headers": headers,
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }
    messages = [{"type": "http.request", "body": raw_body, "more_body": False}]
    sent = []

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(msg):
        sent.append(msg)

    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    resp_body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    resp_headers = {k.decode("latin1"): v.decode("latin1") for k, v in start.get("headers", [])}
    return start["status"], resp_headers, resp_body


class PlannerAndWebTests(unittest.TestCase):
    def setUp(self):
        self.funds = load_catalog()

    def test_public_catalog_paginates_and_filters_offline(self):
        async def get_page(path):
            status, headers, body = await call_asgi(server.app, "GET", path, inertia=True)
            self.assertEqual(status, 200)
            self.assertEqual(headers["x-inertia"], "true")
            return json.loads(body)["props"]

        async def check_catalog():
            first = (await get_page("/funds"))["funds"]
            ids = []
            paginator = first
            while True:
                self.assertEqual(paginator["total"], 376)
                ids.extend(row["id"] for row in paginator["data"])
                if not paginator["next_page_url"]:
                    break
                paginator = (await get_page(paginator["next_page_url"]))["funds"]
            self.assertEqual(first["last_page"], 8)
            self.assertEqual(len(ids), 376)
            self.assertEqual(len(set(ids)), len(ids))
            self.assertEqual(paginator["current_page"], first["last_page"])
            self.assertEqual((await get_page("/funds?group=cm"))["funds"]["total"], 20)
            self.assertEqual((await get_page("/funds?group=bd"))["funds"]["total"], 143)
            self.assertEqual((await get_page("/funds?scope=unrated"))["funds"]["total"], 164)
            found = (await get_page("/funds?q=INFL"))["funds"]["data"]
            self.assertEqual([row["id"] for row in found], [191])
            self.assertEqual((await get_page(f"/funds/{ids[-1]}"))["fund"]["id"], ids[-1])

            compare = await get_page("/compare?funds=152%2C191%2C152")
            self.assertEqual(compare["ids"], ["152", "191"])
            self.assertEqual(len(compare["funds"]), 2)

        asyncio.run(check_catalog())

    def test_calculator_100k_to_120k_for_12_and_36_months(self):
        r12 = compute_required_rate(100000, 120000, 12)
        self.assertEqual(r12.status, "ok")
        self.assertAlmostEqual(r12.cagr_percent, 20.0, places=4)
        self.assertEqual(r12.cagr_display, "20,0%")

        r36 = compute_required_rate(100000, 120000, 36)
        self.assertEqual(r36.status, "ok")
        self.assertAlmostEqual(r36.cagr_percent, 6.2658569, places=4)
        self.assertEqual(r36.cagr_display, "6,3%")

    def test_calculator_validation_optional_and_extreme(self):
        bad = compute_required_rate(0, 120000, 0)
        self.assertEqual(bad.status, "invalid")
        self.assertIn("amount", bad.errors)
        self.assertIn("months", bad.errors)

        skipped = compute_required_rate(100000, None, 12, target_skipped=True)
        self.assertEqual(skipped.status, "missing_target")
        self.assertIsNone(skipped.cagr_percent)

        no_growth = compute_required_rate(100000, 90000, 12)
        self.assertEqual(no_growth.status, "no_growth_needed")
        self.assertEqual(no_growth.cagr_percent, 0.0)

        extreme = compute_required_rate(1, 1e300, 1)
        self.assertEqual(extreme.status, "overflow")
        self.assertIsNone(extreme.cagr_percent)
        self.assertIn("за пределами числового диапазона", extreme.cagr_display)

    def test_unrealistic_goal_100_to_1_billion_has_no_match(self):
        ev = evaluate_goal(
            GoalInput(
                goal_kind="grow",
                amount=100,
                target=1_000_000_000,
                months=12,
                liquidity="locked",
                risk_tolerance="high",
                criterion="drawdown",
            ),
            self.funds,
        )
        self.assertEqual(ev.status, "no_match")
        self.assertEqual(ev.ranked_funds, ())
        self.assertIn("999 999 900%", ev.rate.cagr_display)
        self.assertGreaterEqual(len(ev.adjustments), 3)
        self.assertTrue(ev.educational_funds)

    def test_high_goal_at_120_months_never_suggests_same_120_months(self):
        ev = evaluate_goal(
            GoalInput(
                goal_kind="grow",
                amount=100,
                target=1_000_000_000,
                months=120,
                liquidity="locked",
                risk_tolerance="high",
                criterion="drawdown",
            ),
            self.funds,
        )
        self.assertEqual(ev.status, "no_match")
        for adj in ev.adjustments:
            if adj.field == "months":
                self.assertGreater(int(adj.new_value), 120)

    def test_low_budget_100_rub_returns_unconfirmed_budget_not_matched(self):
        ev = evaluate_goal(
            GoalInput(
                goal_kind="save",
                amount=100,
                target=110,
                months=36,
                liquidity="locked",
                risk_tolerance="moderate",
                criterion="drawdown",
            ),
            self.funds,
        )
        self.assertEqual(ev.status, "unconfirmed_budget")
        self.assertEqual(ev.ranked_funds, ())
        self.assertEqual(ev.fund_min_notes["191"]["status"], "indicative_above")
        self.assertEqual(ev.fund_min_notes["152"]["status"], "indicative_above")
        self.assertTrue(ev.educational_funds)

    def test_unknown_risk_does_not_escalate_and_strict_no_loss_blocks(self):
        unknown_ev = evaluate_goal(
            GoalInput(
                goal_kind="explore",
                amount=100000,
                target=120000,
                months=36,
                liquidity="unknown",
                risk_tolerance="unknown",
            ),
            self.funds,
        )
        self.assertEqual(unknown_ev.status, "matched")
        self.assertIn(unknown_ev.recommended_group, {"money", "bonds"})
        self.assertNotEqual(unknown_ev.recommended_group, "stocks")

        strict_ev = evaluate_goal(
            GoalInput(
                goal_kind="cushion",
                amount=100000,
                target=110000,
                months=12,
                liquidity="anytime",
                risk_tolerance="none",
            ),
            self.funds,
        )
        self.assertEqual(strict_ev.status, "no_match")
        self.assertEqual(strict_ev.ranked_funds, ())

    def test_unverified_and_verified_minimums_and_missing_filter(self):
        ev = evaluate_goal(
            GoalInput(amount=100000, target=120000, months=36, risk_tolerance="moderate"),
            self.funds,
        )
        self.assertEqual(ev.status, "matched")
        self.assertTrue(any("не подтверждена" in note for note in ev.missing_data_notes))

        verified_high = tuple(
            replace(f, min_amount=Decimal("200000"), min_amount_verified=True) if f.id == "152" else f
            for f in self.funds
        )
        ev_filtered = evaluate_goal(
            GoalInput(amount=100000, target=120000, months=36, risk_tolerance="moderate", group_override="bonds"),
            verified_high,
        )
        self.assertNotIn("152", [f.id for f in ev_filtered.ranked_funds])

        ev_opif = evaluate_goal(
            GoalInput(amount=100000, target=120000, months=36, risk_tolerance="moderate", kind_filter="ОПИФ", group_override="bonds"),
            self.funds,
        )
        self.assertEqual(ev_opif.status, "no_match_filter")
        self.assertEqual(ev_opif.adjustments[0].field, "kind_filter")

    def test_compare_selected_order_cross_group_and_missing_drawdown(self):
        dd_cmp = compare_selected(self.funds, ["191", "152"], "drawdown")
        self.assertEqual([f.label for f in dd_cmp.ordered], ["SUGB", "INFL"])
        self.assertFalse(dd_cmp.cross_group)

        fee_cmp = compare_selected(self.funds, ["191", "152"], "fee")
        self.assertEqual([f.label for f in fee_cmp.ordered], ["INFL", "SUGB"])

        cross = compare_selected(self.funds, ["191", "180"], "drawdown")
        self.assertTrue(cross.cross_group)
        self.assertTrue(any("разным группам" in w for w in cross.warnings))

        missing_dd = compare_selected(self.funds, ["276", "191"], "drawdown")
        self.assertEqual(missing_dd.ordered[-1].id, "276")
        self.assertEqual(missing_dd.missing_or_incomparable_ids, ("276",))

    def test_offline_guarantee_and_context_dialogue(self):
        intent = interpret_offline("А есть гарантия?")
        self.assertTrue(intent.guarantee)

        sess = Session(group="bonds", criterion="drawdown")
        new_sess, reply = respond_context(sess, interpret_offline("Мне важнее расходы"), self.funds, selected_ids=["191", "152"])
        self.assertEqual(new_sess.criterion, "fee")
        self.assertIn("INFL", reply)

    def test_verified_minimums_are_filtered_before_choosing_three_funds(self):
        funds = tuple(
            replace(fund, min_amount=Decimal("200000"), min_amount_verified=True)
            if fund.id in {"191", "152"} else fund
            for fund in self.funds
        )
        result = evaluate_goal(
            GoalInput(amount=100000, target=120000, months=36, group_override="bonds", criterion="fee"),
            funds,
        )
        self.assertEqual(result.status, "matched")
        self.assertEqual([fund.id for fund in result.ranked_funds], ["131", "276"])
        self.assertEqual(result.comparable_count, 2)

    def test_finite_large_amounts_and_fractional_rubles_remain_serializable(self):
        for inputs, expected_status in (
            ({"amount": 1e308, "target": 1.7e308, "months": 1}, 200),
            ({"amount": 1e30, "target": 1.01e30, "months": 12}, 200),
            ({"amount": 10**400, "target": 120000, "months": 12}, 422),
            ({"amount": 100, "target": 120, "months": "1" * 5000}, 422),
        ):
            with self.subTest(months=str(inputs["months"])[:10], status=expected_status):
                status, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/evaluate", inputs))
                self.assertEqual(status, expected_status)
                self.assertIsInstance(json.loads(body)["rate"], dict)
        for amount, value in ((1e30, "1,00E+30 ₽"), (0.5, "0,50 ₽")):
            status, _, body = asyncio.run(
                call_asgi(server.app, "POST", "/api/compare", {"fund_ids": ["191", "152"], "example_amount": amount})
            )
            self.assertEqual(status, 200)
            self.assertIn(value, json.loads(body)["simple_example"])

    def test_api_evaluate_extreme_and_bad_inputs_never_500(self):
        # 1) 1e300 extreme target returns finite JSON 200 without Infinity
        status, _, body = asyncio.run(
            call_asgi(server.app, "POST", "/api/evaluate", {"amount": 1, "target": 1e300, "months": 1})
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["status"], "no_match")
        self.assertEqual(data["rate"]["status"], "overflow")
        self.assertIsNone(data["rate"]["cagr_percent"])

        # 2) months="Infinity", fractional months="12.8", 12.8, bad strings return 422 structured errors
        for bad_months in ("Infinity", "12.8", 12.8, "abc", 0, -3, True):
            with self.subTest(months=bad_months):
                status, _, body = asyncio.run(
                    call_asgi(server.app, "POST", "/api/evaluate", {"amount": 100000, "target": 120000, "months": bad_months})
                )
                self.assertEqual(status, 422)
                err_data = json.loads(body)
                self.assertIn("months", err_data["errors"])

        # 3) Malformed JSON and non-object JSON return 400 across all POST endpoints
        for endpoint in ("/api/evaluate", "/api/compare", "/api/chat"):
            status, _, _ = asyncio.run(call_asgi(server.app, "POST", endpoint, b"{broken"))
            self.assertEqual(status, 400)
            status, _, _ = asyncio.run(call_asgi(server.app, "POST", endpoint, b"[1, 2, 3]"))
            self.assertEqual(status, 400)

        # 4) Wrong types on /api/compare and /api/chat return 400
        status, _, _ = asyncio.run(call_asgi(server.app, "POST", "/api/compare", {"fund_ids": "191", "criterion": "fee"}))
        self.assertEqual(status, 400)
        status, _, _ = asyncio.run(call_asgi(server.app, "POST", "/api/compare", {"fund_ids": ["191"], "criterion": "bad"}))
        self.assertEqual(status, 400)
        status, _, _ = asyncio.run(call_asgi(server.app, "POST", "/api/chat", {"message": "   "}))
        self.assertEqual(status, 400)
        status, _, _ = asyncio.run(call_asgi(server.app, "POST", "/api/chat", {"message": "hi", "session": []}))
        self.assertEqual(status, 400)

    def test_web_routes_and_api_endpoints(self):
        boot = server.bootstrap_payload()
        self.assertEqual(boot["fund_count"], 376)
        self.assertIn("207", {fund["id"] for fund in boot["funds"]})
        self.assertIn("SUGB", boot["demo_intro"])
        self.assertIn("INFL", boot["demo_intro"])

        for route in ("/", "/guide", "/funds", "/funds/191", "/compare", "/methodology"):
            status, _, body = asyncio.run(call_asgi(server.app, "GET", route))
            self.assertEqual(status, 200)
            self.assertIn("ФинМаяк".encode("utf-8"), body)
            self.assertIn(b'<script data-page="app"', body)
            if route == "/guide":
                self.assertIn(b"contest/goal", body)
                self.assertNotIn(b"<iframe", body)
            self.assertNotIn(b'mc.yandex.ru/metrika', body)

        status, headers, catalog_csv = asyncio.run(call_asgi(server.app, "GET", "/api/snapshot.csv"))
        self.assertEqual(status, 200)
        self.assertIn("funds.csv", headers["content-disposition"])
        self.assertGreater(int(headers["content-length"]), 0)
        self.assertEqual(len(list(csv.DictReader(io.StringIO(catalog_csv.decode("utf-8-sig"))))), 376)

        status, _, body = asyncio.run(
            call_asgi(
                server.app,
                "POST",
                "/api/evaluate",
                {"amount": 100000, "target": 120000, "months": 12, "risk_tolerance": "moderate"},
            )
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["rate"]["cagr_display"], "20,0%")

        status, _, body = asyncio.run(
            call_asgi(
                server.app,
                "POST",
                "/api/compare",
                {"fund_ids": ["191", "152"], "criterion": "fee"},
            )
        )
        self.assertEqual(status, 200)
        cmp_data = json.loads(body)
        self.assertEqual([f["label"] for f in cmp_data["ordered"]], ["INFL", "SUGB"])

        status, _, body = asyncio.run(
            call_asgi(
                server.app,
                "POST",
                "/api/chat",
                {"message": "Что такое просадка?", "selected_ids": ["191", "152"], "offline": True},
            )
        )
        self.assertEqual(status, 200)
        chat_data = json.loads(body)
        self.assertIn("просадка", chat_data["reply"].lower())

    def test_multi_factor_quality_selection_and_diversification(self):
        from contest_catalog import load_public_catalog
        pub_funds = load_public_catalog()
        # 1) Money market tie-break picks lowest fee (LQDT 0.28%) before alphabetical higher-fee AKMM (0.64%)
        money_ev = evaluate_goal(
            GoalInput(goal_kind="cushion", amount=100000, target_skipped=True, months=6, risk_tolerance="low", liquidity="anytime", criterion="drawdown"),
            pub_funds,
        )
        self.assertEqual(money_ev.recommended_group, "money")
        self.assertGreaterEqual(len(money_ev.ranked_funds), 2)
        self.assertNotEqual(money_ev.ranked_funds[0].label, "AKMM")
        self.assertEqual(len({f.manager for f in money_ev.ranked_funds}), len(money_ev.ranked_funds))

        # 2) Long-term equity growth selects diversified low-fee stocks-value leaders, NOT duplicate-UK 4.22% / 2-star funds
        grow_ev = evaluate_goal(
            GoalInput(goal_kind="grow", amount=500000, target=1000000, months=60, risk_tolerance="high", liquidity="locked", criterion="drawdown"),
            pub_funds,
        )
        self.assertEqual(grow_ev.recommended_group, "stocks-value")
        self.assertEqual(len(grow_ev.ranked_funds), 3)
        self.assertTrue(all((f.stars or 0) >= 4 and float(f.fee or 99) < 1.5 for f in grow_ev.ranked_funds))
        self.assertEqual(len({f.manager for f in grow_ev.ranked_funds}), 3)

        # 3) Moderate 3y higher target (~19%/yr) escalates to bonds-mixed without 2-star bond laggards
        mixed_ev = evaluate_goal(
            GoalInput(goal_kind="save", amount=100000, target=170000, months=36, risk_tolerance="moderate", liquidity="locked", criterion="drawdown"),
            pub_funds,
        )
        self.assertEqual(mixed_ev.recommended_group, "bonds-mixed")
        self.assertTrue(all((f.stars or 0) >= 3 for f in mixed_ev.ranked_funds))
        self.assertEqual(len({f.manager for f in mixed_ev.ranked_funds}), 3)

        # 4) Default bonds drawdown excludes 2-star high-fee laggards and keeps INFL/SUGB quality
        bonds_dd = evaluate_goal(
            GoalInput(goal_kind="save", amount=100000, target=120000, months=36, risk_tolerance="moderate", liquidity="locked", criterion="drawdown"),
            pub_funds,
        )
        self.assertEqual(bonds_dd.recommended_group, "bonds")
        self.assertFalse(any(f.stars is not None and f.stars <= 2 for f in bonds_dd.ranked_funds))


if __name__ == "__main__":
    unittest.main()
