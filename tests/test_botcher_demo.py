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

    def test_send_to_both_webhooks_on_opt_in(self):
        env={"PATH":os.environ["PATH"],"DISCORD_WEBHOOK_URL":"url-a","DISCORD_WEBHOOK_URL_B":"url-b","BOTCHER_WEBHOOK_URL":"ignored"}
        with patch.dict(os.environ,env,clear=True),patch.object(demo.n,"post") as post,patch.object(demo.n,"save_state") as save,contextlib.redirect_stdout(io.StringIO()):
            demo.run_demo("zmena-hrace",True)
            self.assertEqual([call.args[0] for call in post.call_args_list],["url-a","url-b","url-a","url-b"])
            self.assertTrue(all("TEST" in call.args[1]["content"] for call in post.call_args_list))
            save.assert_not_called()

    def test_test_failure_does_not_skip_other_destination(self):
        env={"PATH":os.environ["PATH"],"DISCORD_WEBHOOK_URL":"url-a","DISCORD_WEBHOOK_URL_B":"url-b"}
        with patch.dict(os.environ,env,clear=True),patch.object(demo.n,"post",side_effect=[RuntimeError("secret-token"),None,None,None]) as post,contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaisesRegex(RuntimeError,"nebyly doručeny"):
                demo.run_demo("beze-zmeny",True)
            self.assertEqual(post.call_count,4)
            self.assertNotIn("secret-token",out.getvalue())

    def test_no_webhook(self):
        with patch.dict(os.environ,{"PATH":os.environ["PATH"]},clear=True),patch.object(demo.n,"post") as post,contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,"nastav"):
                demo.run_demo("beze-zmeny",True)
            post.assert_not_called()


if __name__=="__main__":
    unittest.main()
