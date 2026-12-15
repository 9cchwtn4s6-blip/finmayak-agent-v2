import time
import unittest
from unittest.mock import patch
import fund_conversation as fc

class TestConversation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.body=dict(message="Я сомневаюсь",offline=False)
        self.data=dict(guard_verdict="ok",state={"awaiting_slot":"liquidity"},reply="Могут ли деньги понадобиться раньше?",
                       action="clarify",tools_called=["dialogue.coach"])
        provider=patch.object(fc.model,"active_cloud_provider",return_value="gigachat")
        provider.start()
        self.addCleanup(provider.stop)

    async def test_skip(self):
        with patch.object(fc,"generate") as gen:
            for body,data in [({"offline":True},{}),({},{"guard_verdict":"injection_blocked"}),
                              ({"adjustment":{"field":"months"}},{}),({},{"answer_source":"knowledge"}),
                              ({},{"action":"guarantee_warning"}),({},{"model_failed":True})]:
                await fc.finish({**self.body,**body},{**self.data,**data},time.monotonic())
            gen.assert_not_called()

    async def test_preserve_state(self):
        with patch.object(fc,"generate",side_effect=[ValueError(), "А если деньги понадобятся раньше?"]) as gen:
            await fc.finish(self.body,self.data,time.monotonic())
            self.assertEqual(gen.call_count,2)
            self.assertEqual(self.data["dialogue_status"],"verified")
            self.assertEqual(self.data["state"],{"awaiting_slot":"liquidity"})
            self.assertEqual(self.data["mode"],"cloud")

    async def test_fail_closed(self):
        with patch.object(fc,"generate",side_effect=ValueError()) as gen:
            await fc.finish(self.body,self.data,time.monotonic())
            self.assertEqual(gen.call_count,2)
            self.assertTrue(self.data["model_failed"])
            self.assertNotIn("brief",self.data)
            self.assertEqual(self.data["dialogue_status"],"unverified")

    def test_bad_output(self):
        for text in ["Нужен фонд с ежедневным погашением?", "А если забрать 500 ₽ раньше?", "Какой срок вам подходит?",
                     "У SUGB 0,33% против 0,63% у INFL."]:
            msg={"choices":[{"finish_reason":"stop","message":{"content":text}}]}
            with patch.object(fc.model,"_gigachat_chat",return_value=msg), patch.object(fc.model,"verify_explanation") as check:
                with self.assertRaises(ValueError):
                    fc.generate("Сравни","У INFL 0,33% против 0,63% у SUGB.","","model",None if "SUGB" in text else "liquidity")
                check.assert_not_called()
