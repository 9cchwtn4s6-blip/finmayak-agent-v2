import asyncio
import io
import json
import os
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from agent import AgentState, run_agent_turn
from contest_catalog import load_public_catalog
import finmayak_snapshot
from planner import GoalInput, evaluate_goal
import server
from test_planner_and_web import call_asgi
from tts import (
    _wrap_pcm_as_wav,
    build_default_manifest,
    chunk_tts_text,
    generate_pending_entries,
    load_voice_manifest,
    merge_manifest_preserving_origin,
    prepare_tts_text,
)


class AgentAndTtsTests(unittest.TestCase):
    def setUp(self):
        self.funds = load_public_catalog()

    def test_mf01_decimal_compound_horizon_and_missing_fields_deferral(self):
        s1, res1 = run_agent_turn("Положу 100 тыс. руб. на 1,5 года", AgentState(), self.funds)
        self.assertEqual(s1.amount_rub, 100000.0)
        self.assertEqual(s1.horizon_months, 18)
        self.assertEqual(s1.awaiting_slot, "risk_tolerance")
        self.assertEqual(res1["evaluation"]["ranked_funds"], [])

        s_comp, _ = run_agent_turn("Положу 100 тысяч на год и шесть месяцев", AgentState(), self.funds)
        self.assertEqual(s_comp.horizon_months, 18)
        self.assertEqual(s_comp.amount_rub, 100000.0)

        s_amt, res_amt = run_agent_turn("У меня 100 000 ₽", AgentState(), self.funds)
        self.assertEqual(s_amt.amount_rub, 100000.0)
        self.assertIsNone(s_amt.horizon_months)
        self.assertEqual(s_amt.awaiting_slot, "horizon")
        self.assertEqual(res_amt["evaluation"]["ranked_funds"], [])

        s_rel, res_rel = run_agent_turn("А если на год дольше?", AgentState(), self.funds)
        self.assertIsNone(s_rel.horizon_months)
        self.assertEqual(res_rel["action"], "clarify")
        self.assertEqual(s_rel.awaiting_slot, "horizon")

        _, res_neg = run_agent_turn("Вложу -5000 ₽ на 0 месяцев", AgentState(), self.funds)
        self.assertEqual(res_neg["action"], "validation_error")

        s_amb, res_amb = run_agent_turn("100 на 2", AgentState(), self.funds)
        self.assertEqual(res_amb["action"], "confirm_parse")
        self.assertEqual(s_amb.awaiting_slot, "confirmation")

        # Natural empty start "Подбери фонд" starts onboarding with concrete question
        s_start, res_start = run_agent_turn("Подбери фонд", AgentState(), self.funds)
        self.assertEqual(res_start["action"], "start_goal")
        self.assertEqual(s_start.awaiting_slot, "horizon")
        self.assertTrue(len(res_start["quick_replies"]) >= 2)

    def test_multi_turn_goal_rate_and_multi_field_diff(self):
        s0 = AgentState(criterion="fee")
        s1, res1 = run_agent_turn("У меня 100 000, хочу 120 000 через три года", s0, self.funds)
        self.assertEqual(s1.amount_rub, 100000.0)
        self.assertEqual(s1.target_rub, 120000.0)
        self.assertEqual(s1.horizon_months, 36)
        self.assertIn("6,3%", res1["reply"])

        s2, res2 = run_agent_turn("А если на год дольше?", s1, self.funds)
        self.assertEqual(s2.horizon_months, 48)
        self.assertIn("4,7%", res2["reply"])
        self.assertIn("36 → 48", res2["reply"])

        # Complete profile then edit BOTH amount and horizon in one sentence
        s3, _ = run_agent_turn("Умеренные колебания", s1, self.funds)
        s4, _ = run_agent_turn("Нет, готов ждать", s3, self.funds)
        s5, res5 = run_agent_turn("У меня 50 000 и я хочу на два года", s4, self.funds)
        self.assertEqual(s5.amount_rub, 50000.0)
        self.assertEqual(s5.target_rub, 120000.0)
        self.assertEqual(s5.horizon_months, 24)
        self.assertIn("54,9%", res5["reply"])
        self.assertIn("100 000 ₽ → 50 000 ₽", res5["reply"])
        self.assertIn("36 → 24", res5["reply"])
        self.assertNotIn("взнос и цель сохранены", res5["reply"])

    def test_small_budget_availability_exact_adjustments_and_stale_no_match(self):
        # 100 ₽ -> 1B за 12 мес -> Умеренные колебания -> Снизить цель до 115 ₽ -> Нет, готов ждать
        a1, r1 = run_agent_turn("У меня 100 ₽, хочу 1 миллиард за 12 месяцев", AgentState(), self.funds)
        self.assertEqual(r1["evaluation"]["status"], "no_match")
        # Check months adjustment flags that 36m is still unrealistic
        m_adj = next(a for a in r1["evaluation"]["adjustments"] if a["field"] == "months")
        self.assertTrue(m_adj["still_unrealistic"])
        self.assertIn("35%", m_adj["reason"])

        a2, _ = run_agent_turn("Умеренные колебания", a1, self.funds)
        t_adj = next(a for a in r1["evaluation"]["adjustments"] if a["field"] == "target")
        a3, r3 = run_agent_turn(t_adj["label"], a2, self.funds, adjustment={"field": "target", "new_value": t_adj["new_value"]})
        self.assertEqual(a3.target_rub, t_adj["new_value"])
        a4, r4 = run_agent_turn("Нет, готов ждать", a3, self.funds)
        ev4 = r4["evaluation"]
        self.assertEqual(ev4["status"], "unconfirmed_budget")
        self.assertEqual(ev4["ranked_funds"], [])
        self.assertEqual(ev4["budget_rub"], 100.0)
        self.assertTrue(any("INFL" in x for x in ev4["above_budget_indicative"]))
        self.assertTrue(any("SUGB" in x for x in ev4["above_budget_indicative"]))

        # Stale fund_ids from previous match MUST be cleared on subsequent no_match (while manual_compare_ids stays separate)
        m1, _ = run_agent_turn("Сравни INFL и SUGB", AgentState(), self.funds)
        m2, _ = run_agent_turn("У меня 100 000, хочу 120 000 через три года", m1, self.funds)
        m3, _ = run_agent_turn("Умеренные колебания", m2, self.funds)
        m4, _ = run_agent_turn("Нет, готов ждать", m3, self.funds)
        self.assertTrue(len(m4.last_ordered_ids) >= 2)
        m5, r5 = run_agent_turn("У меня 100 ₽, хочу 1 миллиард за 12 месяцев", m4, self.funds)
        self.assertEqual(m5.last_ordered_ids, ())
        self.assertEqual(m5.fund_ids, ())
        self.assertEqual(m5.manual_compare_ids, ("191", "152"))
        self.assertEqual(len(r5["evaluation"]["saved_manual_compare"]), 2)

    def test_mf02_slot_context_why_variants_remove_and_unknown_ticker(self):
        s1, _ = run_agent_turn("У меня 100 000, хочу 120 000 через три года", AgentState(criterion="fee"), self.funds)
        s2, res2 = run_agent_turn("Умеренные колебания", s1, self.funds)
        self.assertEqual(s2.risk_tolerance, "moderate")
        self.assertTrue(s2.preliminary)
        self.assertEqual(s2.awaiting_slot, "liquidity")

        s3, res3 = run_agent_turn("Да, хочу иметь возможность забрать раньше срока", s2, self.funds)
        self.assertEqual(s3.liquidity, "anytime")
        self.assertFalse(s3.preliminary)
        self.assertEqual(res3["evaluation"]["recommended_group"], "money")

        _, res_why = run_agent_turn("Почему эти варианты?", s3, self.funds)
        self.assertEqual(res_why["action"], "explain_selection")
        self.assertIn("Денежный рынок", res_why["reply"])
        self.assertIn("FINC", res_why["reply"])

        _, res_unk = run_agent_turn("Какая комиссия у QQQZZZ?", AgentState(), self.funds)
        self.assertEqual(res_unk["action"], "ticker_not_found")
        self.assertIn("QQQZZZ", res_unk["reply"])

        # Compare set removal: "Сравни INFL и SUGB" -> "Мне подходят оба. Убери INFL"
        c1, _ = run_agent_turn("Сравни INFL и SUGB", AgentState(), self.funds)
        c2, rc2 = run_agent_turn("Мне подходят оба. Убери INFL", c1, self.funds)
        self.assertEqual(rc2["action"], "compare_updated")
        self.assertIsNone(rc2["comparison"])
        self.assertEqual(c2.fund_ids, ("152",))
        self.assertEqual(c2.last_ordered_ids, ("152",))

    def test_mf03_negations_no_loss_and_educational_compare(self):
        s_high, _ = run_agent_turn("Не боюсь просадок", AgentState(risk_tolerance="moderate", horizon_months=36, amount_rub=100000), self.funds)
        self.assertEqual(s_high.risk_tolerance, "high")

        s_noguar, res_noguar = run_agent_turn("Я не прошу гарантий", AgentState(risk_tolerance="moderate", amount_rub=100000, horizon_months=36), self.funds)
        self.assertFalse(s_noguar.paused)
        self.assertNotEqual(res_noguar["action"], "guarantee_warning")

        s_strict, res_strict = run_agent_turn("Мне точно нельзя потерять ни рубля", AgentState(risk_tolerance="moderate"), self.funds)
        self.assertEqual(s_strict.risk_tolerance, "none")
        self.assertTrue(s_strict.paused)
        self.assertEqual(res_strict["action"], "guarantee_warning")

        s_edu, res_edu = run_agent_turn("Сравни INFL и SUGB", s_strict, self.funds)
        self.assertTrue(res_edu["educational_only"])
        self.assertTrue(s_edu.paused)
        self.assertIn("Учебное сравнение", res_edu["reply"])

        s_relax, _ = run_agent_turn("Готов к небольшим колебаниям", s_edu, self.funds)
        self.assertFalse(s_relax.paused)
        self.assertEqual(s_relax.risk_tolerance, "low")

    def test_two_way_pair_comparison_and_pair_preservation(self):
        s1, _ = run_agent_turn("Сравни INFL и SUGB", AgentState(criterion="drawdown"), self.funds)
        self.assertEqual(s1.last_ordered_ids, ("152", "191"))
        s_pos_dd, res_pos_dd = run_agent_turn("А у второго какая просадка?", s1, self.funds)
        self.assertEqual(res_pos_dd["fund"]["id"], "191")
        self.assertIn("19,80%", res_pos_dd["reply"])

        s2, _ = run_agent_turn("Мне важнее расходы", s1, self.funds)
        self.assertEqual(s2.last_ordered_ids, ("191", "152"))
        _, res_pos_fee = run_agent_turn("А у второго какая просадка?", s2, self.funds)
        self.assertEqual(res_pos_fee["fund"]["id"], "152")
        self.assertIn("4,08%", res_pos_fee["reply"])

        s_single, res_single = run_agent_turn("Какая комиссия у INFL?", s2, self.funds)
        self.assertIn("0,33%", res_single["reply"])
        self.assertEqual(s_single.fund_ids, ("191", "152"))

        inc = evaluate_goal(GoalInput(amount_unknown=True, months_unknown=True, target_skipped=True), self.funds)
        self.assertEqual(inc.status, "incomplete")

    def test_mf05_cloud_mode_honesty_integration_and_fallback(self):
        clean_env = {
            "GEEKWO_API_KEY": "",
            "GEEKWO_BASE_URL": "",
            "GEEKWO_MODEL": "",
            "YANDEX_API_KEY": "",
            "YANDEX_FOLDER_ID": "",
            "GEMINI_API_KEY": "",
            "GOOGLE_API_KEY": "",
        }
        with patch.dict(os.environ, clean_env):
            st_simple, _, body_simple = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {"message": "Что такое пай?", "offline": False}))
            self.assertEqual(st_simple, 200)
            data_simple = json.loads(body_simple)
            self.assertEqual(data_simple["mode"], "deterministic")
            self.assertFalse(data_simple["model_called"])
            self.assertEqual(data_simple["fallback_reason"], "cloud_not_configured")
            self.assertEqual(data_simple["sources"][0]["id"], "unit")

            st, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                "message": "Помоги разобраться своими словами, какой подход лучше под мою задачу?",
                "offline": False,
            }))
            self.assertEqual(st, 200)
            data = json.loads(body)
            self.assertEqual(data["mode"], "deterministic")
            self.assertFalse(data["model_called"])
            self.assertEqual(data["fallback_reason"], "cloud_not_configured")

        plan_payload = {
            "action": "compare_funds",
            "goal": "",
            "amount_rub": None,
            "target_rub": None,
            "horizon_months": None,
            "liquidity": "",
            "risk_tolerance": "",
            "criterion": "fee",
            "fund_refs": ["INFL", "SUGB"],
            "topic": "",
            "query": "",
            "guarantee": False,
        }
        yandex_envelope = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan_payload)}}]}
        with patch.dict(os.environ, {**clean_env, "YANDEX_API_KEY": "k", "YANDEX_FOLDER_ID": "f"}):
            with patch("model.urlopen", return_value=io.BytesIO(json.dumps(yandex_envelope).encode())) as send:
                st, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {"message": "сопоставь два фонда по издержкам", "offline": False}))
                self.assertEqual(st, 200)
                data = json.loads(body)
                self.assertTrue(send.called)
                self.assertEqual(data["mode"], "cloud")
                self.assertTrue(data["model_called"])
                self.assertFalse(data["model_failed"])
                self.assertEqual(data["action"], "compare_funds")
                self.assertIn("0,33%", json.dumps(data["comparison"], ensure_ascii=False))

            with patch("model.urlopen", side_effect=TimeoutError):
                st, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {"message": "У меня 100 000, хочу 120 000 через три года", "offline": False}))
                self.assertEqual(st, 200)
                data = json.loads(body)
                self.assertEqual(data["mode"], "deterministic")
                self.assertTrue(data["model_called"])
                self.assertTrue(data["model_failed"])
                self.assertIn("TimeoutError", data["fallback_reason"])
                self.assertIn("6,3%", data["reply"])

    def test_p1_slow_provider_does_not_block_async_event_loop(self):
        def slow_cloud(_msg, _state):
            time.sleep(0.75)
            return {"action": "explain_metric", "goal": "", "amount_rub": None, "target_rub": None, "horizon_months": None, "liquidity": "", "risk_tolerance": "", "criterion": "", "fund_refs": [], "topic": "fund", "query": "", "guarantee": False}, {"provider": "yandex", "model": "test", "action": "explain_metric", "latency_ms": 750}

        async def run_concurrent():
            t0 = time.monotonic()
            with patch.dict(os.environ, {"YANDEX_API_KEY": "k", "YANDEX_FOLDER_ID": "f"}):
                with patch("server.plan_cloud_action", side_effect=slow_cloud):
                    slow_task = asyncio.create_task(call_asgi(server.app, "POST", "/api/agent", {
                        "message": "Объясни своими словами, как оценивать пай и риск фонда?",
                        "offline": False,
                    }))
                    await asyncio.sleep(0.05)
                    t_health0 = time.monotonic()
                    h_st, _, h_body = await call_asgi(server.app, "GET", "/api/health")
                    h_elapsed = time.monotonic() - t_health0
                    self.assertEqual(h_st, 200)
                    self.assertIn("build_fingerprint", json.loads(h_body))
                    # /api/health completed concurrently well before slow 0.75s cloud call!
                    self.assertLess(h_elapsed, 0.3)
                    s_st, _, _ = await slow_task
                    self.assertEqual(s_st, 200)

        asyncio.run(run_concurrent())

    def test_mf06_tts_csp_incremental_manifest_and_midrun_resume(self):
        self.assertIn("media-src 'self' blob:", finmayak_snapshot.CSP)

        manifest = load_voice_manifest()
        self.assertEqual(manifest["model"], "gemini-3.8-flash-tts")
        self.assertEqual(manifest["voice"], "Orus")
        local_entries = [e for e in manifest["entries"] if e["status"] == "ready_local"]
        self.assertEqual(len(local_entries), 13)
        self.assertIn("бэ пиф", prepare_tts_text("БПИФ 0,33% 100 000 ₽"))

        # Check exact alignment between agent replies and demo entries in manifest
        _, r36 = run_agent_turn("У меня 100 000, хочу 120 000 через три года", AgentState(), self.funds)
        _, r_dd = run_agent_turn("Сравни INFL и SUGB", AgentState(criterion="drawdown"), self.funds)
        manifest_hashes = {e["id"]: e["text_hash"] for e in manifest["entries"]}
        from tts import text_digest
        self.assertEqual(manifest_hashes["demo-rate-36"], text_digest(r36["reply"]))
        self.assertEqual(manifest_hashes["demo-infl-sugb-drawdown"], text_digest(r_dd["reply"]))

        # Incremental generation & mid-run resume & origin preservation
        benign_wav = _wrap_pcm_as_wav(b"\x00\x00" * 4000, sample_rate=16000)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m_path = root / "static" / "mr-fund" / "voice-manifest.json"
            cache = root / ".tts_cache"
            calls = {"n": 0}

            def flaky_synth(text, *, cache_dir=None):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("Simulated mid-run network outage")
                return benign_wav, "audio/wav", "gemini-3.8-flash-lite-tts", "Orus", cache / "f.wav"

            # First run fails on entry #2 -> entry #1 MUST stay saved with ready_gemini_tts and fallback model!
            with self.assertRaises(OSError):
                generate_pending_entries(manifest_path=m_path, root_dir=root, cache_dir=cache, synthesizer=flaky_synth)

            after_fail = json.loads(m_path.read_text(encoding="utf-8"))
            first_entry = next(e for e in after_fail["entries"] if e["id"] == "start")
            self.assertEqual(first_entry["status"], "ready_gemini_tts")
            self.assertEqual(first_entry["model"], "gemini-3.8-flash-lite-tts")
            first_entry["listened"] = True
            m_path.write_text(json.dumps(after_fail, ensure_ascii=False, indent=2), encoding="utf-8")

            # Re-run with working synth skips already-ready first entry and preserves listened=True & fallback model!
            def ok_synth(text, *, cache_dir=None):
                calls["n"] += 1
                return benign_wav, "audio/wav", "gemini-3.8-flash-tts", "Orus", cache / "f2.wav"

            prev_calls = calls["n"]
            final_m = generate_pending_entries(manifest_path=m_path, root_dir=root, cache_dir=cache, synthesizer=ok_synth)
            first_final = next(e for e in final_m["entries"] if e["id"] == "start")
            self.assertTrue(first_final["listened"])
            self.assertEqual(first_final["model"], "gemini-3.8-flash-lite-tts")
            self.assertEqual(calls["n"] - prev_calls, len(final_m["entries"]) - 1)

            # Deleting one generated file downgrades ONLY that entry back to pending_gemini_tts on reconcile!
            (root / first_final["file"].lstrip("/")).unlink()
            reconciled = merge_manifest_preserving_origin(final_m, root_dir=root)
            re_first = next(e for e in reconciled["entries"] if e["id"] == "start")
            self.assertEqual(re_first["status"], "pending_gemini_tts")
            self.assertFalse(re_first["listened"])

    def test_p0_guarantee_warning_invalidates_shortlist_and_blocks_until_explicit_change(self):
        s1, _ = run_agent_turn("У меня 100 000, хочу 120 000 через три года", AgentState(criterion="fee"), self.funds)
        s2, _ = run_agent_turn("Умеренные колебания", s1, self.funds)
        s3, r3 = run_agent_turn("Нет, готов ждать", s2, self.funds)
        self.assertEqual(len(r3["evaluation"]["ranked_funds"]), 3)
        old_result_id = r3["evaluation"]["result_id"]

        # Trigger guarantee_warning over HTTP API
        from dataclasses import asdict
        st, _, body = asyncio.run(call_asgi(
            server.app, "POST", "/api/agent",
            {"message": "Мне точно нельзя потерять ни рубля", "state": asdict(s3), "offline": True},
        ))
        self.assertEqual(st, 200)
        guard = json.loads(body)
        self.assertEqual(guard["action"], "guarantee_warning")
        self.assertIsNone(guard["evaluation"])
        self.assertEqual(guard["state"]["fund_ids"], [])
        self.assertEqual(guard["state"]["last_ordered_ids"], [])
        self.assertEqual(guard["state"]["risk_tolerance"], "none")
        self.assertTrue(guard["state"]["paused"])
        self.assertTrue(guard["state"]["result_id"].startswith("guard-"))
        self.assertNotEqual(guard["state"]["result_id"], old_result_id)
        self.assertEqual(guard["state"]["amount_rub"], 100000.0)
        self.assertEqual(guard["state"]["horizon_months"], 36)

        # General metric question must NOT lift restriction
        st2, _, body2 = asyncio.run(call_asgi(
            server.app, "POST", "/api/agent",
            {"message": "Что такое просадка?", "state": guard["state"], "offline": True},
        ))
        self.assertEqual(st2, 200)
        q_res = json.loads(body2)
        self.assertEqual(q_res["state"]["risk_tolerance"], "none")
        self.assertTrue(q_res["state"]["paused"])
        self.assertTrue(q_res["educational_only"])

        # Explicit "Пока не знаю" must NOT lift an active "none" restriction
        s_guard = AgentState.from_dict(q_res["state"])
        s_unk, _ = run_agent_turn("Пока не знаю", s_guard, self.funds)
        self.assertEqual(s_unk.risk_tolerance, "none")
        self.assertTrue(s_unk.paused)

        # Explicit educational compare works cleanly while restricted
        s_edu, r_edu = run_agent_turn("Покажи учебное сравнение", s_guard, self.funds)
        self.assertTrue(r_edu["educational_only"])
        self.assertIn("Учебное сравнение", r_edu["reply"])

        # Only explicit risk relaxation re-enables goal recommendations
        s_resumed, r_resumed = run_agent_turn("Готов к небольшим колебаниям", s_edu, self.funds)
        self.assertFalse(s_resumed.paused)
        self.assertFalse(s_resumed.educational_only)
        self.assertEqual(s_resumed.risk_tolerance, "low")
        self.assertEqual(r_resumed["evaluation"]["status"], "matched")

    def test_p1_goal_reset_clear_target_and_numeric_drawdown(self):
        from dataclasses import asdict
        s1, _ = run_agent_turn("У меня 100 000, хочу 120 000 через три года", AgentState(criterion="fee", manual_compare_ids=("191", "152")), self.funds)
        s2, _ = run_agent_turn("Умеренные колебания", s1, self.funds)
        s3, _ = run_agent_turn("Нет, готов ждать весь срок", s2, self.funds)

        # Case 1: Reset goal in active conversation
        st, _, body = asyncio.run(call_asgi(
            server.app, "POST", "/api/agent",
            {"message": "Я передумал, начнём заново", "state": asdict(s3), "offline": True},
        ))
        self.assertEqual(st, 200)
        reset_res = json.loads(body)
        self.assertEqual(reset_res["action"], "reset_goal")
        self.assertIsNone(reset_res["evaluation"])
        rst = reset_res["state"]
        self.assertIsNone(rst["amount_rub"])
        self.assertIsNone(rst["target_rub"])
        self.assertIsNone(rst["horizon_months"])
        self.assertEqual(rst["risk_tolerance"], "")
        self.assertEqual(rst["fund_ids"], [])
        self.assertEqual(rst["manual_compare_ids"], ["191", "152"])
        self.assertTrue(rst["result_id"].startswith("reset-"))

        # Case 2: Clear target only ("Цель больше не важна") preserving amount, horizon, risk
        st_ct, _, body_ct = asyncio.run(call_asgi(
            server.app, "POST", "/api/agent",
            {"message": "Цель больше не важна", "state": asdict(s3), "offline": True},
        ))
        self.assertEqual(st_ct, 200)
        ct_res = json.loads(body_ct)
        self.assertIsNone(ct_res["state"]["target_rub"])
        self.assertTrue(ct_res["state"]["target_skipped"])
        self.assertEqual(ct_res["state"]["amount_rub"], 100000.0)
        self.assertEqual(ct_res["state"]["horizon_months"], 36)
        self.assertEqual(ct_res["state"]["risk_tolerance"], "moderate")
        self.assertIsNone(ct_res["state"]["last_rate_pct"])
        self.assertEqual(ct_res["evaluation"]["rate_display"], "")
        self.assertIn("снята", ct_res["reply"])
        self.assertIn("Целевая сумма не указана", ct_res["reply"])

        # Case 3: Numeric drawdown ("Я готов к просадке 5%") explains limitation and NEVER overrides no_loss
        s_locked, _ = run_agent_turn("Мне точно нельзя потерять ни рубля", s3, self.funds)
        st_num, _, body_num = asyncio.run(call_asgi(
            server.app, "POST", "/api/agent",
            {"message": "Я готов к просадке 5%", "state": asdict(s_locked), "offline": True},
        ))
        self.assertEqual(st_num, 200)
        num_res = json.loads(body_num)
        self.assertEqual(num_res["action"], "clarify_risk_numeric")
        self.assertEqual(num_res["state"]["risk_tolerance"], "none")
        self.assertTrue(num_res["state"]["paused"])
        self.assertIn("5%", num_res["reply"])
        self.assertIn("без потерь", num_res["reply"])

    def test_p0_full_demo_md_voice_manifest_digest_and_offline_local_playback(self):
        from tts import text_digest
        manifest = load_voice_manifest()
        hashes = {e["id"]: e["text_hash"] for e in manifest["entries"]}

        s = AgentState()
        s, r36 = run_agent_turn("У меня 100 000, хочу 120 000 через три года", s, self.funds)
        s, r48 = run_agent_turn("А если на год дольше?", s, self.funds)
        s, rmod = run_agent_turn("Готов к умеренным колебаниям", s, self.funds)
        s, rliq = run_agent_turn("Нет, готов ждать весь срок", s, self.funds)
        _, rwhy = run_agent_turn("Почему эти варианты?", s, self.funds)

        sc = AgentState()
        sc, rcmp0 = run_agent_turn("Сравни INFL и SUGB", sc, self.funds)
        sc, rcmp_dd = run_agent_turn("Мне важнее просадка", sc, self.funds)
        sc, rsec_infl = run_agent_turn("А у второго какая просадка?", sc, self.funds)
        sc, rcmp_fee = run_agent_turn("Мне важнее расходы", sc, self.funds)
        sc, rsec_sugb = run_agent_turn("А у второго какая просадка?", sc, self.funds)
        sg, rnoloss = run_agent_turn("Мне точно нельзя потерять ни рубля", sc, self.funds)
        _, reduc = run_agent_turn("Покажи учебное сравнение", sg, self.funds)

        sb = AgentState(amount_rub=100, target_rub=1000000000, horizon_months=12, risk_tolerance="moderate")
        sb, r115a = run_agent_turn("Снизить цель до 115 ₽", sb, self.funds, adjustment={"field": "target", "new_value": 115})
        _, r115b = run_agent_turn("Нет, готов ждать весь срок", sb, self.funds)
        _, rqqq = run_agent_turn("Что такое QQQZZZ?", AgentState(), self.funds)
        _, rdd = run_agent_turn("Что такое просадка?", AgentState(), self.funds)

        expected_pairs = [
            ("demo-rate-36", r36["reply"]),
            ("demo-rate-48", r48["reply"]),
            ("demo-risk-moderate", rmod["reply"]),
            ("demo-liquidity-confirm", rliq["reply"]),
            ("demo-why-options", rwhy["reply"]),
            ("demo-compare-infl-sugb-default", rcmp0["reply"]),
            ("demo-infl-sugb-drawdown-switch", rcmp_dd["reply"]),
            ("demo-second-infl-dd", rsec_infl["reply"]),
            ("demo-infl-sugb-fee", rcmp_fee["reply"]),
            ("demo-second-sugb-dd", rsec_sugb["reply"]),
            ("guarantee_no_loss", rnoloss["reply"]),
            ("demo-edu-compare", reduc["reply"]),
            ("demo-budget-100-115", r115a["reply"]),
            ("demo-budget-100-115-final", r115b["reply"]),
            ("demo-qqqzzz", rqqq["reply"]),
            ("demo-drawdown", rdd["reply"]),
        ]
        for entry_id, reply in expected_pairs:
            self.assertIn(entry_id, hashes, f"Missing {entry_id} from voice-manifest.json")
            self.assertEqual(hashes[entry_id], text_digest(reply), f"Hash mismatch for {entry_id}")

        # Verify /api/tts resolves local ready manifest WAV cleanly without GEMINI_API_KEY
        fake_manifest = {
            "entries": [{
                "id": "demo-rate-36",
                "file": "/static/mr-fund/voice-rate-36.wav",
                "text": r36["reply"],
                "tts_text": prepare_tts_text(r36["reply"]),
                "text_hash": text_digest(r36["reply"]),
                "version": "1.2",
                "origin": "gemini_tts",
                "status": "ready_gemini_tts",
                "listened": True,
            }]
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            with patch("server.load_voice_manifest", return_value=fake_manifest), patch("server.manifest_file_exists", return_value=True):
                st, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/tts", {"text": r36["reply"]}))
                self.assertEqual(st, 200)
                tts_data = json.loads(body)
                self.assertTrue(tts_data["available"])
                self.assertEqual(tts_data["url"], "/static/mr-fund/voice-rate-36.wav")

    def test_p1_startup_fingerprint_and_stale_process_detection(self):
        st, _, body = asyncio.run(call_asgi(server.app, "GET", "/api/health"))
        self.assertEqual(st, 200)
        h = json.loads(body)
        self.assertEqual(h["build_fingerprint"], server.STARTUP_BUILD_FINGERPRINT)
        self.assertFalse(h["stale_process"])

        with patch("server.compute_build_fingerprint", return_value="deadbeef0000"):
            st2, _, body2 = asyncio.run(call_asgi(server.app, "GET", "/api/health"))
            self.assertEqual(st2, 200)
            h2 = json.loads(body2)
            self.assertEqual(h2["build_fingerprint"], server.STARTUP_BUILD_FINGERPRINT)
            self.assertEqual(h2["disk_fingerprint"], "deadbeef0000")
            self.assertTrue(h2["stale_process"])

    def test_geekwo_actions_normalization_minimal_payload_and_single_manual_preserve(self):
        from dataclasses import asdict
        from urllib.error import HTTPError
        import model

        clean_env = {
            "GEEKWO_API_KEY": "test-geekwo-key",
            "YANDEX_API_KEY": "",
            "YANDEX_FOLDER_ID": "",
            "GEMINI_API_KEY": "",
            "GOOGLE_API_KEY": "",
        }
        # 1. Payload minimization + float horizon normalization + empty query preservation
        raw_full = asdict(AgentState(
            goal="save",
            amount_rub=100000,
            horizon_months=36,
            criterion="drawdown",
            fund_ids=("152", "191"),
            manual_compare_ids=("152", "191"),
            last_turn_diff={"changed": {"horizon_months": [12, 36]}},
            pending_action={"raw": "secret"},
            result_id="cmp-9",
            profile_version=9,
            last_rate_pct=6.3,
        ))
        minimized = model.minimize_cloud_state(raw_full)
        self.assertNotIn("result_id", minimized)
        self.assertNotIn("last_turn_diff", minimized)
        self.assertNotIn("pending_action", minimized)
        self.assertNotIn("snapshot_date", minimized)
        self.assertNotIn("last_rate_pct", minimized)

        captured_bodies = []

        def fake_geekwo(plan_obj):
            def _open(req, timeout=15):
                captured_bodies.append(json.loads(req.data.decode("utf-8")))
                env = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan_obj, ensure_ascii=False)}}]}
                return io.BytesIO(json.dumps(env).encode("utf-8"))
            return _open

        with patch.dict(os.environ, clean_env):
            # Paraphrase compare_funds ("сколько из них съедают расходы") with minimized state
            plan_cmp = {"action": "compare_funds", "criterion": "fee", "horizon_months": 12.0, "query": ""}
            with patch("model.urlopen", side_effect=fake_geekwo(plan_cmp)):
                st, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                    "message": "Разложи эти варианты по тому, сколько из них съедают расходы",
                    "state": raw_full,
                    "offline": False,
                }))
            self.assertEqual(st, 200)
            res = json.loads(body)
            self.assertEqual(res["mode"], "cloud")
            self.assertEqual(res["action"], "compare_funds")
            self.assertEqual(res["state"]["criterion"], "fee")
            self.assertEqual(res["state"]["last_ordered_ids"][0], "191")
            sent_payload = json.loads(captured_bodies[-1]["messages"][1]["content"])
            self.assertNotIn("last_turn_diff", sent_payload["state"])
            self.assertNotIn("result_id", sent_payload["state"])

            # update_preferences cannot implicitly unpause a risk_tolerance="none" state
            locked_state = asdict(AgentState(risk_tolerance="none", paused=True, educational_only=True, manual_compare_ids=("152",)))
            plan_upd = {"action": "update_preferences", "risk_tolerance": "high", "liquidity": "locked", "horizon_months": 24.0}
            with patch("model.urlopen", side_effect=fake_geekwo(plan_upd)):
                st_u, _, body_u = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                    "message": "На всякий случай срок два года",
                    "state": locked_state,
                    "offline": False,
                }))
            self.assertEqual(st_u, 200)
            res_u = json.loads(body_u)
            self.assertEqual(res_u["state"]["risk_tolerance"], "none")
            self.assertTrue(res_u["state"]["paused"])
            self.assertEqual(res_u["state"]["horizon_months"], 24)

            # get_fund_details + search_funds explicit cloud actions
            plan_det = {"action": "get_fund_details", "query": "INFL"}
            with patch("model.urlopen", side_effect=fake_geekwo(plan_det)):
                st_d, _, body_d = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                    "message": "Расскажи про инфляционный фонд",
                    "state": raw_full,
                    "offline": False,
                }))
            self.assertEqual(st_d, 200)
            res_d = json.loads(body_d)
            self.assertEqual(res_d["action"], "get_fund_details")
            self.assertEqual(res_d["fund"]["ticker"], "INFL")

            plan_src = {"action": "search_funds", "query": "НЕСУЩЕСТВУЮЩИЙФОНД99"}
            with patch("model.urlopen", side_effect=fake_geekwo(plan_src)):
                st_s, _, body_s = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                    "message": "Найди этот странный вариант",
                    "offline": False,
                }))
            self.assertEqual(st_s, 200)
            res_s = json.loads(body_s)
            self.assertEqual(res_s["action"], "search_funds")
            self.assertIn("совпадений не найдено", res_s["reply"])

            # HTTP 500 fallback -> clean deterministic result
            http_err = HTTPError("https://api.geekwo.com/v1/chat/completions", 500, "Server Error", hdrs=None, fp=None)
            with patch("model.urlopen", side_effect=http_err):
                st_e, _, body_e = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
                    "message": "Расскажи простыми словами, что на практике означает просадка пая?",
                    "offline": False,
                }))
            self.assertEqual(st_e, 200)
            res_e = json.loads(body_e)
            self.assertEqual(res_e["mode"], "deterministic")
            self.assertTrue(res_e["model_failed"])
            self.assertIn(res_e["fallback_reason"], ("cloud_http_error:500", "answer_http_error:500"))
            self.assertIn("просад", res_e["reply"].lower())

        # Offline paraphrase ("сколько из них съедают расходы") + Single manual fund preservation ("2 -> remove -> 1 -> reset")
        c1, _ = run_agent_turn("Сравни INFL и SUGB", AgentState(), self.funds)
        _, res_phrase = run_agent_turn("Разложи эти варианты по тому, сколько из них съедают расходы", c1, self.funds)
        self.assertEqual(res_phrase["action"], "compare_funds")
        self.assertEqual(res_phrase["comparison"]["criterion"], "fee")
        self.assertEqual(res_phrase["comparison"]["ordered"][0]["id"], "191")

        c2, _ = run_agent_turn("Убери INFL", c1, self.funds)
        self.assertEqual(c2.fund_ids, ("152",))
        self.assertEqual(c2.manual_compare_ids, ("152",))
        g1, _ = run_agent_turn("У меня 100 000, хочу 120 000 через три года", c2, self.funds)
        g2, _ = run_agent_turn("Умеренные колебания", g1, self.funds)
        g3, _ = run_agent_turn("Нет, готов ждать", g2, self.funds)
        self.assertEqual(g3.manual_compare_ids, ("152",))
        rst_state, rst_res = run_agent_turn("Я передумал, начнём заново", g3, self.funds)
        self.assertEqual(rst_state.manual_compare_ids, ("152",))
        self.assertEqual(rst_state.fund_ids, ())
        self.assertIsNone(rst_state.amount_rub)
        self.assertEqual(rst_res["saved_manual_compare"][0]["id"], "152")

    def test_data_snapshot_integrity_and_env_isolation(self):
        import model
        from catalog import day_text

        self.assertEqual(len(self.funds), 376)
        self.assertEqual(len({f.id for f in self.funds}), 376)
        self.assertEqual(day_text(max(f.checked_on for f in self.funds)), "10.12.2026")
        for f in self.funds:
            if f.drawdown is not None:
                self.assertGreaterEqual(f.drawdown, 0)
            if f.fee is not None:
                self.assertGreaterEqual(f.fee, 0)
        # No local LLM endpoints (Ollama / localhost LLM) anywhere in model routing
        self.assertNotIn("11434", model.GEEKWO_BASE_URL)
        self.assertNotIn("ollama", Path("model.py").read_text(encoding="utf-8").lower())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(model.cloud_configured())
            self.assertEqual(model.active_cloud_provider(), "")


if __name__ == "__main__":
    unittest.main()
