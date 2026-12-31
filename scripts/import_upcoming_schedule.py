#!/usr/bin/env python3
"""Read the public CSC men's schedule and reconcile it without replacing event IDs.

The 'pdf' source type is the existing calendar category for the MČR (D1, filters,
attendance and BOTcher depend on it). The actual online source is recorded in
source.url and officialResultsUrl. No timestamps or deletions are produced by checks.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime
import hashlib
import re
import unicodedata
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo


HOST = 'vysledky.curling.cz'
TEAM = 'CB Butchers'
TZ = ZoneInfo('Europe/Prague')
HEADERS = {'User-Agent': 'CB-Butchers-calendar/1.0 (public schedule import)', 'Cache-Control': 'no-cache'}
WARMUP_FIELDS = ('firstWarmupStartTime', 'warmupStartTime', 'warmupEndTime', 'warmupOrder')


def clean(s):
    return ' '.join(str(s or '').split())


def team_key(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', clean(s).casefold()) if not unicodedata.combining(c))
    k = re.sub('[^a-z0-9]', '', s)
    return {'ceskoslovkvartet': 'ceskoslovenskykvartet'}.get(k, k)


def scope(url):
    p = urlsplit(url)
    q = parse_qs(p.query)
    season = q.get('seasonId', [])
    league = q.get('leagueId', [])
    if (p.scheme != 'https' or p.hostname != HOST or p.port is not None or p.username or p.password
            or p.path.rstrip('/') not in ('/match/default/played', '/match/default/upcoming')
            or len(season) != 1 or len(league) != 1 or not season[0].isdigit() or not league[0].isdigit()):
        raise ValueError('Neplatný veřejný rozpis ČSC')
    return season[0], league[0]


def url_for(url, state):
    season, league = scope(url)
    return urlunsplit(('https', HOST, '/match/default/' + state, urlencode({'seasonId': season, 'leagueId': league}), ''))


def event_results_url(event, fallback):
    """Use the event's verified league, keeping the previous config for old events."""
    return url_for(event.get('officialResultsUrl') or fallback, 'played')


def node_text(node):
    return clean(' '.join(node.stripped_strings)) if node is not None else ''


def league_info(soup, url):
    title = node_text(soup.find('h1'))
    if 'mcrmuzu' not in team_key(title):
        raise ValueError('Stránka není rozpisem MČR mužů')
    # Header uses "2026/2027 - MČR mužů – 4. liga - jaro".
    m = re.search(r'MČR\s+mužů\s*[-–—]\s*(.+)$', title, re.I)
    if not m:
        raise ValueError('Nepodařilo se rozpoznat ligu ČSC')
    return clean(m.group(1))


def league_links(soup, current):
    """Only the league navigation immediately following the men's competition H1."""
    h1 = soup.find('h1')
    nav = h1.find_next_sibling('nav') if h1 else None
    found = {url_for(current, 'upcoming')}
    for link in nav.select('a[href]') if nav else []:
        try:
            u = urljoin(current, link['href'])
            if (urlsplit(u).path.rstrip('/') == '/match/default/upcoming'
                    and scope(u)[0] == scope(current)[0]):
                found.add(url_for(u, 'upcoming'))
        except (ValueError, KeyError):
            continue
    return sorted(found)


def venue_and_lane(s):
    # The source supplies e.g. "Hala Brno, dráha 3" (the lane is a span).
    m = re.fullmatch(r'(.+?)\s*,?\s*dráha\s*(\d+|[A-Za-z])', clean(s), re.I)
    if not m:
        return None, None
    venue = re.sub(r'^(?:curlingová\s+)?hala\s+', '', m.group(1), flags=re.I).strip(' ,')
    if not venue:
        return None, None
    return 'Curlingová hala ' + venue, m.group(2).upper()


def parse_cards(soup, url, league, team=TEAM):
    """Parse the visible cards, not the roster details. A malformed own card fails safely."""
    rows = []
    for card in soup.select('.upcoming-game'):
        names = re.split(r'\s+vs\.?\s+', node_text(card.select_one('.teams')), flags=re.I)
        if len(names) != 2 or team_key(team) not in [team_key(n) for n in names]:
            continue
        if sum(team_key(n) == team_key(team) for n in names) != 1:
            raise ValueError('Nejednoznačná dvojice týmů ČSC')
        opponent = next(n for n in names if team_key(n) != team_key(team))
        when = datetime.strptime(node_text(card.select_one('.date')), '%d.%m.%Y %H:%M')
        venue, lane = venue_and_lane(node_text(card.select_one('.stadium')))
        if not opponent or not venue or not lane:
            raise ValueError('V rozpisu našeho zápasu chybí soupeř, hala nebo dráha')
        rows.append({'opponent': opponent, 'date': when.date().isoformat(), 'startTime': when.strftime('%H:%M'),
                     'location': venue, 'rink': lane, 'officialResultsUrl': url_for(url, 'played'),
                     'officialLeague': league, 'upcomingUrl': url_for(url, 'upcoming')})
    return rows


