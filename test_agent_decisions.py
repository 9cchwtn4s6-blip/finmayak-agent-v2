"""Reproducible scenarios with no provider charges and no customer messages."""
import asyncio
import json
import unittest
from unittest.mock import patch

import agent_decisions
import contextual_tools
import server
from agent import AgentState
from catalog import percent
from test_planner_and_web import call_asgi


class DecisionTests(unittest.TestCase):
    def ask(self, message, previous=None, online=False):
        state = (previous or {}).get("state", {})
        status, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
            "message": message, "state": state, "offline": not online, "use_cache": False,
        }))
        self.assertEqual(status, 200)
        return json.loads(body)

    def pair(self):
        return self.ask("Сравни SUGB и INFL по расходам")

    MULTI = "У меня две цели: подушка 100 000 ₽ на 6 месяцев и квартира 500 000 ₽ на 5 лет"

    def test_separate_profiles(self):
        first = self.ask(self.MULTI)
        self.assertEqual(first["state"]["amount_rub"], 100000)
        home = self.ask("Перейдём к цели Жильё", first)
        self.assertEqual(home["state"]["amount_rub"], 500000)
        edit = self.ask("Умеренный риск, срок 4 года", home)
        back = self.ask("Вернемся к первой цели", edit)
        self.assertEqual(back["state"]["horizon_months"], 6)
        self.assertFalse(back["state"]["risk_tolerance"])
        self.assertEqual(back["state"]["goals"]["home"]["horizon_months"], 48)
        self.assertEqual(back["state"]["goals"]["home"]["risk_tolerance"], "moderate")
        reset = self.ask("Я передумал, начнём заново", back)
        self.assertNotIn("goals", reset["state"])

    def test_do_not_split_shared_budget(self):
        d = self.ask("Раздели 200 000 ₽ на подушку и квартиру")
        self.assertNotIn("goals", d["state"])
        self.assertIsNone(d["state"]["amount_rub"])
        self.assertEqual(d["action"], "clarify")

    def test_other_goal_does_not_overwrite(self):
        first = self.ask(self.MULTI)
        d = self.ask("Для квартиры измени срок на 8 лет", first)
        self.assertEqual(d["state"]["goals"], first["state"]["goals"])
        self.assertEqual(len(d["quick_replies"]), 2)

    def test_untrusted_goal_payload(self):
        first = self.ask(self.MULTI)
        first["state"]["goals"]["home"].update(fund_ids=["555"], malicious="arbitrary", goal="save")
        d = self.ask("Покажи мои цели", first)
        self.assertNotIn("malicious", str(d))
        self.assertNotIn("fund_ids", d["state"]["goals"]["home"])
        self.assertIn("500 000", d["reply"])

    def test_model_orders_goals_without_moving_amounts(self):
        with patch("server.active_cloud_provider", return_value="gigachat"), patch(
             "agent_decisions.choose", side_effect=["start_home", "risk_tolerance"]) as choose:
            result = self.ask(self.MULTI, online=True)
        self.assertEqual(result["state"]["active_goal"], "home")
        self.assertEqual(result["state"]["amount_rub"], 500000)
        self.assertNotIn("500000", str(choose.call_args_list))
        self.assertEqual(result["tools_called"].count("cloud.next_action"), 2)

    def test_incremental_goal(self):
        first = self.ask("Финансовая подушка 100 000 ₽ на 6 месяцев")
        second = self.ask("Добавь ещё одну цель: квартира 500 000 ₽ на 5 лет", first)
        self.assertEqual(second["state"]["active_goal"], "home")
        self.assertEqual(second["state"]["goals"]["reserve"]["amount_rub"], 100000)

    def test_shorthand_windows(self):
        d = self.ask("Сравни SUGB и INFL по доходности за 1, 3 и 5 лет")
        self.assertEqual(d["reply"].count("Историческая доходность"), 3)

    def test_many_windows(self):
        d = self.ask("Сравни SUGB и INFL по расходам и доходности за год и за три года, посчитай разницу")
        self.assertEqual(d["tools_called"].count("calculator.difference"), 3)
        self.assertEqual(d["reply"].count("Историческая доходность"), 2)
        self.assertIn("verify.catalog", d["tools_called"])
        self.assertNotIn("verify.rejected", d["tools_called"])

    def test_mixed_coverage(self):
        d = self.ask("Сравни SUGB и INFL по доходности за 8 лет и за 3 года, посчитай разницу")
        self.assertEqual(d["next_question"], "period")
        self.assertEqual(d["tools_called"].count("calculator.difference"), 1)
        self.assertIn("нет подтверждённых данных", d["reply"])
        self.assertIn("dialogue.resume", self.ask("За год", d)["tools_called"])

    def test_mismatched_catalog_stops_publication(self):
        with patch("fund_evidence.fact", side_effect=["ошибка", "ошибка", "проверено", "проверено"]):
            d = self.ask("У обоих какие расходы?", self.pair())
        self.assertIn("verify.rejected", d["tools_called"])
        self.assertNotIn("ошибка", d["reply"])
        self.assertFalse(d["sources"])

    def test_fake_shortlist_rejected(self):
        first = self.ask("У меня 100 000 ₽ на 5 лет, готов ждать, умеренный риск")
        self.assertTrue(first["evaluation"]["ranked_funds"])
        first["evaluation"]["ranked_funds"][0]["fee_text"] = "999%"
        _, result = agent_decisions.check_shortlist(AgentState(), AgentState.from_dict(first["state"]),
                                                     first, server.FUNDS, [])
        self.assertNotIn("evaluation", result)
        self.assertNotIn("999%", result["reply"])

    def test_sticky_speech(self):
        d = self.ask("Объясни простыми словами что такое фонд")
        d = self.ask("Что такое просадка?", d)
        self.assertEqual(d["explanation_style"], "simple")
        d = self.ask("Объясни подробно что такое пай", d)
        self.assertEqual(d["explanation_style"], "detail")

    def test_judge_must_explicitly_accept(self):
        import model
        with patch("model._gigachat_chat") as chat:
            for verdict in [False, 1, "true", None]:
                chat.return_value = {"choices": [{"finish_reason": "stop",
                    "message": {"content": json.dumps({"supported": verdict})}}]}
                with self.assertRaises(ValueError):
                    model.verify_explanation("вопрос", "ответ", ["источник"], "mock")

    def test_complex_turn_resume_after_detour(self):
        result = self.ask("Сравни SUGB и INFL по расходам и доходности за 8 лет, посчитай разницу и объясни")
        self.assertIn("calculator.difference", result["tools_called"])
        self.assertIn("knowledge.retrieve", result["tools_called"])
        self.assertEqual(result["next_question"], "period")
        for question in ("Что такое пай?", "Что такое СЧА?", "Что такое фонд?"):
            result = self.ask(question, result)
            self.assertEqual(result["state"]["dialogue"]["task"]["metrics"], ["return"])
        continued = self.ask("Продолжим", result)
        self.assertEqual(continued["next_question"], "period")
        final = self.ask("За три года", continued)
        self.assertIn("calculator.difference", final["tools_called"])
        self.assertIn("dialogue.resume", final["tools_called"])
        self.assertNotIn("task", final["state"]["dialogue"])
        self.assertNotIn("Фактические расходы", final["reply"])

    def test_resume_rechecks_catalog_version(self):
        result = self.ask("А у них какая доходность за 8 лет?", self.pair())
        result["state"]["catalog_revision"] += 1
        for query in ("Продолжим", "Тогда за три года", "Давайте вернемся к сравнению"):
            answer = self.ask(query, result)
            self.assertTrue(answer.get("stale_result"))
            self.assertNotIn("catalog.lookup_fund", answer["tools_called"])

    def test_replan_from_incomparable(self):
        obs = dict(count=2, metrics=["fee"], missing=[], explainable=["fee"],
                   difference_requested=False, explain_requested=False)
        done = []
        def run(step):
            done.append(step)
            return {"incomparable": ["fee"]} if step == "difference" else {}
        import time
        with patch("agent_decisions.choose", side_effect=["difference", "explain"]) as choices:
            failed = asyncio.run(agent_decisions.investigate(obs, [], time.monotonic(), run, True))
        self.assertFalse(failed)
        self.assertEqual(done, ["difference", "explain"])
        allowed, next_obs = choices.call_args.args
        self.assertNotIn("difference", allowed)
        self.assertEqual(next_obs["completed"]["difference"]["incomparable"], ["fee"])

    def test_invalid_plan_does_not_skip_requested_tools(self):
        with patch("contextual_tools.active_cloud_provider", return_value="gigachat"), patch(
            "contextual_tools.plan", return_value={"metrics": ["fee", "return"], "difference": True, "explain": True}
        ), patch("agent_decisions.choose", side_effect=ValueError()):
            d = self.ask("Сравни SUGB и INFL по расходам и доходности за три года, объясни разницу", online=True)
        self.assertTrue(d["model_failed"])
        self.assertEqual(d["tools_called"].count("calculator.difference"), 2)
        self.assertEqual(d["tools_called"].count("knowledge.retrieve"), 2)

    def test_return_period_resume(self):
        pair = self.pair()
        missing = self.ask("Какая у них доходность за 8 лет?", pair)
        self.assertEqual(missing["next_question"], "period")
        self.assertNotIn("%", missing["reply"])
        self.assertIn("catalog.common_periods", missing["tools_called"])
        for option in missing["quick_replies"]:
            answer = self.ask(option["message"], missing)
            self.assertIn("%", answer["reply"])
            self.assertEqual(answer["next_question"], "")
        result = self.ask("За три года", missing)
        second = self.ask("А у второго?", result)
        self.assertEqual(second["fund"]["id"], pair["state"]["last_ordered_ids"][1])
        self.assertEqual(second["state"]["dialogue"]["period"], "3y")
        self.assertIn(second["fund"]["period_returns"]["3y"]["text"], second["reply"])
        self.assertEqual(second["state"]["horizon_months"], pair["state"]["horizon_months"])

    def test_ambiguity_and_answer(self):
        result = self.ask("Какие у него расходы?", self.pair())
        self.assertEqual(result["next_question"], "fund")
        selected = self.ask(result["quick_replies"][1]["message"], result)
        self.assertEqual(selected["fund"]["id"], result["state"]["last_ordered_ids"][1])
        self.assertIn("Фактические расходы", selected["reply"])

    def test_conflicts_no_automatic_change(self):
        for msg, slot in (("Хочу низкий риск и высокий риск", "risk_tolerance"),
                          ("Нужен быстрый доступ, но готов ждать весь срок", "liquidity")):
            answer = self.ask(msg)
            self.assertEqual(answer["next_question"], slot)
            self.assertFalse(answer["state"][slot])
            self.assertNotIn("goal.evaluate", answer["tools_called"])
            self.assertEqual(answer["state"]["awaiting_slot"], slot)
            resolved = self.ask(answer["quick_replies"][0]["message"], answer)
            self.assertTrue(resolved["state"][slot])

    def test_choose_only_unknown_slot(self):
        with patch("server.cloud_configured", return_value=True), patch("server.active_cloud_provider", return_value="gigachat"), patch(
            "server.plan_cloud_action", return_value=({"action": "evaluate_goal", "goal": "cushion",
            "horizon_months": 24, "amount_rub": 1500, "risk_tolerance": "low", "liquidity": "anytime"}, {})
        ), patch("agent_decisions.choose", return_value="liquidity") as choose:
            d = self.ask("Помоги подобрать фонд для финансовой подушки", online=True)
            self.assertEqual(d["state"]["awaiting_slot"], "liquidity")
            self.assertIsNone(d["state"]["horizon_months"])
            self.assertIsNone(d["state"]["amount_rub"])
            self.assertFalse(d["state"]["risk_tolerance"])
            self.assertIn("раньше срока?", d["reply"])
            self.assertEqual(d["reply"].count("?"), 1)
            choose.assert_called_once()
        self.assertEqual(set(agent_decisions.questions(AgentState(horizon_months=12, amount_unknown=True))),
                         {"liquidity", "risk_tolerance"})

    def test_second_step_observes_and_rejects_bad_actions(self):
        pair = self.pair()
        with patch("contextual_tools.active_cloud_provider", return_value="gigachat"), patch(
            "contextual_tools.plan", return_value={"metrics": ["fee"], "difference": False, "explain": False}
        ), patch("agent_decisions._gigachat_chat") as chat:
            for step in ("difference", "explain", "reset_goal"):
                chat.return_value = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"next": step})}}]}
                d = self.ask("Какие у них расходы?", pair, True)
                observation = json.loads(chat.call_args.kwargs["messages"][1]["content"])["observation"]
                self.assertEqual(observation["count"], 2)
                self.assertNotIn("amount_rub", observation)
                self.assertEqual(d["model_failed"], step == "reset_goal")
                self.assertEqual("calculator.difference" in d["tools_called"], step == "difference")
                self.assertEqual("knowledge.retrieve" in d["tools_called"], step == "explain")
                self.assertEqual(d["state"]["result_id"], pair["state"]["result_id"])

    def test_bad_client_memory_is_not_a_tool(self):
        pair = self.pair()
        pair["state"]["dialogue"] = {"pool": pair["state"]["last_ordered_ids"], "recent": [{}, "erase"],
                                     "period": ["1y"], "focus": ["not-an-id"], "pending": {}}
        d = self.ask("Какая у него доходность?", pair)
        self.assertEqual(d["next_question"], "fund")
        self.assertNotIn("erase", str(d))

    def test_available_windows_reach_model_before_question(self):
        pair = self.pair()
        with patch("contextual_tools.active_cloud_provider", return_value="gigachat"), patch(
            "contextual_tools.plan", return_value={"metrics": ["return"], "difference": False, "explain": False}
        ), patch("agent_decisions.choose", return_value="ask_long") as decide:
            d = self.ask("А у них какая доходность за 8 лет?", pair, True)
            observation = decide.call_args.args[1]
            self.assertEqual(observation["tool"], "common_periods")
            self.assertNotIn("8y", observation["available"])
            self.assertIn("period_options.ask_long", d["tools_called"])
            self.assertNotIn("%", d["reply"])
            self.assertIn("12 мес.", d["quick_replies"][0]["label"])

    def test_search_result_controls_next_step(self):
        with patch("server.cloud_configured", return_value=True), patch("server.active_cloud_provider", return_value="gigachat"), patch(
            "server.plan_cloud_action", return_value=({"action": "search_funds", "query": "золото"}, {})
        ), patch("agent_decisions.choose", return_value="ask_goal") as choose:
            answer = self.ask("Покажи фонды с золотом", online=True)
            self.assertEqual(answer["next_question"], "ask_goal")
            self.assertIn("ask_goal", choose.call_args.args[0])
            self.assertNotIn("amount_rub", str(choose.call_args))
            goal = self.ask(answer["quick_replies"][0]["message"], answer)
            self.assertEqual(goal["state"]["goal"], "cushion")

    def test_stale_pair_requires_refresh_before_plan(self):
        pair = self.pair()
        pair["state"]["catalog_revision"] = pair["catalog_revision"] + 1
        with patch("contextual_tools.plan") as plan:
            d = self.ask("Какая у них разница по расходам?", pair, True)
            self.assertTrue(d["stale_result"])
            plan.assert_not_called()

    def test_mixed_metrics_and_missing_minimum(self):
        pair = self.pair()
        d = self.ask("А у второго какие расходы и рейтинг?", pair)
        self.assertIn("Фактические расходы", d["reply"])
        self.assertIn("Рейтинг", d["reply"])
        self.assertEqual(self.ask("А у первого?", d)["next_question"], "metric")
        for item, name in (("какой минимум входа", "Минимум для входа"), ("сколько стоит пай", "Цена пая"),
                           ("какая СЧА", "СЧА"), ("какие выплаты", "Выплаты"),
                           ("кто управляет", "Управляющая компания"), ("какая группа", "Группа фонда"),
                           ("какого типа", "Тип фонда"), ("какой источник", "Источник")):
            with self.subTest(item=item):
                result = self.ask(f"А у второго {item}?", pair)
                self.assertIn(name, result["reply"])
                self.assertEqual(result["fund"]["id"], pair["state"]["last_ordered_ids"][1])


