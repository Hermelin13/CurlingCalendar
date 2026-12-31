#!/usr/bin/env python3
"""Independent, read-only CSC import. Never touches calendar events or Discord."""
from __future__ import annotations
import json, re, unicodedata, math
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from typing import NotRequired, TypedDict, cast
import requests
from bs4 import BeautifulSoup, Tag

if __package__:
    from .import_upcoming_schedule import url_for
else:
    from import_upcoming_schedule import url_for

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'advanced_stats.json'
DATE = re.compile(r'(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})\s+(\d{1,2}:\d{2})\s+dráha\s+([\w-]+)', re.I)
DETAIL = re.compile(r'^LSD\s*([12])\s*[●○◉•*★☆]*\s*[-–—:]\s*(.+)$', re.I)
PLAYER = re.compile(r'^\d+\.\s*(.+?)(?:\s*[-–]\s*(?:VS|S))?$', re.I)

class TeamRow(TypedDict):
    team: str
    star: bool
    score: int
    lsd: list[float | None]
    ends: list[str]


# Functional syntax preserves the reserved JSON key "for".
EndRecord = TypedDict('EndRecord', {'end': int, 'for': int, 'against': int, 'hammer': bool | None})


class LsdRecord(TypedDict):
    direction: str
    cm: float
    player: str | None


class MatchRecord(TypedDict):
    id: str
    team: str
    date: str
    time: str
    opponent: str
    score: list[int]
    ends: list[EndRecord]
    lsd: list[LsdRecord]
    players: list[str]


class SourceRecord(TypedDict):
    updatedAt: str
    league: NotRequired[str]
    matches: list[MatchRecord]


def text(node: Tag) -> str:
    return ' '.join(' '.join(node.stripped_strings).split())

def norm(value: str) -> str:
    return ' '.join(re.sub(r'[^a-z0-9]+',' ', ''.join(c for c in unicodedata.normalize('NFKD',value.casefold()) if not unicodedata.combining(c))).split())

def integer(s: str) -> int | None:
    return int(s) if re.fullmatch(r'\d{1,3}',s) else None

def distance(s: str) -> float | None:
    try:
        v = float(s.replace(',', '.'))
        return v if math.isfinite(v) and 0 <= v <= 199.6 else None
    except ValueError:
        return None

def header(table: Tag) -> tuple[Tag, list[str]] | None:
    for tr in table.find_all('tr', limit=4):
        if not isinstance(tr, Tag):
            continue
        labels = [text(c).upper() for c in tr.find_all(['td','th'], recursive=False) if isinstance(c, Tag)]
        if all(x in labels for x in ('TOTAL','LSD1','LSD2')):
            return tr,labels
    return None

def details_between(table: Tag, next_table: Tag | None, teams: list[str]) -> tuple[list[dict[int, str]], list[list[str]]]:
    """Assign throws only using unique team roster membership. Never infer a name from order."""
    rosters: list[dict[str, str]] = [{}, {}]
    names: list[tuple[int, str]] = []
    current: int | None = None
    for node in table.next_elements:
        if node is next_table: break
        if not isinstance(node,Tag) or table in node.parents: continue
        if node.name not in ('h1','h2','h3','h4','h5','h6','li','p','div','td','span','strong','b'): continue
        val=text(node)
        if len(val)>180: continue
        # Avoid duplicated ancestor/child texts, while allowing split inline markup.
        if any(isinstance(c,Tag) and text(c)==val for c in node.children): continue
        if val.lower().startswith('soupiska '):
            target=norm(val[len('soupiska '):]); current=next((i for i,t in enumerate(teams) if norm(t)==target),None)
        elif val.lower().startswith('podrobnosti zápasu'):
            current=None
        elif (m:=DETAIL.fullmatch(val)):
            name=m.group(2).strip(); key=(int(m.group(1)),name)
            if key not in names: names.append(key)
        elif current is not None and (m:=PLAYER.fullmatch(val)):
            rosters[current][norm(m.group(1))]=m.group(1)
    result: list[dict[int, set[str]]] = [{}, {}]
    for index,name in names:
        candidates=[i for i,r in enumerate(rosters) if norm(name) in r]
        if len(candidates)==1:
            (candidate,) = candidates
            result[candidate].setdefault(index, set()).add(name)
    return ([{i:next(iter(ns)) for i,ns in group.items() if len(ns)==1} for group in result], [sorted(r.values()) for r in rosters])

