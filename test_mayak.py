import io
import json
import unittest
from collections import Counter
from dataclasses import replace
from datetime import date
from unittest.mock import patch

from catalog import compare, compare_selected, load_catalog
from dialogue import Intent, Session, interpret_offline, respond
from model import classify


class MayakTests(unittest.TestCase):
    def setUp(self):
        self.funds = load_catalog()
        self.demo = Session(group="bonds", criterion="drawdown", demo=True)

    def test_dialogue_examples(self):
        cases = [
            ("Куда вложить деньги?", Intent()),
            ("Какие бывают фонды?", Intent(topic="groups")),
            ("Что такое БПИФ?", Intent(topic="fund")),
            ("Объясни, что означает просадка", Intent(topic="drawdown")),
            ("Что такое фактические расходы?", Intent(topic="fee")),
            ("Что значит доходность за год?", Intent(topic="return")),
            ("Что означают звёзды?", Intent(topic="stars")),
            ("Я смотрю фонды гособлигаций, но не понимаю, что такое просадка.", Intent(group="bonds", topic="drawdown")),
            ("А если мне важнее расходы?", Intent(criterion="fee")),
            ("Давай сравним по просадке", Intent(criterion="drawdown")),
            ("Покажи ОФЗ с меньшими расходами", Intent(group="bonds", criterion="fee")),
            ("Денежный рынок в рублях", Intent(group="money")),
            ("Акции крупных компаний", Intent(group="stocks")),
            ("Акции или облигации?", Intent(topic="groups")),
            ("Валютные облигации", Intent(outside=True)),
            ("Деньги понадобятся через три года", Intent(horizon="long")),
            ("Деньги нужны через 12 месяцев", Intent(horizon="year")),
            ("Через пару месяцев", Intent(horizon="soon")),
            ("Деньги нужны через месяц, потерять не готов", Intent(guarantee=True)),
            ("Почему поменялся порядок?", Intent(topic="why")),
        ]
        for message, expected in cases:
            with self.subTest(message=message):
                intent = interpret_offline(message)
                self.assertEqual(intent, expected)
                self.assertTrue(respond(Session(), intent, self.funds)[1])

    def test_snapshot_and_missing_drawdown(self):
        self.assertEqual(Counter(fund.group for fund in self.funds), {"bonds": 4, "money": 4, "stocks": 4})
        self.assertEqual({fund.checked_on for fund in self.funds}, {date(2026, 12, 8)})
        for group in ("bonds", "money", "stocks"):
            result = compare(self.funds, group, "drawdown")
            self.assertEqual(result.comparable, 3)
            self.assertTrue(all(fund.drawdown_months == 36 for fund in result.ranked))
        self.assertFalse(any(fund.stars for fund in self.funds if fund.group == "money"))

    def test_different_drawdown_dates_cannot_be_ranked_together(self):
        funds = tuple(
            replace(fund, drawdown_date=date(2026, 10, 31)) if fund.id == "191" else fund
            for fund in self.funds
        )
        self.assertEqual(compare(funds, "bonds", "drawdown", demo=True).ranked, ())

    def test_fee_tradeoff_only_compares_drawdown_on_a_common_date(self):
        order = ["191", "152"]
        original = compare_selected(self.funds, order, "fee")
        self.assertIn("против", original.tradeoffs[0]["sacrifice"])

        funds = tuple(
            replace(fund, drawdown_date=date(2026, 10, 31)) if fund.id == "152" else fund
            for fund in self.funds
        )
        changed = compare_selected(funds, order, "fee")
        self.assertEqual([fund.id for fund in changed.ordered], order)
        self.assertNotIn("против", changed.tradeoffs[0]["sacrifice"])

    def test_demo_switches_order_and_keeps_the_group(self):
        start = compare(self.funds, "bonds", "drawdown", demo=True)
        state, text = respond(self.demo, interpret_offline("А если мне важнее расходы?"), self.funds)
        after = compare(self.funds, state.group, state.criterion, demo=state.demo)
        self.assertEqual([fund.label for fund in start.ranked], ["SUGB", "INFL"])
        self.assertEqual([fund.label for fund in after.ranked], ["INFL", "SUGB"])
        self.assertIn("Порядок изменился", text)
        self.assertIn("0,33%", text)
        self.assertIn("4,08%", text)

    def test_guarantee_pauses_active_comparison(self):
        state, _ = respond(self.demo, interpret_offline("Можно с гарантией сохранности?"), self.funds)
        self.assertTrue(state.paused)
        after, text = respond(state, Intent(criterion="fee"), self.funds)
        self.assertEqual(after, state)
        self.assertIn("учебное сравнение", text)

    def test_cloud_transport_and_timeout(self):
        env = {"YANDEX_API_KEY": "test-key", "YANDEX_FOLDER_ID": "test-folder", "YANDEX_MODEL": ""}
        result = {"group": "", "criterion": "fee", "horizon": "", "topic": "", "guarantee": False, "outside": False}
        envelope = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]}
        with patch.dict("os.environ", env), patch("model.urlopen", return_value=io.BytesIO(json.dumps(envelope).encode())) as send:
            self.assertEqual(classify("Что-нибудь без лишних издержек", self.demo, offline=False), (Intent(criterion="fee"), False))
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "https://ai.api.cloud.yandex.net/v1/chat/completions")
            self.assertEqual(json.loads(request.data)["model"], "gpt://test-folder/aliceai-llm-flash")
            self.assertEqual(send.call_args.kwargs["timeout"], 6)
        with patch.dict("os.environ", env), patch("model.urlopen", side_effect=TimeoutError):
            self.assertEqual(classify("Мне важнее расходы", self.demo, offline=False), (Intent(criterion="fee"), True))


if __name__ == "__main__":
    unittest.main()
