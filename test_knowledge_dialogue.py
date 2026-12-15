"""Regression cases for follow-up explanations through the public agent route."""

import asyncio
import json
import unittest
from unittest.mock import patch

import server
import contextual_tools
from dataclasses import replace
from knowledge import find_passages, teaching_example
from test_planner_and_web import call_asgi


class TeachingDialogueTests(unittest.TestCase):
    def setUp(self):
        server.RESPONSE_CACHE.clear()
        self.addCleanup(server.RESPONSE_CACHE.clear)

    def ask(self, message, previous=None, offline=True):
        previous = previous or {}
        status, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
            "message": message,
            "knowledge_ref": previous.get("knowledge_ref", ""),
            "state": previous.get("state", {"amount_rub": 75000, "profile_version": 4}),
            "offline": offline,
        }))
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_forecast_does_not_change_goal_or_pause_selection(self):
        ids = ["200", "143", "180"]
        result = {"state":dict(goal="cushion", amount_rub=100000, horizon_months=12,
                  liquidity="anytime", risk_tolerance="low", criterion="drawdown",
                  fund_ids=ids, last_ordered_ids=ids, last_action="compare_funds")}
        for question in ("Какой фонд лучше по прогнозу дохода?", "У тебя есть прогноз дохода?",
                         "Почему у всех нулевая просадка?"):
            result = self.ask(question, result)
            self.assertEqual(result["action"], "explain_metric")
            self.assertIn("внутри месяца" if "просадка" in question else "нет прогноза", result["brief"])
            self.assertFalse(result["state"]["paused"])
            self.assertEqual(result["state"]["fund_ids"], ids)
            self.assertEqual(result["state"]["horizon_months"], 12)
        history = self.ask(result["quick_replies"][0]["message"], result)
        self.assertEqual(history["charts"][0]["metric"], "return")
        self.assertEqual([r["id"] for r in history["charts"][0]["rows"]], ids)
        self.assertEqual(history["state"]["horizon_months"], 12)

    def test_followup_changes_style_and_keeps_budget(self):
        first = self.ask("Расскажи мне что такое фонд")
        second = self.ask("А что такое фонд?", first)
        self.assertNotEqual(first["reply"], second["reply"])
        self.assertEqual(second["explanation_style"], "simple")
        for amount in ("тысячей рублей", "1 000 ₽", "1 тыс.", "1000 рублей"):
            with self.subTest(amount=amount):
                result = self.ask(f"Объясни ещё проще на примере с {amount}", second)
                self.assertIn("1 000 ₽", result["reply"])
                self.assertIn("10 паёв", result["reply"])
                self.assertEqual(result["state"]["amount_rub"], 75000)
                self.assertEqual(result["state"]["profile_version"], 4)
                self.assertFalse(result["model_failed"])
        changed = self.ask("А что такое просадка пая?", second)
        self.assertEqual(changed["knowledge_ref"], "drawdown")
        calculation = self.ask("А на примере 5 000 ₽?", changed)
        self.assertIn("4 500 ₽", calculation["reply"])
        self.assertNotIn("10 паёв", calculation["reply"])

    def test_cloud_refusal_retries_without_caching_failure(self):
        question = "Объясни на примере 2 555 ₽"
        context = {"knowledge_ref": "unit"}
        with patch("server.active_cloud_provider", return_value="gigachat"), patch(
            "server.answer_from_knowledge",
            side_effect=[ValueError("validation"), ("Пай показывает долю в фонде.", ["unit"], {})],
        ) as generate:
            fallback = self.ask(question, context, offline=False)
            self.assertTrue(fallback["retryable"])
            self.assertEqual(fallback["answer_source"], "reference")
            self.assertIn("25 паёв", fallback["reply"])
            self.assertIn("Останется 55 ₽", fallback["reply"])
            success = self.ask(question, context, offline=False)
            cached = self.ask(question, context, offline=False)
            self.assertEqual(generate.call_count, 2)
            self.assertEqual(success["mode"], "cloud")
            self.assertEqual(cached["reply"], success["reply"])
            self.assertEqual(cached["reply"].count("Учебный пример"), 1)

    def test_catalog_intent_and_ambiguous_values(self):
        self.assertFalse(find_passages("Подбери фонд на 1000 ₽ на год", "fund"))
        self.assertFalse(find_passages("Сравни SUGB и INFL на примере 1000 ₽", "unit"))
        for text in ("на примере 0 ₽", "на примере 12,5 ₽", "на примере 100 ₽ и 200 ₽",
                     "на примере двух тысяч рублей", "на примере 20 долларов"):
            self.assertEqual(teaching_example(text, "fund"), "")

    def test_comparison_memory_and_read_only_tools(self):
        pair = self.ask("Сравни SUGB и INFL по расходам")
        topic = self.ask("А что такое просадка?", pair)
        second = self.ask("А у второго она какая?", topic)
        first = self.ask("А у первого?", second)
        for i, result in enumerate((first, second)):
            self.assertEqual(result["fund"]["id"], pair["state"]["last_ordered_ids"][i])
            self.assertIn("Историческая просадка", result["reply"])
            self.assertEqual(result["state"]["profile_version"], pair["state"]["profile_version"])
        delta = self.ask("Какая у них разница по расходам? Объясни", first)
        self.assertIn("calculator.difference", delta["tools_called"])
        self.assertIn("knowledge.retrieve", delta["tools_called"])
        self.assertEqual(len(delta["sources"]), 3)
        self.assertEqual(self.ask("А у третьего?", delta)["action"], "clarify")
        self.assertEqual(self.ask("А у него какая просадка?", delta)["action"], "clarify")
        self.assertNotIn("dialogue", self.ask("Начни заново", delta)["state"])

    def test_context_tool_plan_rejects_unknown_tools(self):
        pair = self.ask("Сравни SUGB и INFL по расходам")
        def envelope(plan):
            return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]}
        with patch("contextual_tools.active_cloud_provider", return_value="gigachat"), patch(
            "contextual_tools._gigachat_chat", side_effect=[
                envelope(dict(metrics=["drawdown"], difference=True, explain=False)),
                envelope(dict(metrics=["admin"], difference=True, explain=False)),
                TimeoutError(),
            ]
        ) as chat:
            answer = self.ask("Насколько оба отклонялись от максимума?", pair, False)
            self.assertIn("Историческая просадка", answer["reply"])
            self.assertNotIn("amount_rub", str(chat.call_args))
            for _ in range(2):
                result = self.ask("А у второго какие расходы?", pair, False)
                self.assertTrue(result["model_failed"])
                self.assertNotIn("admin", result["tools_called"])
                self.assertIn("Фактические расходы", result["reply"])

    def test_incompatible_dates_and_missing_values(self):
        a = next(f for f in server.FUNDS if f.ticker == "SUGB")
        for b in (replace(a, fee_date=None), replace(a, fee=None), replace(a, group="other")):
            self.assertIn("не считаю", contextual_tools.difference([a, b], "fee"))
        self.assertIn("не считаю", contextual_tools.difference([a, replace(a, drawdown_months=6)], "drawdown"))
