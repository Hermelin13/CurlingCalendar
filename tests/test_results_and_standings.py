"""Offline regression tests for results, standings and both Discord destinations."""

import unittest
from unittest.mock import patch

from scripts import import_google_results as google
from scripts import import_official_results as official
from scripts import notify_standings as standings


class TestResultsAndStandings(unittest.TestCase):
    def test_position_parser(self):
        for text, expected in (("4.", 4), ("4", 4), (" 12. ", 12),
                               ("100", None), ("—", None), ("0.", None)):
            with self.subTest(text=text):
                self.assertEqual(standings.parse_position(text), expected)

    def test_google_standings_layout(self):
        rows = [[""] * 6 + ["4.", "CB Butchers"]]
        with patch.object(standings, "load_csv", return_value=rows):
            self.assertEqual(standings.google_position({}, "CB Butchers"), 4)
        with patch.object(standings, "load_csv", return_value=[["3.", "", "CB Butchers"]]):
            self.assertEqual(standings.google_position({}, "CB Butchers"), 3)

    def test_division_standings_with_nested_html(self):
        html = "<table><tr><td>4.</td><td><b>CB</b> <span>Butchers</span></td></tr></table>"
        with patch.object(standings.requests, "get") as get:
            get.return_value.text = html
            self.assertEqual(standings.division_position("https://example.invalid", "CB Butchers"), 4)

    def test_official_results_with_nested_html(self):
        html = """
        <p>20.12.2026 08:30 dráha 2</p>
        <table>
          <tr><th>Tým</th><th>TOTAL</th><th>LSD1</th><th>LSD2</th></tr>
          <tr><td><b>CB</b> <span>Butchers</span> *</td><td>7</td><td>25,0</td><td>35,0</td></tr>
          <tr><td>Kolibris QUEST</td><td>5</td><td>50,0</td><td>60,0</td></tr>
        </table>
        """
        (result,) = official.parse_official_page(html, "CB Butchers")
        self.assertEqual(result["date"], "2026-12-20")
        self.assertEqual(result["startTime"], "08:30")
        self.assertEqual(result["opponent"], "Kolibris QUEST")
        self.assertEqual((result["ourScore"], result["opponentScore"]), (7, 5))
        self.assertTrue(result["lsdAdvantage"])
        self.assertEqual(result["ourLsd1"], 25.0)
        events = [
            {"id": "other", "type": "match", "opponent": "Other", "date": result["date"]},
            {"id": "match", "type": "match", "opponent": "Kolibris QUEST", "date": result["date"]},
        ]
        self.assertEqual(official.match_event_id(result, events), "match")

    def test_google_results_with_short_rows(self):
        rows = [
            ["Dráha - Čas", "Tým", "Body", "Endy", "Kameny", "20.12.2026"],
            ["A - 08:30", "CB Butchers", "", "", "7"],
            ["", "Kolibris QUEST", "", "", "5"],
            ["A - 15:45", "CB Butchers", "", "", "3"],
            ["", "Other"],
            [],
        ]
        with patch.object(google, "load_google_rows", return_value=(rows, "offline")):
            (result,) = google.parse_google_results({})
        self.assertEqual(result, {"date": "2026-12-20", "opponent": "Kolibris QUEST",
                                  "ourScore": 7, "opponentScore": 5})

    def test_both_webhooks_for_results(self):
        changed = [{"ourScore": 7, "opponentScore": 5, "opponent": "Kolibris QUEST"}]
        for module in (google, official):
            with self.subTest(module=module.__name__), patch.object(module.requests, "post") as post:
                module.send_discord(["url-a", "url-b"], changed, "Liga")
                self.assertEqual([call.args for call in post.call_args_list], [("url-a",), ("url-b",)])
                first, second = post.call_args_list
                self.assertEqual(first.kwargs["json"], second.kwargs["json"])

    def test_both_webhooks_for_standings(self):
        with patch.object(standings.requests, "post") as post:
            self.assertTrue(standings.send_change(["url-a", "url-b"], "Liga", 4, 3))
            self.assertEqual([call.args for call in post.call_args_list], [("url-a",), ("url-b",)])
            first, second = post.call_args_list
            self.assertEqual(first.kwargs["json"], second.kwargs["json"])


if __name__ == "__main__":
    unittest.main()
