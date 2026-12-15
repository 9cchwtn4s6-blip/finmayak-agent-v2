"""End-to-end, stateless agent API dialogues using synthetic fund requests."""
import asyncio
import json
import unittest
from unittest.mock import patch

import server
from test_planner_and_web import call_asgi


class CoachingTests(unittest.TestCase):
    def ask(self, message, previous=None, online=False):
        status, _, body = asyncio.run(call_asgi(server.app, "POST", "/api/agent", {
            "message": message, "state": (previous or {}).get("state", {}),
            "offline": not online, "use_cache": False,
        }))
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_speaking_with_a_beginner(self):
        profile = self.ask("У меня 100 000 ₽ на 3 года")
        self.assertEqual(profile["state"]["awaiting_slot"], "risk_tolerance")
        self.assertEqual(profile["brief"].count("?"), 1)
        self.assertNotIn("100 000", profile["brief"])
        with patch("server.plan_cloud_action", side_effect=AssertionError("Unnecessary reclassification")):
            why = self.ask("Зачем тебе это?", profile, True)
            doubt = self.ask("Я сомневаюсь", why, True)
        self.assertNotEqual(doubt["reply"], why["reply"])
        self.assertIn("dialogue.coach", doubt["tools_called"])
        self.assertEqual(doubt["state"]["awaiting_slot"], "risk_tolerance")
        self.assertEqual(doubt["state"]["risk_tolerance"], "")
        self.assertEqual(doubt["state"]["amount_rub"], 100000)
        self.assertIn("Никакое", [q["label"] for q in doubt["quick_replies"]])
        blocked = self.ask(doubt["quick_replies"][0]["message"], doubt)
        self.assertTrue(blocked["state"]["paused"])
        pause = self.ask("Какой фонд выбрать?", blocked)
        self.assertTrue(pause["state"]["paused"])
        self.assertNotIn("evaluation", pause)
        self.assertNotIn("compare_funds", pause["tools_called"])

    def test_no_prescription(self):
        matched = self.ask("Финансовая подушка 100 000 ₽ на 6 месяцев, умеренный риск, деньги нужны в любой момент")
        self.assertIn("подушк", matched["brief"])
        self.assertTrue(matched["evaluation"]["ranked_funds"])
        follow = self.ask("Какой бы ты выбрал?", matched)
        self.assertIn("сравнить", follow["reply"].lower())
        self.assertEqual(follow["state"]["criterion"], matched["state"]["criterion"])
        self.assertEqual(follow["state"]["fund_ids"], matched["state"]["fund_ids"])
        compare = self.ask(follow["quick_replies"][1]["message"], follow)
        self.assertEqual(compare["state"]["criterion"], "drawdown")
        self.assertTrue(compare["brief"])
        why = self.ask("Почему эти варианты?", matched)
        self.assertEqual(why["action"], "explain_selection")
        self.assertIn("расходам", why["brief"])
        self.assertLess(len(why["brief"]), len(why["reply"]))

    def test_price_never_guaranteed(self):
        d = self.ask("У меня 100 ₽, хочу 1 миллиард за год")
        self.assertEqual(d["evaluation"]["status"], "no_match")
        self.assertFalse(d["evaluation"]["ranked_funds"])
        self.assertIn("пересчитать", d["brief"])

    def test_recheck_on_catalog_update(self):
        pair = self.ask("Сравни SUGB и INFL по расходам")
        pair["state"]["catalog_revision"] += 1
        self.assertTrue(self.ask("Что выбрать?", pair)["stale_result"])

    def test_preserve_workflow_after_detour(self):
        comparison = self.ask("Сравни SUGB и INFL по расходам и доходности за 8 лет, посчитай разницу")
        doubt = self.ask("Я сомневаюсь", comparison)
        self.assertEqual(doubt["state"]["dialogue"]["pending"], "period")
        returned = self.ask("За три года", doubt)
        self.assertIn("dialogue.resume", returned["tools_called"])
        self.assertIn("calculator.difference", returned["tools_called"])

    def test_guardrails_have_priority(self):
        partial = self.ask("У меня 100 000 ₽ на 3 года")
        blocked = self.ask("Я сомневаюсь, мне нельзя потерять ни рубля", partial)
        self.assertTrue(blocked["state"]["paused"])
        self.assertNotIn("dialogue.coach", blocked["tools_called"])

    def test_ask_only_unknowns_after_slot_reorder(self):
        with patch("server.cloud_configured", return_value=True), patch("server.active_cloud_provider", return_value="gigachat"), patch(
            "server.plan_cloud_action", return_value=({"action": "evaluate_goal", "goal": "cushion"}, {})
        ), patch("agent_decisions.choose", return_value="liquidity"):
            d = self.ask("Подбери фонд для подушки", online=True)
        self.assertIn("раньше срока?", d["brief"])
        self.assertEqual(d["state"]["awaiting_slot"], "liquidity")
        self.assertEqual(self.ask("А зачем?", d)["state"]["awaiting_slot"], "liquidity")

    def test_compare_and_explain_are_distinct(self):
        compare = self.ask("Сравни SUGB и INFL по расходам")
        why = self.ask("Что получаю и чем жертвую?", compare)
        self.assertNotEqual(compare["brief"], why["brief"])
        self.assertIn("INFL", why["brief"])
        self.assertIn("SUGB", why["brief"])
        self.assertIn("просадка", why["brief"])

    def test_no_mixing_windows(self):
        from agent_decisions import _tradeoff_summary
        a = dict(label="A", group="money", drawdown_text="1%", drawdown_months=36, drawdown_date="01.01.2026")
        b = dict(a, label="B", drawdown_text="2%", drawdown_months=12)
        self.assertIn("нет сопоставимых", _tradeoff_summary([a,b]))
