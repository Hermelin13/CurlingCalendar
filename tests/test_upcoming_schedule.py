"""Offline tests of the live CSC card shape, safe schedule merging and league routing."""
from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import patch, Mock
from bs4 import BeautifulSoup

from scripts import import_upcoming_schedule as u
from scripts import import_official_results as results
from scripts import notify_prematch as bot

PLAYED = 'https://vysledky.curling.cz/match/default/played?seasonId=6&leagueId=372'
UPCOMING = u.url_for(PLAYED, 'upcoming')
FALL = 'https://vysledky.curling.cz/match/default/played?seasonId=6&leagueId=351'
NOW = datetime(2026, 12, 31, 12, 0, tzinfo=u.TZ)
PDF_CFG = {'competition': 'MČR divize'}


def row(opponent='SKN Brno', date='2027-01-09', time='08:30', rink='3', location='Curlingová hala Brno'):
    return {'opponent':opponent,'date':date,'startTime':time,'rink':rink,'location':location,
            'officialResultsUrl':PLAYED,'officialLeague':'4. liga - jaro','upcomingUrl':UPCOMING}


def pdf_event(i='pdf-example', opponent='SKN BRNO', day='2027-01-09', time='8:30', rink='3'):
    return {'id':i,'type':'match','team':'CB Butchers','title':f'CB Butchers vs {opponent}',
            'opponent':opponent,'date':day,'startTime':time,'rink':rink,'location':'Curlingová hala Brno',
            'competition':'MČR divize','description':'Trénink / rozehra CB Butchers: 8:00–8:15 (horní tým v rozpisu).\nZdroj: online PDF ČSC, strana 1.',
            'source':{'type':'pdf','name':'MČR divize 2026/27','url':'https://www.curling.cz/example.pdf'},
            'firstWarmupStartTime':'8:00','warmupStartTime':'8:00','warmupEndTime':'8:15','warmupOrder':'top',
            'attendanceEnabled':True}


def card(names, when, venue):
    return f'<div class="upcoming-game"><div class="row"><div class="col-xl-2 date">{when}</div><div class="col teams">{names}</div><div class="col-xl-3 stadium">{venue}</div></div></div>'


