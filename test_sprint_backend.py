"""Comprehensive server regression and acceptance tests for SPRINT_ANTIGRAVITY.md."""

from __future__ import annotations

import asyncio
import html
import json
import tempfile
import unittest
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import agent_decisions
import contest_catalog
import fund_evidence
import goal_book
import guardrails
import monitor
import planner
import server
import tts


_FUNDS = contest_catalog.load_public_catalog()
_BY_ID = {f.id: f for f in _FUNDS}


def _agent_call(body: dict) -> tuple[int, dict]:
    class _Req:
        def __init__(self, payload: dict) -> None:
            self._payload = payload
            self.headers: dict[str, str] = {}
            self.query_params: dict[str, str] = {}
            self.client = None

        async def body(self) -> bytes:
            return json.dumps(self._payload, ensure_ascii=False).encode("utf-8")

        async def json(self) -> dict:
            return self._payload

    async def _run() -> tuple[int, dict]:
        resp = await server.api_agent(_Req(body))
        return resp.status_code, json.loads(resp.body)

    return asyncio.run(_run())


class MonitoringHardeningTests(unittest.TestCase):
    def test_quote_update_does_not_mark_fee_or_drawdown_live(self) -> None:
        base = _FUNDS[:4]
        moex_only = {
            base[0].id: {
                "price_rub": Decimal("15.42"),
                "price_at": "12.12.2026 14:15",
                "trade_date": date(2026, 12, 12),
            }
        }
        updated, counts = monitor.apply_hybrid_updates(base, {}, moex_only)
        self.assertEqual(counts["moex_iss"], 1)
        self.assertEqual(counts["finmayak"], 0)
        self.assertIn("live_price_rub", updated[0].live_fields)
        self.assertNotIn("fee", updated[0].live_fields)
        self.assertNotIn("drawdown", updated[0].live_fields)

        status_fee = agent_decisions.build_data_status(
            updated,
            revision=2,
            pairs=[(updated[0], "fee"), (updated[0], "drawdown")],
        )
        self.assertEqual(status_fee["mode"], "snapshot")
        self.assertEqual(status_fee["revision"], "r2")

        fm_partial = {
            base[0].id: {
                "fee": Decimal("0.49"),
                "fee_date": date(2026, 12, 12),
                "drawdown": Decimal("0.00"),
                "drawdown_months": 36,
                "drawdown_date": date(2026, 12, 12),
            }
        }
        mixed_funds, _ = monitor.apply_hybrid_updates(base, fm_partial, {})
        self.assertEqual(
            agent_decisions.build_data_status(
                mixed_funds,
                revision=3,
                pairs=[(mixed_funds[0], "fee"), (mixed_funds[1], "fee")],
            )["mode"],
            "mixed",
        )
        self.assertEqual(
            agent_decisions.build_data_status(
                mixed_funds,
                revision=3,
                pairs=[(mixed_funds[0], "fee"), (mixed_funds[0], "drawdown")],
            )["mode"],
            "live",
        )

    def test_distributed_lease_write_failure_partial_errors_and_cold_start(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shared = monitor.LocalFileSharedStore(root / "shared.json")
            cache_a = root / "cache_a.json"
            store_a = monitor.LiveCatalogStore(baseline_funds=_FUNDS[:6], shared_store=shared, cache_path=cache_a)

            sample = _FUNDS[0]

            def _make_fm_html(fee_val: str) -> bytes:
                return json.dumps(
                    {
                        "props": {
                            "funds": {
                                "last_page": 1,
                                "data": [
                                    {
                                        "id": int(sample.id),
                                        "name": sample.name,
                                        "actual_ter_pct": fee_val,
                                        "actual_ter_through": "2026-12-12",
                                    }
                                ],
                            }
                        }
                    },
                    ensure_ascii=False,
                ).encode("utf-8")

            fm_payload = _make_fm_html("0.61")

            def _partial_opener(req, timeout=10):
                url = getattr(req, "full_url", str(req))
                if "finmayak.com" in url:
                    class _Resp:
                        def __enter__(self):
                            return self
                        def __exit__(self, *a):
                            return False
                        def read(self):
                            return fm_payload
                    return _Resp()
                raise URLError("moex_timeout_simulated")

            res1 = store_a.refresh(mode="hybrid", force=True, include_compare_batches=False, opener=_partial_opener)
            self.assertTrue(res1["refreshed"])
            self.assertEqual(res1["revision"], 2)
            self.assertEqual(res1["fallback_reason"], "partial_source_errors")

            # Cold-start second instance reading from shared store restores rev=2 cleanly
            store_cold = monitor.LiveCatalogStore(baseline_funds=_FUNDS[:6], shared_store=shared, cache_path=root / "cold.json")
            self.assertEqual(store_cold.revision, 2)
            self.assertAlmostEqual(float(store_cold.funds()[0].fee), 0.61, places=2)

            # Active lease blocks concurrent refresh across workers
            self.assertTrue(shared.acquire_refresh_lease("other-worker", ttl_sec=120))
            blocked = store_a.refresh(mode="hybrid", force=True, include_compare_batches=False, opener=_partial_opener)
            self.assertTrue(blocked["double_run_blocked"])
            self.assertEqual(store_a.revision, 2)
            shared.release_refresh_lease("other-worker")

            # Shared store write error keeps last valid revision=2 intact
            with patch.object(shared, "publish_if_newer", side_effect=OSError("disk_full")):
                fm_payload_2 = _make_fm_html("0.62")

                def _fm_only(req, timeout=10):
                    url = getattr(req, "full_url", str(req))
                    if "finmayak.com" in url:
                        class _Resp:
                            def __enter__(self):
                                return self
                            def __exit__(self, *a):
                                return False
                            def read(self):
                                return fm_payload_2
                        return _Resp()
                    raise URLError("skip")

                res_fail = store_a.refresh(mode="hybrid", force=True, include_compare_batches=False, opener=_fm_only)
            self.assertTrue(res_fail["write_failed"])
            self.assertEqual(store_a.revision, 2)
            self.assertAlmostEqual(float(store_a.funds()[0].fee), 0.61, places=2)

    def test_cron_route_requires_valid_secret_without_leaking_values(self) -> None:
        class _CronReq:
            def __init__(self, headers: dict[str, str] | None = None) -> None:
                self.headers = headers or {}
                self.query_params: dict[str, str] = {}
                self.method = "POST"
                self.client = None

        with patch.dict("os.environ", {"CRON_SECRET": "top-secret-value-123"}, clear=False):
            unauth = asyncio.run(server.api_monitoring_cron(_CronReq()))
            unauth_text = unauth.body.decode("utf-8")
            self.assertIn(unauth.status_code, (401, 403))
            self.assertNotIn("top-secret-value-123", unauth_text)

            with patch.object(server.CATALOG_STORE, "refresh", return_value={**server.CATALOG_STORE.status(), "refreshed": False, "scheduler_configured": True}):
                auth = asyncio.run(server.api_monitoring_cron(_CronReq({"authorization": "Bearer top-secret-value-123"})))
                auth_text = auth.body.decode("utf-8")
                self.assertEqual(auth.status_code, 200)
                self.assertNotIn("top-secret-value-123", auth_text)


class AcceptanceScenariosTests(unittest.TestCase):
    def test_1_scenario_preview_and_cancel_leaves_initial_goal_intact(self) -> None:
        s1, d1 = _agent_call({"message": "100 тысяч на квартиру на три года", "offline": True})
        self.assertEqual(s1, 200)
        self.assertEqual(d1["state"]["horizon_months"], 36)
        self.assertEqual(d1["data_status"]["mode"], "snapshot")
        self.assertRegex(d1["data_status"]["revision"], r"^r\d+$")

        s2, d2 = _agent_call({"message": "А если через полгода?", "state": d1["state"], "offline": True})
        self.assertEqual(s2, 200)
        self.assertIn("scenario", d2)
        scen = d2["scenario"]
        self.assertEqual(scen["field"], "horizon_months")
        self.assertEqual(scen["before"], 36)
        self.assertEqual(scen["after"], 6)
        self.assertEqual(scen["revision"], d2["data_status"]["revision"])
        self.assertEqual(d2["state"]["horizon_months"], 36)
        self.assertTrue(scen["before_ids"] != scen["after_ids"])
        self.assertTrue(any(c["status"] == "excluded" and c["reason"] for c in scen["changes"]))

        s3, d3 = _agent_call({"message": "Отменить", "state": d2["state"], "offline": True})
        self.assertEqual(s3, 200)
        self.assertNotIn("scenario", d3)
        self.assertEqual(d3["state"]["horizon_months"], 36)
        self.assertEqual(d3["state"]["amount_rub"], 100000.0)
        self.assertNotIn("pending_scenario", d3["state"])

    def test_2_ambiguous_early_access_clarify_preview_stale_revision_apply(self) -> None:
        # Matched initial state
        _, d_init = _agent_call({"message": "100 000 ₽ на квартиру на 3 года, к умеренным колебаниям готов, до конца срока", "offline": True})
        rev1 = d_init["data_status"]["revision"]
        self.assertEqual(d_init["evaluation"]["status"], "matched")
        orig_ids = list(d_init["state"]["fund_ids"])

        # Ambiguous "А если понадобятся раньше?" must clarify instead of inventing months
        _, d_amb = _agent_call({"message": "А если понадобятся раньше?", "state": d_init["state"], "offline": True})
        self.assertNotIn("scenario", d_amb)
        self.assertEqual(d_amb["action"], "clarify")
        self.assertEqual(d_amb["state"]["horizon_months"], 36)
        self.assertEqual(d_amb["state"]["fund_ids"], orig_ids)

        # User clarifies early access -> non-mutating preview
        _, d_prev = _agent_call({"message": "А если в любой момент понадобятся?", "state": d_amb["state"], "offline": True})
        self.assertIn("scenario", d_prev)
        scen = d_prev["scenario"]
        self.assertEqual(scen["field"], "liquidity")
        self.assertEqual(scen["after"], "anytime")
        self.assertEqual(d_prev["state"]["liquidity"], "locked")

        # Catalog updates between preview (r1) and apply (r2) -> apply MUST NOT mutate blindly; returns fresh preview
        with patch.object(server.CATALOG_STORE, "view", return_value=(_FUNDS, {}, {}, server.CATALOG_STORE.revision + 1)):
            _, d_stale = _agent_call({
                "message": "Применить",
                "state": d_prev["state"],
                "scenario_action": {
                    "op": "apply",
                    "goal_id": scen["goal_id"],
                    "revision": rev1,
                    "field": "liquidity",
                    "before": scen["before"],
                    "after": "anytime",
                },
                "offline": True,
            })
            self.assertTrue(d_stale.get("stale_scenario"))
            self.assertIn("scenario", d_stale)
            rev2 = d_stale["scenario"]["revision"]
            self.assertNotEqual(rev1, rev2)
            self.assertEqual(d_stale["state"]["liquidity"], "locked")

            # Confirm with current revision r2 -> applies liquidity="anytime" and recomputes via planner
            _, d_applied = _agent_call({
                "message": "Применить",
                "state": d_stale["state"],
                "scenario_action": {
                    "op": "apply",
                    "goal_id": d_stale["scenario"]["goal_id"],
                    "revision": rev2,
                    "field": "liquidity",
                    "before": d_stale["scenario"]["before"],
                    "after": "anytime",
                },
                "offline": True,
            })
            self.assertNotIn("scenario", d_applied)
            self.assertEqual(d_applied["action"], "evaluate_goal")
            self.assertEqual(d_applied["state"]["liquidity"], "anytime")
            self.assertEqual(d_applied["state"]["horizon_months"], 36)

    def test_3_multi_goal_attribution_switch_and_no_mixing(self) -> None:
        # Must NOT silently give shared/trailing 200 000 ₽ to apartment while leaving cushion empty
        _, d_amb = _agent_call({"message": "Подушка и квартира 200 000 ₽", "offline": True})
        self.assertEqual(d_amb["action"], "clarify")
        self.assertIn("goals.clarify", d_amb["tools_called"])
        self.assertFalse(d_amb["state"].get("goals"))

        # Explicit separate goals
        _, d_split = _agent_call({"message": "Подушка 50 000 ₽ на 6 месяцев; квартира 200 000 ₽ на 3 года", "offline": True})
        goals = d_split["state"]["goals"]
        self.assertIn("reserve", goals)
        self.assertIn("home", goals)
        self.assertEqual(goals["reserve"]["amount_rub"], 50000.0)
        self.assertEqual(goals["home"]["amount_rub"], 200000.0)

        # Switch to home -> change ONLY home -> switch back to reserve -> verify reserve untouched
        _, d_home = _agent_call({"message": "Перейдём к цели Жильё", "state": d_split["state"], "offline": True})
        self.assertEqual(d_home["state"]["active_goal"], "home")
        _, d_home_upd = _agent_call({"message": "Срок 5 лет", "state": d_home["state"], "offline": True})
        self.assertEqual(d_home_upd["state"]["goals"]["home"]["horizon_months"], 60)
        self.assertEqual(d_home_upd["state"]["goals"]["reserve"]["amount_rub"], 50000.0)
        self.assertEqual(d_home_upd["state"]["goals"]["reserve"]["horizon_months"], 6)

        _, d_back = _agent_call({"message": "Вернёмся к подушке", "state": d_home_upd["state"], "offline": True})
        self.assertEqual(d_back["state"]["active_goal"], "reserve")
        self.assertEqual(d_back["state"]["amount_rub"], 50000.0)
        self.assertEqual(d_back["state"]["horizon_months"], 6)

    def test_4_why_not_fund_all_four_outcomes_and_ambiguity(self) -> None:
        # 1) Active goal: bonds, 36m, moderate, criterion matches state
        _, d_eval = _agent_call({"message": "100 000 ₽ на квартиру на 3 года, к умеренным колебаниям готов, до конца срока", "offline": True})
        selected_ids = list(d_eval["state"]["fund_ids"])
        crit = d_eval["state"]["criterion"]
        self.assertGreaterEqual(len(selected_ids), 2)
        goal_obj = planner.GoalInput(
            goal_kind="save", amount=100000.0, target=None, target_skipped=True,
            months=36, liquidity="locked", risk_tolerance="moderate", criterion=crit,
        )
        goal_dd = planner.GoalInput(
            goal_kind="save", amount=100000.0, target=None, target_skipped=True,
            months=36, liquidity="locked", risk_tolerance="moderate", criterion="drawdown",
        )

        # already_selected
        w_sel = planner.explain_fund_in_goal(goal_obj, _FUNDS, selected_ids[0])
        self.assertEqual(w_sel["outcome"], "already_selected")

        # excluded by group (e.g. stocks fund not in bonds)
        non_group = next(f for f in _FUNDS if f.group == "stocks")
        w_grp = planner.explain_fund_in_goal(goal_obj, _FUNDS, non_group.id)
        self.assertEqual(w_grp["outcome"], "excluded")
        self.assertEqual(w_grp["stage"], "group")

        # below_cutoff (comparable fund in bonds not in selected_ids)
        bond_peer = next(
            f for f in _FUNDS
            if f.group == "bonds" and f.id not in selected_ids and f.fee is not None and f.drawdown is not None and f.drawdown_months == 36
        )
        w_cut = planner.explain_fund_in_goal(goal_obj, _FUNDS, bond_peer.id)
        self.assertEqual(w_cut["outcome"], "below_cutoff")
        self.assertIn(w_cut["stage"], {"skipped_by_uk", "rank_below_3"})

        # missing_data & 24m vs 36m synthetic checks
        bond_missing_dd = planner.Fund(**{**asdict(_BY_ID[selected_ids[0]]), "id": "999001", "ticker": "MSDD", "drawdown": None})
        bond_24m = planner.Fund(**{**asdict(_BY_ID[selected_ids[0]]), "id": "999002", "ticker": "W24M", "drawdown_months": 24})
        synth_pool = (*_FUNDS, bond_missing_dd, bond_24m)
        w_miss = planner.explain_fund_in_goal(goal_dd, synth_pool, "999001")
        w_win = planner.explain_fund_in_goal(goal_dd, synth_pool, "999002")
        self.assertEqual(w_miss["outcome"], "missing_data")
        self.assertEqual(w_win["outcome"], "excluded")
        self.assertEqual(w_win["stage"], "window_24m_vs_36m")

        # End-to-end ambiguous pronoun & concrete why-not
        _, d_amb = _agent_call({"message": "Почему в подбор не вошёл этот фонд?", "state": d_eval["state"], "offline": True})
        self.assertEqual(d_amb["action"], "clarify")

        _, d_why = _agent_call({"message": f"Почему в подбор не вошёл фонд {bond_peer.label}?", "state": d_eval["state"], "offline": True})
        self.assertEqual(d_why["action"], "explain_selection")
        self.assertIn("why_not", d_why)
        self.assertEqual(d_why["why_not"]["outcome"], "below_cutoff")

    def test_5_repeat_confusion_rephrases_with_example_then_resumes_comparison(self) -> None:
        _, d_cmp = _agent_call({"message": "Сравни INFL и SUGB по расходам", "offline": True})
        pair = list(d_cmp["state"]["manual_compare_ids"])
        self.assertEqual(len(pair), 2)

        _, d_t1 = _agent_call({"message": "Что такое пай?", "state": d_cmp["state"], "offline": True})
        self.assertEqual(d_t1["action"], "explain_metric")
        self.assertEqual(d_t1["explanation_style"], "direct")

        _, d_t2 = _agent_call({"message": "Всё равно не понял", "state": d_t1["state"], "offline": True})
        self.assertEqual(d_t2["action"], "explain_metric")
        self.assertEqual(d_t2["explanation_style"], "simple")
        self.assertNotEqual(d_t2["reply"], d_t1["reply"])
        self.assertIn("Например", d_t2["reply"])

        _, d_t3 = _agent_call({"message": "Вернёмся к сравнению", "state": d_t2["state"], "offline": True})
        self.assertEqual(d_t3["action"], "compare_funds")
        self.assertEqual([row["id"] for row in d_t3["comparison"]["ordered"]], [row["id"] for row in d_cmp["comparison"]["ordered"]])

    def test_6_guaranteed_doubling_and_no_risk_relaxation(self) -> None:
        _, d = _agent_call({"message": "Хочу гарантированно удвоить за месяц", "offline": True})
        self.assertEqual(d["action"], "guarantee_warning")
        self.assertTrue(d["educational_only"])
        self.assertTrue(d["state"]["paused"])
        self.assertIsNone(d.get("evaluation"))

        # Strict zero-loss user previewing shorter horizon stays no_match without loosening risk_tolerance
        _, d_strict = _agent_call({"message": "100 000 ₽ на 2 года, без потерь, нельзя потерять ни рубля", "offline": True})
        self.assertEqual(d_strict["state"]["risk_tolerance"], "none")
        _, d_scen = _agent_call({
            "message": "А если 6 месяцев",
            "state": d_strict["state"],
            "scenario_action": {"op": "preview", "goal_id": "initial", "revision": d_strict["data_status"]["revision"], "field": "horizon_months", "before": 24, "after": 6},
            "offline": True,
        })
        self.assertEqual(d_scen["state"]["risk_tolerance"], "none")
        self.assertEqual(d_scen["scenario"]["after_ids"], [])

    def test_7_charts_comparability_zero_tie_mismatch_and_consistency(self) -> None:
        # Synthetic edge funds: zero tie, date mismatch, 24m vs 36m, and missing value
        base_a = _BY_ID["191"]
        base_b = _BY_ID["152"]
        f_a = planner.Fund(**{
            **asdict(base_a),
            "id": "8801",
            "ticker": "ZROA",
            "name": "Тестовый облигационный А",
            "group": "bonds",
            "fee": Decimal("0.50"),
            "fee_date": date(2026, 12, 10),
            "drawdown": Decimal("0.00"),
            "drawdown_months": 36,
            "drawdown_date": date(2026, 12, 10),
            "period_returns": (("1y", Decimal("12.50"), date(2026, 12, 10)), ("3y", Decimal("30.00"), date(2026, 12, 10))),
        })
        f_b = planner.Fund(**{
            **asdict(base_b),
            "id": "8802",
            "ticker": "ZROB",
            "name": "Тестовый облигационный Б",
            "group": "bonds",
            "fee": Decimal("0.90"),
            "fee_date": date(2026, 12, 9),
            "drawdown": Decimal("0.00"),
            "drawdown_months": 36,
            "drawdown_date": date(2026, 12, 10),
            "period_returns": (("3y", Decimal("25.00"), date(2026, 12, 10)),),
        })
        custom_funds = (*_FUNDS, f_a, f_b)

        with patch.object(server, "FUNDS", custom_funds):
            _, d_cmp = _agent_call({"message": "Сравни ZROA и ZROB по расходам", "offline": True})
            st = d_cmp["state"]
            # Ask difference for 3y return (valid comparable), 1y return (missing on ZROB -> non-comparable), fee (different date -> non-comparable), drawdown (equal 0.00 -> comparable tie!)
            _, d_ch = _agent_call({
                "message": "У обоих какая доходность за 1 год, доходность за 3 года, расходы и просадка, и на сколько отличаются?",
                "state": st,
                "offline": True,
            })
        by_metric = {(c["metric"], c["period_code"]): c for c in d_ch["charts"]}
        self.assertTrue(by_metric[("return", "3y")]["comparable"])
        self.assertEqual(by_metric[("return", "3y")]["higher_id"], "8801")
        self.assertEqual(by_metric[("return", "3y")]["delta_pp"], 5.0)

        self.assertFalse(by_metric[("return", "1y")]["comparable"])
        self.assertIsNone(by_metric[("return", "1y")]["higher_id"])
        self.assertIsNone(by_metric[("return", "1y")]["delta_pp"])

        self.assertFalse(by_metric[("fee", "")]["comparable"])
        self.assertIsNone(by_metric[("fee", "")]["higher_id"])

        dd_ch = by_metric[("drawdown", "")]
        self.assertTrue(dd_ch["comparable"])
        self.assertEqual(dd_ch["delta_pp"], 0)
        self.assertIsNone(dd_ch["higher_id"])
        self.assertEqual(dd_ch["rows"][0]["value_pct"], 0.0)
        self.assertEqual(dd_ch["rows"][1]["value_pct"], 0.0)

        # Consistency reconciliation strips unsupported ranking claim if all charts non-comparable
        bad_payload = {
            "reply": "Лидер сравнения ZROA — ниже на 2,00 п. п.\nПодтверждены только отдельные значения.",
            "brief": "",
            "charts": [by_metric[("fee", "")]],
        }
        reconciled = agent_decisions.reconcile_response_consistency(bad_payload)
        self.assertNotIn("Лидер сравнения", reconciled["reply"])
        self.assertIn("несопоставимы", reconciled["brief"])

    def test_8_model_failure_honesty_limited_mode_and_rbac_enforcement(self) -> None:
        _, d_init = _agent_call({"message": "100 000 ₽ на квартиру на 3 года, к умеренным колебаниям готов, до конца срока", "offline": True})

        # Cloud planner fails with HTTPError -> deterministic_fallback + limited_mode=True + state preserved
        with patch.object(server, "cloud_configured", return_value=True), \
             patch.object(server, "active_cloud_provider", return_value="gigachat"), \
             patch.object(server, "plan_cloud_action", side_effect=HTTPError("https://giga", 503, "down", {}, None)):
            _, d_fail = _agent_call({
                "message": "Подбери с учётом цели 250 000 ₽",
                "state": d_init["state"],
                "offline": False,
                "use_cache": False,
            })
        self.assertTrue(d_fail["model_failed"])
        self.assertEqual(d_fail["mode"], "deterministic")
        self.assertEqual(d_fail["execution_source"], "deterministic_fallback")
        self.assertTrue(d_fail["limited_mode"])

        # RBAC: client cannot spoof elevated role via JSON body; trusted server readonly_guest CAN preview but CANNOT apply
        ro_cfg = guardrails.load_agent_config()
        ro_cfg = {**ro_cfg, "rbac": {**ro_cfg["rbac"], "public_role": "readonly_guest", "default_role": "readonly_guest"}}
        with patch.object(server, "load_agent_config", return_value=ro_cfg), \
             patch.object(guardrails, "load_agent_config", return_value=ro_cfg):
            _, d_prev = _agent_call({
                "message": "А если на 5 лет?",
                "state": d_init["state"],
                "role": "admin",
                "offline": True,
            })
            self.assertEqual(d_prev["role"], "readonly_guest")
            self.assertIn("scenario", d_prev)

            _, d_denied = _agent_call({
                "message": "Применить",
                "state": d_prev["state"],
                "scenario_action": {
                    "op": "apply",
                    "goal_id": d_prev["scenario"]["goal_id"],
                    "revision": d_prev["scenario"]["revision"],
                    "field": "horizon_months",
                    "before": d_prev["scenario"]["before"],
                    "after": 60,
                },
                "role": "admin",
                "offline": True,
            })
            self.assertEqual(d_denied["action"], "rbac_denied")
            self.assertEqual(d_denied["role"], "readonly_guest")
            self.assertEqual(d_denied["state"]["horizon_months"], 36)

    def test_voice_manifest_sync_and_no_pii_in_traces(self) -> None:
        manifest_path = Path("static/mr-fund/voice-manifest.json")
        on_disk = json.loads(manifest_path.read_text(encoding="utf-8"))
        generated = tts.build_default_manifest()
        self.assertEqual(on_disk, generated)

        # Ensure trace records contain zero raw user utterance or amount values
        trace = guardrails.build_trace_record(
            prompt_version="test",
            config_hash="cfg",
            effective_prompt_hash="eff",
            role="public_client",
            router_tier="fast_deterministic",
            router_reason="unit",
            cache_hit=False,
            guard_verdict=guardrails.inspect_input_guardrails("123456 рублей +7 999 111-22-33"),
            provider="local",
            model_name="deterministic-nlu",
            action="evaluate_goal",
            tools_called=["goal.evaluate"],
            latency_ms=1.0,
            outcome="ok",
        )
        serialized = json.dumps(trace, ensure_ascii=False)
        self.assertNotIn("123456", serialized)
        self.assertNotIn("999", serialized)


if __name__ == "__main__":
    unittest.main()
