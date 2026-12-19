import unittest
import json
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts import notify_prematch as n

ROOT=Path(__file__).resolve().parents[1]

FIX=ROOT/"tests/fixtures"
EVENT=n.read_json(FIX/"prematch-example-events.json")[0]
HTML=(FIX/"prematch-example.html").read_text(encoding="utf-8")
ARCHIVE=n.read_json(FIX/"prematch-example-stats.json")
PLAYED=next(iter(ARCHIVE["sources"]))

def now(clock):
    return datetime.fromisoformat("2026-12-20T"+clock+":00+01:00")

class TestPrematch(unittest.TestCase):
    def due(self, clock, event=EVENT, sent=None):
        return n.due_matches([event],now(clock),PLAYED,sent or {})
    def only_due(self, clock: str) -> n.DueMatch:
        matches = self.due(clock)
        self.assertEqual(len(matches), 1)
        (match,) = matches
        return match

    def test_first_warmup_bottom_and_top(self):
        self.assertEqual(n.first_training(EVENT).strftime("%H:%M"),"08:00")
        self.assertEqual(n.first_training({**EVENT,"warmupOrder":"bottom","warmupStartTime":"08:15"}).strftime("%H:%M"),"08:00")
        self.assertEqual(n.first_training({**EVENT,"warmupOrder":"top","warmupStartTime":"08:00"}).strftime("%H:%M"),"08:00")
        self.assertEqual(n.first_training({**EVENT,"firstWarmupStartTime":"07:55"}).strftime("%H:%M"),"07:55")
    def test_only_two_windows_and_dedupe(self):
        self.assertFalse(self.due("06:59"))
        stage60=self.only_due("07:00")
        self.assertEqual(stage60.stage,60)
        self.assertEqual(self.only_due("07:08").stage,60)
        self.assertFalse(self.due("07:15"))
        self.assertFalse(self.due("07:29"))
        self.assertEqual(self.only_due("07:30").stage,30)
        self.assertEqual(self.only_due("07:44").stage,30)
        self.assertFalse(self.due("07:45"))
        self.assertFalse(self.due("07:00",sent={stage60.ident:{}}))
        self.assertTrue(self.due("07:30",sent={stage60.ident:{}}))
    def test_destination_state_and_legacy_migration(self):
        ident=self.only_due("07:00").ident
        roster=n.parse_roster(HTML,EVENT)
        state={}
        slots=("A","B")
        self.assertEqual(n.pending_slots(state,ident,slots),["A","B"])
        n.record_delivery(state,ident,"A",60,EVENT,now("07:00"),roster)
        self.assertEqual(n.pending_slots(state,ident,slots),["B"])
        self.assertTrue(n.due_matches([EVENT],now("07:05"),PLAYED,state,slots))
        self.assertIsNone(n.previous_roster(state,ident,"B"))
        self.assertEqual(n.previous_roster(state,ident,"A")["players"],roster["players"])
        n.record_delivery(state,ident,"B",60,EVENT,now("07:05"),roster)
        self.assertFalse(n.due_matches([EVENT],now("07:10"),PLAYED,state,slots))
        old={ident:{"stage":60,"roster":{"status":"visible","players":roster["players"]}}}
        self.assertEqual(n.pending_slots(old,ident,slots),["B"])
        n.record_delivery(old,ident,"B",60,EVENT,now("07:05"),roster)
        self.assertEqual(n.pending_slots(old,ident,slots),[])
        self.assertEqual(n.previous_roster(old,ident,"A")["players"],roster["players"])

    def test_duplicate_webhook_is_not_sent_twice(self):
        with patch.dict(os.environ,{"DISCORD_WEBHOOK_URL":"same","DISCORD_WEBHOOK_URL_B":" same "},clear=True):
            self.assertEqual(n.configured_webhooks(),[("A","same")])

    def test_production_partial_failure_retries_only_second(self):
        import contextlib
        import io
        state={}
        env={"DISCORD_WEBHOOK_URL":"url-a","DISCORD_WEBHOOK_URL_B":"url-b"}
        with patch.dict(os.environ,env),patch("sys.argv",["notify_prematch"]),patch.object(n,"get_events",return_value=[EVENT]),patch.object(n,"load_state",return_value=state),patch.object(n,"save_state") as save,patch.object(n,"fetch",return_value=HTML),patch.object(n,"datetime",wraps=datetime) as clock,patch.object(n,"post",side_effect=[None,RuntimeError("fake-secret"),None]) as post,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            clock.now.return_value=now("07:00")
            with self.assertRaises(SystemExit):
                n.main()
            clock.now.return_value=now("07:05")
            n.main()
            clock.now.return_value=now("07:10")
            n.main()
            self.assertEqual([call.args[0] for call in post.call_args_list],["url-a","url-b","url-b"])
            self.assertEqual(save.call_count,2)

    def test_cancelled_other_team_other_competition(self):
        self.assertFalse(self.due("07:00",{**EVENT,"cancelled":True}))
        self.assertFalse(self.due("07:00",{**EVENT,"team":"Not Butchers"}))
        self.assertFalse(self.due("07:00",{**EVENT,"source":{"type":"excel"}}))
        self.assertFalse(self.due("07:00",{**EVENT,"warmupOrder":""}))
    def test_only_own_roster(self):
        r=n.parse_roster(HTML,EVENT)
        self.assertEqual(r["status"],"visible")
        self.assertEqual(len(r["players"]),4)
        self.assertNotIn("Soupeř",str(r))
        self.assertEqual(r["players"],["1. Adam Dalibor Jurčík","2. Dominik Hégr","3. Lukáš Prokeš (VS)","4. Petr Sovadina (S)"])
        self.assertNotIn("Nikolas Ullrich",str(r))
        self.assertNotIn("Vojtěch Šíma",str(r))
        # The public CSC site historically embeds headings inside each UL.
        malformed=HTML.replace('<h6>Základní sestava</h6><ul class="basic">','<ul class="basic"><h6>Základní sestava</h6>')
        self.assertEqual(n.parse_roster(malformed,EVENT),r)
        swapped=HTML.replace("CB BUTchers vs. Kolibris QUEST","Kolibris QUEST vs. CB BUTchers").replace("first-team","TEMP").replace("second-team","first-team").replace("TEMP","second-team")
        self.assertEqual(n.parse_roster(swapped,EVENT),r)
        partial=n.parse_roster(HTML.replace("<li>4. Petr Sovadina - S</li>",""),EVENT)
        self.assertEqual(partial["status"],"partial")
        empty=n.parse_roster(HTML.replace("<li>1. Adam Dalibor Jurčík</li><li>2. Dominik Hégr</li><li>3. Lukáš Prokeš - VS</li><li>4. Petr Sovadina - S</li>",""),EVENT)
        self.assertEqual(empty["status"],"empty")
        hidden=n.parse_roster(HTML.replace("col_details","other-details"),EVENT)
        self.assertEqual(hidden["status"],"hidden")
        self.assertEqual(n.parse_roster("<html></html>",EVENT)["status"],"unknown")
        self.assertEqual(n.parse_roster(HTML,{**EVENT,"opponent":"Další tým"})["status"],"unknown")
    def test_analysis_and_message(self):
        stats=n.analyze(EVENT,ARCHIVE,PLAYED,[EVENT])
        self.assertGreater(stats["n"],0)
        self.assertIn("HF",stats["metrics"])
        roster=n.parse_roster(HTML,EVENT)
        first=n.first_training(EVENT)
        one=n.build_message(EVENT,first,60,roster,now("07:00"),stats)
        two=n.build_message(EVENT,first,30,roster,now("07:30"),stats,previous=roster)
        self.assertEqual(one["username"],"BOTcher")
        self.assertEqual(one["embeds"][0]["title"],"🥌 Kontrola soupisky")
        self.assertEqual(two["embeds"][0]["title"],"⚠️ POSLEDNÍ KONTROLA SOUPISKY")
        self.assertIn("Sestava beze změny",two["embeds"][0]["description"])
        self.assertNotIn("Nikolas Ullrich",str(two))
        self.assertNotIn("Náhradníci",str(two))
        fields={f["name"]:f["value"] for f in two["embeds"][0]["fields"]}
        self.assertEqual(fields["Naše rozehra"],"**08:00**")
        self.assertEqual(fields["Začátek zápasu"],"**08:30**")
        self.assertEqual(fields["Uzávěrka soupisky"],"**07:45**")
        self.assertIn("15 min",fields["⏳ Čas na úpravu soupisky"])
        self.assertEqual(len(one["embeds"]),1)
        self.assertEqual(len(two["embeds"]),2)
        self.assertTrue(any("07:45" in f["value"] for f in one["embeds"][0]["fields"]))
        self.assertTrue(any(n.IS_URL in f["value"] for f in one["embeds"][0]["fields"]))
        self.assertEqual(two["allowed_mentions"],{"parse":[]})
        for embed in two["embeds"]:
            for f in embed["fields"]:self.assertLessEqual(len(f["value"]),1024)
        self.assertLess(sum(len(str(e)) for e in two["embeds"]),6000)
        nodata=n.analyze({**EVENT,"opponent":"Neznámý soupeř"},ARCHIVE,PLAYED,[])
        self.assertEqual(nodata["n"],0)
        self.assertIn("Bez",nodata["form"])
    def test_display_matches_approved_layout(self):
        stats=n.analyze(EVENT,ARCHIVE,PLAYED,[EVENT])
        roster=n.parse_roster(HTML,EVENT)
        payload=n.build_message(EVENT,n.first_training(EVENT),30,roster,now("07:30"),stats,previous=roster)
        fields=payload["embeds"][1]["fields"]
        self.assertEqual(fields[0]["name"],"Bilance zápasů")
        self.assertEqual(fields[0]["value"],"**1 V · 0 R · 5 P**")
        self.assertIs(fields[0]["inline"],True)
        self.assertEqual(fields[1]["value"],"**4,2 : 8,7**\nzískané : inkasované")
        self.assertIs(fields[1]["inline"],True)
        by_name={f["name"]:f["value"] for f in fields}
        weaknesses=by_name["Slabiny soupeře"]
        self.assertEqual(len(weaknesses.splitlines()),3)
        self.assertIn("Často ztrácejí end",weaknesses)
        self.assertIn("Nejslabší jsou v 1. a 3. endu.",weaknesses)
        self.assertIn("jen zřídka ho omezí na jeden bod",weaknesses)
        self.assertIn("Nejlépe jim vychází 7. end.",by_name["Na co si dát pozor"])
        self.assertNotIn("Rozsah dat",by_name)
        self.assertIn("152,4 cm",by_name["LSD soupeře"])
        self.assertIn("141,5 cm",by_name["LSD soupeře"])
        self.assertTrue(by_name["Doporučená taktika"].startswith("• "))
        self.assertNotIn("%",str(fields))
        self.assertNotIn("█",str(fields))
        # Discord aggregate limits are across all embeds, not per embed.
        used=0
        for embed in payload["embeds"]:
            self.assertLessEqual(len(embed["title"]),256)
            self.assertLessEqual(len(embed.get("description","")),4096)
            self.assertLessEqual(len(embed["fields"]),25)
            used+=len(embed["title"])+len(embed.get("description",""))+len(embed.get("footer",{}).get("text",""))
            for field in embed["fields"]:
                self.assertLessEqual(len(field["name"]),256)
                self.assertLessEqual(len(field["value"]),1024)
                used+=len(field["name"])+len(field["value"])
        self.assertLessEqual(used,6000)

    def test_qualitative_findings_do_not_invent_weaknesses(self):
        stats=n.analyze(EVENT,ARCHIVE,PLAYED,[EVENT])
        for rate in stats["rates"]:
            rate.update(value=None,numerator=0,denominator=0)
        stats["endHighlights"]=None
        stats["lsdDirections"]["cw"].update(avg=None,count=0)
        fields={f["name"]:f["value"] for f in n.analysis_fields_for(stats)}
        self.assertIn("nelze spolehlivě určit",fields["Slabiny soupeře"])
        self.assertIn("Po směru: bez dat",fields["LSD soupeře"])
        self.assertNotIn("přesnější",fields["LSD soupeře"])
        self.assertNotIn("%",str(fields))
        # A bad rate in a very small sample must not generate a claim.
        stats["rates"][0].update(value=1,numerator=2,denominator=2)
        weaknesses, _, _ = n.qualitative_findings(stats)
        self.assertFalse(weaknesses)
        # A well-performing opponent is not always described as weak.
        for rate in stats["rates"]:
            rate.update(value=0.1 if rate["id"]=="lossWithHammer" else 0.8,denominator=20,leagueValue=0.5,leagueCount=40)
        weaknesses, _, _ = n.qualitative_findings(stats)
        self.assertFalse(weaknesses)
        fields=n.analysis_fields_for({"n":0})
        self.assertNotIn("%",str(fields))
    def test_changes_and_second_warmup(self):
        old=n.parse_roster(HTML,EVENT)
        changed=n.parse_roster(HTML.replace("2. Dominik Hégr","2. Nikolas Ullrich"),EVENT)
        self.assertIn("2. Dominik Hégr → 2. Nikolas Ullrich",n.roster_change(changed,old))
        reordered=n.parse_roster(HTML.replace("3. Lukáš Prokeš - VS","3. Lukáš Prokeš - S").replace("4. Petr Sovadina - S","4. Petr Sovadina - VS"),EVENT)
        self.assertIn("3. Lukáš Prokeš (VS) → 3. Lukáš Prokeš (S)",n.roster_change(reordered,old))
        self.assertIsNone(n.roster_change({"status":"hidden","players":[]},old))
        self.assertNotIn("beze změny",n.roster_change(old,{"status":"hidden","players":[]}))
        self.assertNotIn("beze změny",n.roster_change(old,None))
        second={**EVENT,"warmupOrder":"bottom","warmupStartTime":"08:15"}
        msg=n.build_message(second,n.first_training(second),30,changed,now("07:35"),previous=old)
        self.assertIn("2. Dominik Hégr → 2. Nikolas Ullrich",msg["embeds"][0]["description"])
        fields={f["name"]:f["value"] for f in msg["embeds"][0]["fields"]}
        self.assertEqual(fields["Naše rozehra"],"**08:15**")
        self.assertEqual(fields["První rozehra (určuje uzávěrku)"],"**08:00**")
        self.assertEqual(fields["Uzávěrka soupisky"],"**07:45**")
        self.assertIn("10 min",fields["⏳ Čas na úpravu soupisky"])
        self.assertIn("25 min před první rozehrou",msg["embeds"][0]["description"])
    def test_archive_merge_preserves_missing_literal_fields(self):
        # Exercise the live-archive path offline: fresh rows may omit detail.
        from copy import deepcopy
        from scripts import import_advanced_stats
        original=deepcopy(ARCHIVE)
        existing=original["sources"][PLAYED]["matches"][0]
        fresh=deepcopy(existing)
        fresh["ends"]=[]
        fresh["players"]=[]
        for throw in fresh["lsd"]:
            throw["player"]=None
        with patch.object(n,"fetch",return_value="fixture"), patch.object(import_advanced_stats,"parse",return_value=[fresh]):
            merged,note=n.fresh_archive(PLAYED,original)
        result=next(row for row in merged["sources"][PLAYED]["matches"] if row["id"]==existing["id"])
        self.assertEqual(result["ends"],existing["ends"])
        self.assertEqual(result["players"],existing["players"])
        self.assertEqual(result["lsd"],existing["lsd"])
        self.assertIn("Čerstvá",note)
        self.assertEqual(original,ARCHIVE)

    def test_http_request_uses_utf8_json(self):
        payload = {"content": "Zkouška soupisky"}
        with patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 204
            n.post("https://discord.com/api/webhooks/example/secret", payload)
            (request,) = urlopen.call_args.args
            self.assertEqual(request.get_method(), "POST")
            self.assertIsInstance(request.data, bytes)
            self.assertEqual(json.loads(request.data), payload)

    def test_http_failure_does_not_log_secret(self):
        with patch("urllib.request.urlopen",side_effect=RuntimeError("secret token")):
            with self.assertRaisesRegex(RuntimeError,"stav neposouvám") as ctx:
                n.post("https://discord.com/api/webhooks/example/secret",{})
            self.assertNotIn("secret",str(ctx.exception))
if __name__=="__main__":unittest.main()
