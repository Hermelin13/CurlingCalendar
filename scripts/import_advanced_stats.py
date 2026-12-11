#!/usr/bin/env python3
"""Independent, read-only CSC import. Never touches calendar events or Discord."""
from __future__ import annotations
import json, re, unicodedata, math
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from typing import TypedDict, cast
import requests
from bs4 import BeautifulSoup, Tag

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
    matches: list[MatchRecord]


def text(node: Tag) -> str:
    return ' '.join(node.get_text(' ', strip=True).split())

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
            group=result[candidates[0]]
            group.setdefault(index,set()).add(name)
    return ([{i:next(iter(ns)) for i,ns in group.items() if len(ns)==1} for group in result], [sorted(r.values()) for r in rosters])

def parse(html: str, team: str | None, source_url: str) -> list[MatchRecord]:
    soup=BeautifulSoup(html,'html.parser')
    tables: list[tuple[Tag, tuple[Tag, list[str]]]] = [
        (t, h) for t in soup.find_all('table') if isinstance(t, Tag) and (h := header(t)) is not None
    ]
    matches: list[MatchRecord] = []
    wanted = norm(team) if team else None
    for i,(table,(head,labels)) in enumerate(tables):
        idx=[labels.index(k) for k in ('TOTAL','LSD1','LSD2')]
        end_cols=[(j,int(m.group(1))) for j,h in enumerate(labels) if (m:=re.fullmatch(r'(\d{1,2})\.?',h))]
        max_end=max((n for _,n in end_cols),default=0)
        for j,h in enumerate(labels):
            if h in ('EE','E.E.','EXTRA END','EXTRAEND'):
                max_end+=1; end_cols.append((j,max_end))
        end_cols.sort()
        rows: list[TeamRow] = []
        for tr in table.find_all('tr'):
            if tr is head or not isinstance(tr, Tag): continue
            cells: list[Tag] = [c for c in tr.find_all(['td','th'], recursive=False) if isinstance(c, Tag)]
            if len(cells)<=max(idx+[j for j,_ in end_cols]): continue
            vals=[text(c) for c in cells]
            score=integer(vals[idx[0]])
            if score is None: continue
            label=vals[0]; clean=' '.join(re.sub(r'[●○◉•*★☆]+',' ',label).split())
            if not clean: continue
            rows.append({'team': clean, 'star': ('*' in label or '★' in label), 'score': score,
                         'lsd': [distance(vals[k]) for k in idx[1:]], 'ends': [vals[j] for j, _ in end_cols]})
        if len(rows)!=2: continue
        players,rosters=details_between(table,tables[i+1][0] if i+1<len(tables) else None,[r['team'] for r in rows])
        for a in range(2):
            b=1-a; own,opp=rows[a],rows[b]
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
            time=context.group(2).zfill(5); rink=context.group(3)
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

def main():
    cfg=json.loads((ROOT/'config/sources.json').read_text(encoding='utf-8'))['officialResults']
    extra_path=ROOT/'config/advanced-stats-sources.json'
    extra=json.loads(extra_path.read_text(encoding='utf-8')) if extra_path.exists() else {}
    urls=list(dict.fromkeys([cfg['url'],*extra.get('historicalDivisionUrls',[])]))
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
            stored_source = sources.get(url)
            for r in stored_source.get('matches', []) if stored_source is not None else []:
                if 'team' not in r:
                    r['team']=team
                    parts=r['id'].rsplit('|',1)
                    if len(parts)==2: r['id']=parts[0]+'|'+norm(team)+'|'+parts[1]
                previous[r['id']]=r
            # Do not destroy archived results if a source responds with a partial page.
            for r in rows:
                prior=previous.get(r['id'])
                if prior and prior['score']==r['score']:
                    if not r['ends']: r['ends']=prior.get('ends',[])
                    if not r['players']: r['players']=prior.get('players',[])
                    oldthrows={v['direction']:v for v in prior.get('lsd',[])}
                    for v in r['lsd']:
                        oldv = oldthrows.get(v['direction'])
                        if not v['player'] and oldv is not None and oldv.get('cm') == v['cm']:
                            v['player'] = oldv.get('player')
                previous[r['id']]=r
            data=sorted(previous.values(),key=lambda r:(r['date'],r['time'],r['id']))
            sources[url]={'updatedAt':datetime.now(timezone.utc).isoformat(),'matches':data}
            changed=True
            print(f'Analytika: {len(rows)} zápasů, {sum(bool(r["ends"]) for r in rows)} s endy, {sum(bool(v["player"]) for r in rows for v in r["lsd"])} přiřazených LSD')
        except (requests.RequestException,ValueError) as err:
            print(f'WARN: analytika zdroje nedostupná: {err}'); failed.append(url)
    if changed:
        OUT.parent.mkdir(exist_ok=True)
        payload={'schemaVersion':1,'team':'CB Butchers','sources':sources}
        tmp=OUT.with_suffix('.tmp'); tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); tmp.replace(OUT)
    if failed: print('::warning::Některé zdroje analytiky se nepodařilo načíst; poslední známá data zachována.')
    if not sources: raise SystemExit('Analytika zatím nemá žádná ověřená data.')

if __name__=='__main__': main()