def parse(html: str, team: str | None, source_url: str) -> list[MatchRecord]:
    soup=BeautifulSoup(html,'html.parser')
    tables: list[tuple[Tag, tuple[Tag, list[str]]]] = []
    for table_node in soup.find_all('table'):
        if not isinstance(table_node, Tag):
            continue
        table_header = header(table_node)
        if table_header is not None:
            tables.append((table_node, table_header))
    matches: list[MatchRecord] = []
    wanted = norm(team) if team else None
    for i,(table,(head,labels)) in enumerate(tables):
        total_col = labels.index('TOTAL')
        lsd_cols: tuple[int, int] = (labels.index('LSD1'), labels.index('LSD2'))
        end_cols: list[tuple[int, int]] = [
            (j, int(match.group(1)))
            for j, label in enumerate(labels)
            if (match := re.fullmatch(r'(\d{1,2})\.?', label))
        ]
        max_end=max((n for _,n in end_cols),default=0)
        for j, column_label in enumerate(labels):
            if column_label in ('EE','E.E.','EXTRA END','EXTRAEND'):
                max_end+=1; end_cols.append((j,max_end))
        end_cols.sort()
        rows: list[TeamRow] = []
        for tr in table.find_all('tr'):
            if tr is head or not isinstance(tr, Tag): continue
            cells: list[Tag] = [c for c in tr.find_all(['td','th'], recursive=False) if isinstance(c, Tag)]
            if len(cells) <= max(total_col, *lsd_cols, *(j for j, _ in end_cols)):
                continue
            vals: list[str] = [text(c) for c in cells]
            score = integer(vals[total_col])
            if score is None: continue
            label=vals[0]; clean=' '.join(re.sub(r'[●○◉•*★☆]+',' ',label).split())
            if not clean: continue
            rows.append({'team': clean, 'star': ('*' in label or '★' in label), 'score': score,
                         'lsd': [distance(vals[k]) for k in lsd_cols], 'ends': [vals[j] for j, _ in end_cols]})
        if len(rows)!=2: continue
        next_table: Tag | None = None
        if i + 1 < len(tables):
            next_table, _ = tables[i + 1]
        first, second = rows
        players, rosters = details_between(table, next_table, [first['team'], second['team']])
        for a, (own, opp) in enumerate(((first, second), (second, first))):
            if wanted and norm(own['team'])!=wanted: continue
            context: re.Match[str] | None = None
            for node in table.find_all_previous(string=True,limit=250):
                if (m:=DATE.search(' '.join(str(node).split()))): context=m; break
            if context is None:
                # Some layouts place date and lane in separate elements.
                for node in table.find_all_previous(['div','p','h2','h3','h4','h5','span'],limit=100):
                    if not isinstance(node, Tag): continue
                    val=text(node)
                    if len(val)<140 and (m:=DATE.search(val)): context=m; break
            if context is None:
                print('WARN: zápas bez data/času/dráhy, vynechán:',opp['team']); continue
            date=datetime.strptime(re.sub(r'\s+','',context.group(1)),'%d.%m.%Y').date().isoformat()
            time = context.group(2).zfill(5)
            rink = context.group(3)
            hammer: bool | None = own['star'] if own['star'] != opp['star'] else None
            ends: list[EndRecord] = []
            valid = bool(end_cols); finished = False
            for k,(_,number) in enumerate(end_cols):
                x,y=own['ends'][k],opp['ends'][k]
                if x.upper() in ('','X','-','–') and y.upper() in ('','X','-','–'):
                    finished=True; continue
                p,q=integer(x),integer(y)
                if finished or p is None or q is None or p>8 or q>8 or (p and q):
                    valid=False; break
                ends.append({'end':number,'for':p,'against':q,'hammer':hammer})
                if p: hammer=False
                elif q: hammer=True
            if not valid or not ends or sum(e['for'] for e in ends)!=own['score'] or sum(e['against'] for e in ends)!=opp['score']:
                ends=[]
            lsd: list[LsdRecord] = []
            for j,v in enumerate(own['lsd'],1):
                if v is not None:
                    lsd.append({'direction':'cw' if j==1 else 'ccw','cm':v,'player':players[a].get(j)})
            key='|'.join([source_url,date,time,rink,norm(own['team']),norm(opp['team'])])
            matches.append({'id':key,'team':own['team'],'date':date,'time':time,'opponent':opp['team'],'score':[own['score'],opp['score']],'ends':ends,'lsd':lsd,'players':rosters[a]})
    return matches