def get_page(session, url):
    from bs4 import BeautifulSoup
    response = session.get(url, headers=HEADERS, timeout=(8, 25))
    response.raise_for_status()
    if scope(response.url) != scope(url) or urlsplit(response.url).path.rstrip('/') != '/match/default/upcoming':
        raise ValueError('ČSC přesměroval na jinou ligu či stránku')
    return BeautifulSoup(response.text, 'html.parser')


def read_league(session, url, soup, team):
    from bs4 import BeautifulSoup
    league = league_info(soup, url)
    snippet = soup.select_one('#snippet--matches')
    if snippet is None:
        if 'nenalezeny zadne budouci zapasy' in unicodedata.normalize('NFKD', node_text(soup.select_one('.main') or soup)).encode('ascii', 'ignore').decode().casefold():
            return [], league
        raise ValueError('Neznámá struktura seznamu zápasů ČSC')
    rows = parse_cards(snippet, url, league, team)
    loader = soup.select_one('#snippet--moreMatches [data-scroll-loader]')
    seen = set()
    # Nette AJAX uses the same session cookie + Referer and returns HTML snippets.
    while loader is not None:
        next_url = urljoin(url, loader['data-scroll-loader'])
        q = parse_qs(urlsplit(next_url).query)
        if (scope(next_url) != scope(url) or urlsplit(next_url).path.rstrip('/') != '/match/default/upcoming'
                or q.get('do') != ['loadUpcomingMatches'] or next_url in seen or len(seen) >= 20):
            raise ValueError('Neplatné nebo příliš dlouhé stránkování ČSC')
        seen.add(next_url)
        response = session.get(next_url, headers={**HEADERS, 'X-Requested-With': 'XMLHttpRequest', 'Referer': url}, timeout=(8, 25))
        response.raise_for_status()
        if scope(response.url) != scope(url):
            raise ValueError('Neočekávané přesměrování stránkování ČSC')
        payload = response.json().get('snippets')
        if not isinstance(payload, dict) or not isinstance(payload.get('snippet--matches'), str) or not isinstance(payload.get('snippet--moreMatches'), str):
            raise ValueError('Neúplná odpověď stránkování ČSC')
        rows += parse_cards(BeautifulSoup(payload['snippet--matches'], 'html.parser'), url, league, team)
        loader = BeautifulSoup(payload['snippet--moreMatches'], 'html.parser').select_one('[data-scroll-loader]')
    # Cards may be repeated by a site refresh, but not distinct matches at the same time.
    unique = {tuple(r[k] for k in ('date', 'startTime', 'rink', 'opponent', 'location')): r for r in rows}
    return list(unique.values()), league


def fetch_upcoming(result_config, extra_urls=()):
    """Discover the same season's men's leagues and read every page; no missing page is a deletion."""
    import requests
    seed = url_for(result_config['url'], 'upcoming')
    team = result_config.get('team') or TEAM
    pending = {seed}
    # Previously discovered leagues also remain usable if the navigation is unavailable.
    for u in extra_urls:
        try:
            if scope(u)[0] == scope(seed)[0]:
                pending.add(url_for(u, 'upcoming'))
        except ValueError:
            continue
    visited = set()
    all_rows = []
    failed = []
    with requests.Session() as session:
        while pending:
            url = seed if seed in pending else min(pending)
            pending.remove(url)
            if url in visited:
                continue
            visited.add(url)
            try:
                soup = get_page(session, url)
                league_info(soup, url)  # Do not follow unrelated navigation.
                pending.update(set(league_links(soup, url)) - visited)
                rows, league = read_league(session, url, soup, team)
                print(f'ČSC {league}: {len(rows)} budoucích zápasů {team}')
                all_rows.extend(rows)
            except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
                failed.append(url)
                print(f'WARN: rozpis ČSC {url}: {exc}; existující zápasy ponechány')
    if failed:
        print('::warning::Některé rozpisy ČSC nebyly úplně dostupné; uložené termíny ponechány.')
    return all_rows


def time_key(x):
    try:
        return datetime.strptime(str(x or ''), '%H:%M').strftime('%H:%M')
    except ValueError:
        return ''


def exact_slot(e):
    return e.get('date'), time_key(e.get('startTime'))


def opponent(e):
    return team_key(e.get('opponent'))