class TestUpcomingSchedule(unittest.TestCase):
    def test_actual_spring_layout_and_league_discovery(self):
        page = BeautifulSoup('''<div class="main"><h1>2026/2027 - MČR mužů – 4. liga - jaro</h1>
         <nav><a href="/match/default/upcoming?leagueId=351&amp;seasonId=6">5. liga - podzim</a>
         <a href="/match/default/upcoming?leagueId=372&amp;seasonId=6">4. liga - jaro</a>
         <a href="https://example.invalid/match/default/upcoming?leagueId=1&amp;seasonId=6">Unrelated</a></nav>
         <div id="snippet--matches">''' + card('CB BUTchers vs. SKN Brno','09.01.2027 08:30','Hala Brno<span>, dráha 3</span>') +
         card('DION VIP vs. CB BUTchers','09.01.2027 15:45','Hala Brno<span>, dráha 1</span>') +
         card('PLC S&amp;K vs. CB BUTchers','10.01.2027 15:45','Hala Brno<span>, dráha 2</span>') +
         card('SKN Brno vs. Bo CO','10.01.2027 15:45','Hala Brno<span>, dráha 3</span>') + '</div><div id="snippet--moreMatches"></div></div>', 'html.parser')
        matches, league = u.read_league(None, UPCOMING, page, u.TEAM)
        self.assertEqual(league,'4. liga - jaro')
        self.assertEqual([x['opponent'] for x in matches],['SKN Brno','DION VIP','PLC S&K'])
        self.assertEqual(matches[0], row())
        self.assertEqual(set(u.league_links(page,UPCOMING)), {UPCOMING,u.url_for(FALL,'upcoming')})

    def test_nette_pagination_same_session(self):
        page = BeautifulSoup('<h1>2026/2027 - MČR mužů – 4. liga - jaro</h1><div id="snippet--matches">'+card('CB BUTchers vs. SKN Brno','09.01.2027 08:30','Hala Brno, dráha 3')+'</div><div id="snippet--moreMatches"><div data-scroll-loader="/match/default/upcoming?offset=20&amp;seasonId=6&amp;leagueId=372&amp;do=loadUpcomingMatches"></div></div>','html.parser')
        session=Mock();session.get.return_value.url=UPCOMING
        session.get.return_value.json.return_value={'snippets':{'snippet--matches':card('DION VIP vs. CB BUTchers','09.01.2027 15:45','Hala Brno, dráha 1'),'snippet--moreMatches':''}}
        matches,_=u.read_league(session,UPCOMING,page,u.TEAM)
        self.assertEqual(len(matches),2)
        self.assertEqual(session.get.call_args.kwargs['headers']['Referer'],UPCOMING)
        self.assertEqual(session.get.call_args.kwargs['headers']['X-Requested-With'],'XMLHttpRequest')
        session.get.return_value.json.return_value={'redirect':UPCOMING}
        with self.assertRaises(ValueError):u.read_league(session,UPCOMING,page,u.TEAM)

    def test_empty_official_page_is_not_deletion(self):
        page=BeautifulSoup('<div class="main"><h1>2026/2027 - MČR mužů – 4. liga - jaro</h1><div>Nenalezeny žádné budoucí zápasy.</div></div>','html.parser')
        self.assertEqual(u.read_league(None,UPCOMING,page,u.TEAM)[0],[])
        current=[pdf_event()]
        self.assertEqual(u.merge_upcoming(current,[],PDF_CFG,NOW),current)
        self.assertEqual(u.merge_pdf_events(current,[],NOW),current)

    def test_reschedule_preserves_id_and_never_reverts_on_failed_fetch(self):
        old=pdf_event(); original=deepcopy(old)
        official=row(date='2027-01-10',time='15:45',rink='2',location='Curlingová hala Roztyly')
        merged=u.merge_upcoming([old],[official],PDF_CFG,NOW)
        self.assertEqual(old,original)
        self.assertEqual(len(merged),1);updated=merged[0]
        self.assertEqual(updated['id'],old['id']);self.assertTrue(updated['attendanceEnabled'])
        self.assertEqual((updated['date'],updated['startTime'],updated['rink'],updated['location']),('2027-01-10','15:45','2','Curlingová hala Roztyly'))
        self.assertFalse(updated['warmupVerified']);self.assertNotIn('warmupStartTime',updated)
        self.assertEqual(u.merge_pdf_events(merged,[old],NOW),merged)
        self.assertEqual(u.merge_upcoming(merged,[official],PDF_CFG,NOW),merged)
        self.assertEqual(u.merge_upcoming(merged,[],PDF_CFG,NOW),merged)
        # After the match has been played, fresh old PDF must not revert it either.
        late=datetime(2027,1,11,12,tzinfo=u.TZ)
        self.assertEqual(u.merge_pdf_events(merged,[old],late),merged)

    def test_lane_change_and_same_time_are_idempotent(self):
        old=pdf_event(); rows=[row(rink='1')]
        first=u.merge_upcoming([old],rows,PDF_CFG,NOW)
        self.assertEqual(first[0]['rink'],'1');self.assertEqual(first[0]['startTime'],'8:30')
        self.assertTrue(first[0]['warmupVerified']);self.assertEqual(first[0]['id'],old['id'])
        self.assertEqual(u.merge_upcoming(u.merge_pdf_events(first,[old],NOW),rows,PDF_CFG,NOW),first)

    def test_spring_new_match_retains_id_when_pdf_arrives(self):
        rows=[row()]; first=u.merge_upcoming([],rows,PDF_CFG,NOW)
        self.assertEqual(len(first),1);self.assertEqual(first[0]['source']['type'],'pdf')
        self.assertFalse(first[0]['warmupVerified'])
        second=u.merge_upcoming(u.merge_pdf_events(first,[pdf_event()],NOW),rows,PDF_CFG,NOW)
        self.assertEqual(len(second),1);self.assertEqual(second[0]['id'],first[0]['id']);self.assertTrue(second[0]['warmupVerified'])
        self.assertEqual(second[0]['pdfScheduleId'],'pdf-example')
        self.assertEqual(u.merge_upcoming(u.merge_pdf_events(second,[pdf_event()],NOW),rows,PDF_CFG,NOW),second)

    def test_ambiguous_repeat_opponent_or_slot_does_not_duplicate(self):
        old=[pdf_event('pdf-a'),pdf_event('pdf-b',day='2027-01-11')]
        self.assertEqual(u.merge_upcoming(old,[row(date='2027-01-10')],PDF_CFG,NOW),old)
        old=[pdf_event('pdf-a'),pdf_event('pdf-other',opponent='DION VIP',day='2027-01-10')]
        self.assertEqual(u.merge_upcoming(old,[row(date='2027-01-10')],PDF_CFG,NOW),old)

    def test_historical_same_opponent_is_never_moved(self):
        old=[pdf_event(day='2026-10-03')];out=u.merge_upcoming(old,[row()],PDF_CFG,NOW)
        self.assertEqual(len(out),2);self.assertEqual(out[0],old[0]);self.assertNotEqual(out[0]['id'],out[1]['id'])

    def test_results_and_botcher_use_event_league(self):
        autumn={**pdf_event('pdf-old',day='2026-10-03'),'officialResultsUrl':FALL}
        spring=u.merge_upcoming([pdf_event()],[row()],PDF_CFG,NOW)[0]
        self.assertEqual(u.event_results_url(spring,FALL),PLAYED)
        self.assertEqual(results.match_event_id({'opponent':'SKN Brno','date':'2027-01-09','startTime':'08:30'},[autumn,spring]),spring['id'])
        self.assertIsNone(results.match_event_id({'opponent':'SKN Brno','date':'2027-01-08','startTime':'08:30'},[autumn,spring]))
        mock_result={'opponent':'SKN Brno','date':'2027-01-09','startTime':'08:30','ourScore':7,'opponentScore':5}
        with patch.object(results.requests,'get'),patch.object(results,'parse_official_page',return_value=[mock_result]):
            payload=results.collect_official_payload([autumn,spring],{'url':FALL,'team':u.TEAM})
        self.assertEqual([(x['eventId'],x['sourceUrl']) for x in payload],[(spring['id'],PLAYED)])
        now=datetime(2027,1,9,7,0,tzinfo=u.TZ)
        due=bot.due_matches([spring],now,FALL,{})
        self.assertEqual(len(due),1);self.assertTrue(due[0].ident.startswith(bot.match_key(spring,PLAYED)))
        self.assertFalse(bot.due_matches([{**spring,'warmupVerified':False}],now,FALL,{}))


if __name__ == '__main__':
    unittest.main()