def main() -> None:
    cfg=json.loads((ROOT/'config/sources.json').read_text(encoding='utf-8'))['officialResults']
    extra_path=ROOT/'config/advanced-stats-sources.json'
    extra=json.loads(extra_path.read_text(encoding='utf-8')) if extra_path.exists() else {}
    division_sources = {item['url']: item['league'] for item in extra.get('divisionSources', [])}
    # New phases discovered by the calendar (e.g. 4th league – spring) become
    # statistics sources without replacing the historical division archive.
    events_path = ROOT / 'data/events.json'
    if events_path.exists():
        events = json.loads(events_path.read_text(encoding='utf-8'))
        for event in events:
            if event.get('source', {}).get('type') != 'pdf' or not event.get('officialResultsUrl') or not event.get('officialLeague'):
                continue
            try:
                division_sources.setdefault(url_for(event['officialResultsUrl'], 'played'), event['officialLeague'])
            except ValueError:
                print('WARN: neplatný zdroj analytiky u události', event.get('id', '?'))
    urls = list(dict.fromkeys([cfg['url'], *division_sources, *extra.get('historicalDivisionUrls', [])]))
    team=cfg.get('team','CB Butchers')
    old=json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {'sources':{}}
    sources = cast(dict[str, SourceRecord], old.get('sources', {}))
    failed: list[str] = []
    changed = False
    for url in urls:
        parsed=urlparse(url)
        if parsed.scheme!='https' or parsed.hostname!='vysledky.curling.cz' or parsed.path.rstrip('/')!='/match/default/played':
            print('WARN: neplatný zdroj Divize, vynechán'); failed.append(url); continue
        try:
            response=requests.get(url,timeout=(8,35),headers={'User-Agent':'CB Butchers calendar analytics/1.0'})
            response.raise_for_status()
            rows=parse(response.text,None,url)
            if not rows: raise ValueError('Žádný rozpoznaný zápas; původní data zachována')
            if len({r['id'] for r in rows})!=len(rows): raise ValueError('Duplicitní identifikátor zápasu')
            previous: dict[str, MatchRecord] = {}
            # Migrate old single-team IDs without double counting.
            stored_source: SourceRecord | None = sources.get(url)
            stored_matches: list[MatchRecord] = stored_source['matches'] if stored_source is not None and 'matches' in stored_source else []
            # Compare against the original archive, including legacy records.
            # Migration must not mutate the baseline before the comparison.
            for r in deepcopy(stored_matches):
                if 'team' not in r:
                    r['team']=team
                    parts = r['id'].rsplit('|', 1)
                    if len(parts) == 2:
                        prefix, opponent = parts
                        r['id'] = '|'.join((prefix, norm(team), opponent))
                previous[r['id']]=r
            # Do not destroy archived results if a source responds with a partial page.
            for r in rows:
                prior=previous.get(r['id'])
                if prior and prior['score']==r['score']:
                    if not r['ends']: r['ends']=prior.get('ends',[])
                    if not r['players']: r['players']=prior.get('players',[])
                    prior_throws: list[LsdRecord] = prior.get('lsd', [])
                    oldthrows: dict[str, LsdRecord] = {throw['direction']: throw for throw in prior_throws}
                    for throw in r['lsd']:
                        old_throw: LsdRecord | None = oldthrows.get(throw['direction'])
                        if not throw['player'] and old_throw is not None and old_throw.get('cm') == throw['cm']:
                            throw['player'] = old_throw.get('player')
                previous[r['id']]=r
            def match_order(r: MatchRecord) -> tuple[str, str, str]:
                return (r['date'], r['time'], r['id'])

            data = sorted(previous.values(), key=match_order)
            league = division_sources.get(url) or (stored_source or {}).get('league')
            # updatedAt is the last change of data, not the last successful fetch.
            # Compare the merged records and league metadata; a different ordering
            # of identical matches or JSON object keys does not count as a change.
            source_changed = (
                stored_source is None
                or data != sorted(stored_matches, key=match_order)
                or league != stored_source.get('league')
            )
            if source_changed:
                source: SourceRecord = {
                    'updatedAt': datetime.now(timezone.utc).isoformat(),
                    'matches': data,
                }
                if league:
                    source['league'] = league
                sources[url] = source
                changed = True
            status = 'data aktualizována' if source_changed else 'beze změny'
            print(f'Analytika {division_sources.get(url, url)}: {len(rows)//2} zápasů, {len(rows)} týmových záznamů, {sum(bool(r["ends"]) for r in rows)} s endy, {sum(bool(v["player"]) for r in rows for v in r["lsd"])} přiřazených LSD – {status}')
        except (requests.RequestException,ValueError) as err:
            print(f'WARN: analytika zdroje {division_sources.get(url, url)} nedostupná: {err}'); failed.append(url)
    if changed:
        OUT.parent.mkdir(exist_ok=True)
        payload={'schemaVersion':1,'team':'CB Butchers','sources':sources}
        tmp=OUT.with_suffix('.tmp'); tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); tmp.replace(OUT)
        print('Statistiky: změny uloženy do advanced_stats.json.')
    else:
        print('Statistiky: beze změny, advanced_stats.json nepřepsán.')
    if failed: print('::warning::Některé zdroje analytiky se nepodařilo načíst; poslední známá data zachována.')
    if not sources: raise SystemExit('Analytika zatím nemá žádná ověřená data.')

if __name__=='__main__': main()