def is_future(e, now):
    try:
        when = datetime.strptime(f'{e["date"]} {e["startTime"]}', '%Y-%m-%d %H:%M').replace(tzinfo=TZ)
        return when >= now and not e.get('result') and not e.get('cancelled')
    except (ValueError, KeyError, TypeError):
        return False


def pair_unique(old, new, predicates):
    """One-to-one matching: accept only reciprocal unique pairs in each stage."""
    left, right = set(range(len(old))), set(range(len(new)))
    pairs = {}
    for pred in predicates:
        while True:
            choices = {j: [i for i in sorted(left) if pred(old[i], new[j])] for j in sorted(right)}
            counts = Counter(i for candidates in choices.values() for i in candidates)
            matched = [(j, opts[0]) for j, opts in choices.items() if len(opts) == 1 and counts[opts[0]] == 1]
            if not matched:
                break
            for j, i in matched:
                pairs[j] = i
                left.remove(i)
                right.remove(j)
    return pairs, left, right


def same_opponent(a, b):
    return bool(opponent(a)) and opponent(a) == opponent(b)


def same_division(a, b):
    # When a league is known we do not move an old game into a different competition.
    try:
        return not a.get('officialResultsUrl') or not b.get('officialResultsUrl') or scope(a['officialResultsUrl']) == scope(b['officialResultsUrl'])
    except ValueError:
        return False


def future_pair(a, b, now):
    return same_division(a, b) and same_opponent(a, b) and is_future(a, now) and is_future(b, now)


def with_pdf(previous, fresh):
    """Keep the old ID and authoritative online override, including after match day."""
    if not previous.get('officialSchedule'):
        updated = deepcopy(fresh)
        if previous.get('officialResultsUrl'):
            updated['officialResultsUrl'] = previous['officialResultsUrl']
            updated['officialLeague'] = previous.get('officialLeague')
        updated['id'] = previous['id']
        if fresh['id'] != previous['id'] or previous.get('pdfScheduleId'):
            updated['pdfScheduleId'] = fresh['id']
        return updated
    updated = deepcopy(previous)
    updated['pdfScheduleId'] = fresh['id']
    # Only use explicit PDF warmup when its date and start agree with the online match.
    if exact_slot(fresh) == exact_slot(previous) and fresh.get('warmupStartTime'):
        for k in WARMUP_FIELDS:
            if k in fresh:
                updated[k] = fresh[k]
        updated['warmupVerified'] = True
        if updated.get('source', {}).get('name') == 'ČSC – Budoucí zápasy':
            updated['description'] = official_description(updated, fresh.get('description'))
        else:
            updated['description'] = fresh.get('description')
    return updated


def merge_pdf_events(existing, fresh, now):
    """Read the PDF as the baseline, without deleting previously known team matches."""
    # If a download failed, the caller provides no fresh rows rather than a false empty PDF.
    old = deepcopy(existing)
    pairs, left, right = pair_unique(old, fresh, [
        lambda a,b: b['id'] in {a.get('id'), a.get('pdfScheduleId')},
        lambda a,b: same_opponent(a,b) and exact_slot(a)==exact_slot(b),
        lambda a,b: future_pair(a,b,now) and a.get('date')==b.get('date'),
        lambda a,b: future_pair(a,b,now),
    ])
    for j,i in pairs.items():
        old[i] = with_pdf(old[i], fresh[j])
    for j in sorted(right):
        e = fresh[j]
        if any(future_pair(old[i],e,now) for i in left) or any(exact_slot(i)==exact_slot(e) for i in old):
            print(f'WARN: nejednoznačný PDF zápas {e.get("opponent")} {e.get("date")}; ponechán stávající kalendář')
            continue
        old.append(deepcopy(e))
    return old


def official_description(event, pdf_description=None):
    text = ''
    if pdf_description:
        # Preserve the specific PDF warmup information, not its source line.
        text = '\n'.join(line for line in pdf_description.splitlines() if not line.startswith('Zdroj:')).strip()
    if not text:
        if event.get('warmupStartTime') and event.get('warmupEndTime'):
            text = f'Trénink / rozehra CB Butchers: {event["warmupStartTime"]}–{event["warmupEndTime"]} (podle PDF).'
        else:
            text = 'Čas rozehry zatím není ověřen v PDF; zkontrolujte oficiální rozpis.'
    return text + '\nZdroj: ČSC – Budoucí zápasy (' + event['officialLeague'] + ').'


