import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import test_botcher as demo


class TestBotcherDemo(unittest.TestCase):
    def test_scenarios(self):
        for scenario in demo.SCENARIOS:
            with self.subTest(scenario=scenario):
                a,b=demo.make_demo(scenario)
                self.assertEqual(len(a["embeds"]),1)
                self.assertEqual(len(b["embeds"]),2)
                for payload in (a,b):
                    self.assertIn("TEST",payload["content"])
                    self.assertEqual(payload["username"],"BOTcher")
                    self.assertEqual(payload["allowed_mentions"],{"parse":[]})
                    self.assertTrue(all(e["title"].startswith("🧪 TEST") for e in payload["embeds"]))
                if scenario=="beze-zmeny":
                    self.assertIn("Sestava beze změny",b["embeds"][0]["description"])
                elif scenario=="zmena-hrace":
                    self.assertIn("2. Dominik Hégr → 2. Nikolas Ullrich",b["embeds"][0]["description"])
                else:
                    self.assertIn("není veřejně vidět",b["embeds"][0]["description"])
                    self.assertNotIn("beze změny",b["embeds"][0]["description"])
                    self.assertIn("Sestavu zatím nelze vypsat",str(b))

    def test_preview_offline_and_never_touches_production(self):
        with patch.object(demo.n,"post") as post, patch.object(demo.n,"get_events") as live, patch.object(demo.n,"load_state") as load, patch.object(demo.n,"save_state") as save, patch.object(demo.n,"fetch") as fetch, tempfile.TemporaryDirectory() as out, contextlib.redirect_stdout(io.StringIO()):
            demo.run_demo("beze-zmeny",False,out)
            self.assertEqual(sorted(p.name for p in Path(out).glob("*.json")),["botcher-test-30.json","botcher-test-60.json"])
            for m in (post,live,load,save,fetch):
                m.assert_not_called()

    def test_send_only_with_opt_in_and_prefers_test_webhook(self):
        with patch.dict(os.environ,{"PATH":os.environ["PATH"],"BOTCHER_TEST_WEBHOOK_URL":"test-url","BOTCHER_WEBHOOK_URL":"prod-url"},clear=True),patch.object(demo.n,"post") as post,patch.object(demo.n,"save_state") as save,contextlib.redirect_stdout(io.StringIO()):
            demo.run_demo("zmena-hrace",True)
            self.assertEqual(post.call_count,2)
            for call in post.call_args_list:
                self.assertEqual(call.args[0],"test-url")
                self.assertIn("TEST",call.args[1]["content"])
            save.assert_not_called()

    def test_no_webhook(self):
        with patch.dict(os.environ,{"PATH":os.environ["PATH"]},clear=True),patch.object(demo.n,"post") as post,contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,"nastav"):
                demo.run_demo("beze-zmeny",True)
            post.assert_not_called()


if __name__=="__main__":
    unittest.main()