def matrix_case(fund, period):
    def test(self):
        state = AgentState(fund_ids=(fund.id,), amount_rub=58600, horizon_months=17)
        verdict = server.inspect_input_guardrails("проверка", role=None, user_context=None,
            trusted_role="public_client", cfg=server.load_agent_config())
        message = "Какая у первого доходность за " + period + "?"
        with patch("contextual_tools.record_trace", return_value=(False, "")):
            result = asyncio.run(contextual_tools.respond(message, state, {}, (fund,), verdict,
                server.load_agent_config(), True, "test", "", "", 1, 0))
        code = {"месяц":"1m", "три месяца":"3m", "полгода":"6m", "год":"1y", "три года":"3y", "восемь лет":"8y"}[period]
        self.assertEqual(result["state"]["dialogue"]["period"], code)
        expected = fund.get_period_return(code)
        self.assertEqual(result["state"]["amount_rub"], 58600)
        self.assertEqual(result["state"]["horizon_months"], 17)
        self.assertEqual(result["sources"][0]["url"], fund.source)
        if expected:
            self.assertIn(percent(expected[0], signed=True), result["reply"])
        else:
            self.assertNotIn("%", result["reply"])
            self.assertIn("нет подтверждённых данных", result["reply"])
    return test


class EvidenceMatrix(unittest.TestCase):
    """40 catalog rows spread across the snapshot × 6 periods."""


for row in server.FUNDS[::max(1, len(server.FUNDS)//40)][:40]:
    for i, window in enumerate(("месяц", "три месяца", "полгода", "год", "три года", "восемь лет")):
        setattr(EvidenceMatrix, f"test_row_{row.id}_period_{i}", matrix_case(row, window))