def new_event(row, pdf_cfg, team):
    # The date/time are used only when the ID is first assigned; later moves retain it.
    raw = '|'.join((row['officialResultsUrl'], opponent(row), row['date'], row['startTime'], row['rink']))
    return {
        'id': 'csc-' + hashlib.sha1(raw.encode()).hexdigest()[:12],
        'type': 'match', 'team': team, 'title': f'{team} vs {row["opponent"]}',
        'opponent': row['opponent'], 'date': row['date'], 'startTime': row['startTime'],
        'endTime': None, 'allDay': False, 'location': row['location'], 'rink': row['rink'],
        'competition': pdf_cfg.get('competition', 'MČR divize'), 'description': '',
        'source': {'type': 'pdf', 'name': 'ČSC – Budoucí zápasy', 'url': row['upcomingUrl']},
        'editable': False, 'attendanceEnabled': True,
    }


def with_upcoming(event, row):
    updated = deepcopy(event)
    # Canonical comparisons avoid commits solely for case, spacing, or 8:30 vs 08:30.
    changes = []
    if event.get('date') != row['date']:
        updated['date'] = row['date']; changes.append('datum')
    if time_key(event.get('startTime')) != time_key(row['startTime']):
        updated['startTime'] = row['startTime']; changes.append('čas')
    if str(event.get('rink') or '').upper() != row['rink']:
        updated['rink'] = row['rink']; changes.append('dráha')
    if team_key(event.get('location')) != team_key(row['location']):
        updated['location'] = row['location']; changes.append('hala')
    # The date/time move invalidates a PDF warmup. Don't invent another verified time.
    if 'datum' in changes or 'čas' in changes:
        for k in WARMUP_FIELDS:
            updated.pop(k, None)
        updated['warmupVerified'] = False
    if not event.get('officialSchedule') or changes:
        if event.get('source',{}).get('type')=='pdf' and event['id'].startswith('pdf-') and not event.get('pdfScheduleId'):
            updated['pdfScheduleId'] = event['id']
        updated['officialSchedule'] = True
        updated['officialResultsUrl'] = row['officialResultsUrl']
        updated['officialLeague'] = row['officialLeague']
        if ('datum' not in changes and 'čas' not in changes and updated.get('warmupStartTime')
                and updated.get('warmupOrder') in {'top', 'bottom'} and event.get('warmupVerified') is not False):
            updated['warmupVerified'] = True
        if changes or event['id'].startswith('csc-'):
            updated['source'] = {'type':'pdf','name':'ČSC – Budoucí zápasy','url':row['upcomingUrl']}
            pdf_description = event.get('description') if updated.get('warmupVerified') else None
            updated['description'] = official_description(updated, pdf_description)
        if changes:
            print(f'ČSC: {event.get("opponent")} – změna {", ".join(changes)}, zachováno ID {event["id"]}')
    return updated


def merge_upcoming(existing, rows, pdf_cfg, now, team=TEAM):
    """Update only clearly identified future matches; no deletes on absence/HTTP errors."""
    old = deepcopy(existing)
    rows = [r for r in rows if is_future(r, now)]
    # A team cannot play two matches in the same slot. Reject conflicting source rows.
    slots = Counter(exact_slot(r) for r in rows)
    if any(n > 1 for n in slots.values()):
        print('WARN: ČSC uvádí více našich zápasů ve stejném termínu; konflikty vynechány')
    rows = [r for r in rows if slots[exact_slot(r)] == 1]
    pairs, left, right = pair_unique(old, rows, [
        lambda a,b: same_division(a,b) and same_opponent(a,b) and exact_slot(a)==exact_slot(b) and is_future(a, now),
        lambda a,b: future_pair(a,b,now) and a.get('date')==b.get('date'),
        lambda a,b: future_pair(a,b,now),
    ])
    # Moving into an occupied, non-moving calendar slot is ambiguous.
    # Iterate until every accepted transfer has a free destination.
    blocked = True
    while blocked:
        blocked = False
        targets = {i: exact_slot(rows[j]) for j, i in pairs.items()}
        for j, i in list(pairs.items()):
            dest = exact_slot(rows[j])
            if any(k != i and exact_slot(e) == dest and targets.get(k, dest) == dest
                   for k, e in enumerate(old)):
                print(f'WARN: změna termínu {rows[j]["opponent"]} koliduje s jiným zápasem; neprovedena')
                del pairs[j]
                left.add(i)
                # Do not recreate the same match as a new event.
                blocked = True
    for j,i in pairs.items():
        old[i] = with_upcoming(old[i], rows[j])
    for j in sorted(right):
        row = rows[j]
        if any(future_pair(old[i],row,now) for i in left) or any(exact_slot(e)==exact_slot(row) for e in old):
            print(f'WARN: nejednoznačný zápas ČSC {row["opponent"]} {row["date"]}; stávající kalendář ponechán')
            continue
        event = with_upcoming(new_event(row,pdf_cfg,team), row)
        event['warmupVerified'] = False
        old.append(event)
        print(f'ČSC: nový zápas {row["date"]} {row["startTime"]} vs {row["opponent"]}')
    return old
