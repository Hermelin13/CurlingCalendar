#!/usr/bin/env python3
"""BOTcher: read-only roster reminders and opponent preparation for CB Butchers."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple, TypedDict
from urllib.parse import urlsplit, urlunsplit, parse_qs

from zoneinfo import ZoneInfo

if __package__:
    from .import_upcoming_schedule import event_results_url
else:
    from import_upcoming_schedule import event_results_url

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("Europe/Prague")
TEAM = "CB Butchers"
STATE = ROOT / "data/discord_prematch_state.json"
CONFIG = ROOT / "config/sources.json"
ARCHIVE = ROOT / "data/advanced_stats.json"
IS_URL = "https://is.curling.cz/"
SITE_DEFAULT = "https://curling.adjcode.dev"
API_DEFAULT = "https://curling-api.adjcode.dev"
HEADERS = {"User-Agent": "CB Butchers prematch/1.0", "Cache-Control": "no-cache", "Pragma": "no-cache"}
LEAGUES = {351:"5. liga",352:"2. liga",356:"4. liga",363:"3. liga",366:"Extraliga",367:"1. liga"}

class Roster(TypedDict):
    status: str
    players: list[str]
    reason: str


class DueMatch(NamedTuple):
    event: dict[str, Any]
    first: datetime
    stage: int
    ident: str


class RosterEntry(NamedTuple):
    position: int
    name: str
    role: str


def key(name: object) -> str:
    value = "".join(c for c in unicodedata.normalize("NFKD", str(name or "").casefold()) if not unicodedata.combining(c))
    value = re.sub(r"[^a-z0-9]+", "", value)
    return "ceskoslovenskykvartet" if value == "ceskoslovkvartet" else value

def clean(value: object) -> str:
    return " ".join(str(value or "").split())

def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")

def official_url(played: str, state: str) -> str:
    parsed=urlsplit(played)
    if parsed.scheme!="https" or parsed.hostname!="vysledky.curling.cz" or parsed.path.rstrip("/")!="/match/default/played":
        raise ValueError("Neplatný veřejný zdroj ČSC")
    return urlunsplit((parsed.scheme,parsed.netloc,"/match/default"+("/"+state if state else ""),parsed.query,""))

def event_time(event: dict[str, Any], field: str) -> datetime:
    return datetime.strptime(event["date"]+" "+event[field], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)

def first_training(event: dict[str, Any]) -> datetime:
    """The PDF importer records OUR warmup. If second, first training is 15 min earlier."""
    if event.get("warmupVerified") is False:
        raise ValueError("Čas rozehry není ověřen v aktuálním PDF")
    if event.get("firstWarmupStartTime"):
        return event_time(event,"firstWarmupStartTime")
    own=event_time(event,"warmupStartTime")
    order=event.get("warmupOrder")
    if order == "top": return own
    if order == "bottom": return own-timedelta(minutes=15)
    raise ValueError("Pořadí rozehry není známé")

def get_events():
    base=os.getenv("API_BASE", API_DEFAULT).rstrip("/")
    body=json.loads(fetch(base+"/api/events"))
    if not isinstance(body.get("events"),list):
        raise ValueError("API kalendáře nevrátilo události")
    return body["events"]

def match_key(event, played):
    # Stable across spelling variants and changed rink, separate each date/time/source.
    digest=hashlib.sha256("|".join((str(played),event["date"],event_time(event,"startTime").isoformat(),key(event["opponent"]))).encode()).hexdigest()[:24]
    return event["date"]+"|"+digest

def load_state(path=STATE):
    if not path.exists():return {}
    data=read_json(path)
    if not isinstance(data,dict):raise ValueError("Neplatný stav již odeslaných notifikací")
    return data

def save_state(data, path=STATE):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)

def configured_webhooks() -> list[tuple[str, str]]:
    """One shared destination list for production and test. Do not retain tokens."""
    targets: list[tuple[str, str]] = []
    seen: set[str] = set()
    for slot, env_name in (("A", "DISCORD_WEBHOOK_URL"), ("B", "DISCORD_WEBHOOK_URL_B")):
        url = os.getenv(env_name, "").strip()
        if url and url not in seen:
            targets.append((slot, url))
            seen.add(url)
    return targets


def pending_slots(sent: dict[str, Any], ident: str, slots: tuple[str, ...]) -> list[str]:
    entry = sent.get(ident)
    if entry is None:
        return list(slots)
    if "deliveries" not in entry:
        # Legacy single-webhook state: regard the old destination as A, not B.
        return [slot for slot in slots if slot != "A"]
    return [slot for slot in slots if slot not in entry["deliveries"]]


def previous_roster(sent: dict[str, Any], ident: str, slot: str) -> dict[str, Any] | None:
    entry = sent.get(ident, {})
    if "deliveries" in entry:
        return entry["deliveries"].get(slot, {}).get("roster")
    return entry.get("roster") if slot == "A" else None


def record_delivery(sent: dict[str, Any], ident: str, slot: str, stage: int,
                    event: dict[str, Any], now: datetime, roster: Roster) -> None:
    entry = sent.get(ident)
    if entry is None:
        entry = {"stage": stage, "event": event.get("id"), "deliveries": {}}
        sent[ident] = entry
    elif "deliveries" not in entry:
        old = {key: entry[key] for key in ("sentAt", "roster") if key in entry}
        entry["deliveries"] = {"A": old}
        entry.pop("sentAt", None)
        entry.pop("roster", None)
    entry["deliveries"][slot] = {
        "sentAt": now.isoformat(),
        "roster": {"status": roster["status"], "players": roster.get("players", [])},
    }


def due_matches(events: list[dict[str, Any]], now: datetime, played: str, sent: dict[str, Any], slots: tuple[str, ...] | None = None) -> list[DueMatch]:
    """Send only in the relevant windows. A late check cannot falsely claim 60/30 minutes."""
    due: list[DueMatch] = []
    seen: set[str] = set()
    for event in events:
        if (event.get("type")!="match" or event.get("source",{}).get("type")!="pdf" or
            key(event.get("team"))!=key(TEAM) or event.get("cancelled") or event.get("result") or
            not event.get("opponent") or event.get("date") != now.date().isoformat()):
            continue
        try:
            start=event_time(event,"startTime"); first=first_training(event)
        except (KeyError,ValueError,TypeError):
            print("WARN: zápas nemá ověřený čas první rozehry:",event.get("id","?"),file=sys.stderr)
            continue
        if not (timedelta(0) <= start-first <= timedelta(hours=1)):
            print("WARN: nekonzistentní čas rozehry",event.get("id","?"),file=sys.stderr)
            continue
        minutes=(first-now).total_seconds()/60
        # Do not fire a 60-minute alert inside the 30-minute stage.
        stage=60 if 45 < minutes <= 60 else 30 if 15 < minutes <= 30 else None
        if stage is None:continue
        try:
            event_played = event_results_url(event, played)
        except ValueError:
            print("WARN: neplatná liga zápasu", event.get("id", "?"), file=sys.stderr)
            continue
        ident=match_key(event,event_played)+f"|{stage}"
        already_sent = ident in sent if slots is None else not pending_slots(sent, ident, slots)
        if ident in seen or already_sent:continue
        seen.add(ident)
        due.append(DueMatch(event,first,stage,ident))
    return sorted(due,key=lambda x:x.first)

def parse_roster(page: str, event: dict[str, Any]) -> Roster:
    """Only our team's roster is read. No detail != evidence of non-submission."""
    from bs4 import BeautifulSoup, Tag

    def node_text(node: Tag) -> str:
        return clean(" ".join(node.stripped_strings))

    soup=BeautifulSoup(page,"html.parser")
    snip=soup.select_one("#snippet--matches")
    if snip is None:
        return {"status":"unknown","players":[],"reason":"Web nepoužil očekávaný formát rozpisu."}
    when=event_time(event,"startTime")
    found: list[tuple[Tag, int]] = []
    for g in snip.select(".upcoming-game"):
        d=g.select_one(".date"); t=g.select_one(".teams")
        if not d or not t:continue
        try: dt=datetime.strptime(node_text(d),"%d.%m.%Y %H:%M").replace(tzinfo=TZ)
        except ValueError: continue
        if dt!=when:continue
        teams=re.split(r"\s+vs\.\s+",node_text(t),flags=re.I)
        if len(teams)!=2 or set(map(key,teams))!={key(TEAM),key(event["opponent"])}:continue
        stadium=g.select_one(".stadium")
        lane=re.search(r"dráha\s*(\d+)",node_text(stadium),re.I) if stadium else None
        if event.get("rink") and lane and str(event["rink"])!=lane.group(1):continue
        found.append((g,teams.index(next(t for t in teams if key(t)==key(TEAM)))))
    if len(found)!=1:
        return {"status":"unknown","players":[],"reason":"Utkání nebylo jednoznačně nalezeno ve veřejném rozpisu."}
    (g, idx), = found
    detail=g.select_one(".col_details")
    if not detail:
        return {"status":"hidden","players":[],"reason":"Veřejný web ještě nezobrazuje podrobnosti. Neznamená to, že soupiska v IS chybí."}
    side=detail.select_one(".first-team" if idx==0 else ".second-team")
    header=side.select_one("h4") if side else None
    if side is None or header is None or key(re.sub(r"^Soupiska\s+","",node_text(header),flags=re.I))!=key(TEAM):
        return {"status":"unknown","players":[],"reason":"Detail naší soupisky nelze bezpečně přiřadit."}
    starters=side.select_one("ul.basic")
    if starters is None:
        return {"status":"unknown","players":[],"reason":"Neočekávaná struktura základní sestavy."}
    raw = [value for li in starters.select("li") if (value := node_text(li))]
    entries: list[RosterEntry] = []
    unparsed: list[str] = []
    for player in raw:
        m=re.fullmatch(r"(\d+)\.\s*(.+?)(?:\s*(?:[-–]\s*(S|VS)|\((S|VS)\)))?",player,re.I)
        if not m:
            unparsed.append(player)
            continue
        pos=int(m[1]); role=(m[3] or m[4] or "").upper()
        # The basic UL is the only source; never print reserve positions.
        if pos not in (1,2,3,4):
            continue
        entries.append(RosterEntry(pos,m[2].strip(),role))
    entries.sort(key=lambda e:e.position)
    positions=[e.position for e in entries]; roles=[e.role for e in entries]
    players=[f"{pos}. {name}"+(f" ({role})" if role else "") for pos,name,role in entries]+unparsed
    if not players:
        status,reason="empty","V detailu nejsou veřejně vidět hráči CB Butchers. Zkontrolujte IS."
    elif len(players)==4 and positions==[1,2,3,4] and roles.count("S")==1 and roles.count("VS")==1:
        status,reason="visible","Naše sestava je viditelná."
    else:
        status,reason="partial",f"Veřejně viditelných hráčů: {len(players)}. Zkontrolujte pořadí a role."
    return {"status":status,"players":players,"reason":reason}


def roster_change(roster, previous):
    """Compare only complete public starting lineups; missing data is not a change."""
    if roster.get("status")!="visible":
        return None
    if not previous or previous.get("status")!="visible":
        return ("Porovnání sestavy není dostupné." if not previous else
                "Sestava je nyní viditelná; předchozí stav nebyl úplný.")
    old=previous.get("players",[]); new=roster.get("players",[])
    if len(old)!=4 or len(new)!=4:
        return "Porovnání sestavy není dostupné."
    if old==new:
        return "✅ Sestava beze změny"
    changes=[]
    for before,after in zip(old,new):
        if before!=after:
            changes.append(f"{before} → {after}")
    return "⚠️ **Změna sestavy od první kontroly**\n"+"\n".join(changes)


def fresh_archive(played: str, cached: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Merge fresh official results into the archive for the message only."""
    archive=copy.deepcopy(cached)
    src=archive.setdefault("sources",{}).setdefault(played,{})
    try:
        if __package__:
            from .import_advanced_stats import parse
        else:
            from import_advanced_stats import parse
        # Existing importer supplies same end/LSD schema as the website.
        new=parse(fetch(played),None,played)
        if not new:raise ValueError("Žádné rozeznané výsledky")
        old={r["id"]:r for r in src.get("matches",[]) if r.get("id")}
        for r in new:
            prior=old.get(r["id"])
            if prior and prior.get("score")==r.get("score"):
                # Literal keys keep the existing MatchRecord TypedDict sound.
                if not r["ends"]:
                    r["ends"] = prior.get("ends", [])
                if not r["players"]:
                    r["players"] = prior.get("players", [])
                previous={x.get("direction"):x for x in prior.get("lsd",[])}
                for throw in r.get("lsd",[]):
                    oldthrow=previous.get(throw.get("direction"),{})
                    if not throw.get("player") and throw.get("cm")==oldthrow.get("cm"):throw["player"]=oldthrow.get("player")
            old[r["id"]]=r
        src["matches"]=list(old.values())
        src["updatedAt"]=datetime.now(timezone.utc).isoformat()
        return archive, "Čerstvá veřejná data + archiv"
    except Exception as exc:
        print("WARN: živá statistika ČSC nedostupná:",type(exc).__name__,file=sys.stderr)
        return archive,"Archiv (živé výsledky nedostupné)"

def analyze(event: dict[str, Any], archive: dict[str, Any], played: str, events: list[dict[str, Any]]) -> dict[str, Any]:
    src=archive.get("sources",{}).get(played,{})
    league_ids = parse_qs(urlsplit(played).query).get("leagueId", [])
    league = src.get("league") or LEAGUES.get(int(next(iter(league_ids), "0")), "")
    payload={"date":event["date"],"time":event["startTime"],"opponent":event["opponent"],"league":league,"sourceUrl":played,"data":archive,"events":events}
    result=subprocess.run(["node",str(ROOT/"scripts/prematch_analysis.cjs")],input=json.dumps(payload,ensure_ascii=False),text=True,encoding="utf-8",capture_output=True,check=True,timeout=20)
    return json.loads(result.stdout)

def trunc(text, n=1000):
    text=str(text or "").strip() or "—"
    return text if len(text)<=n else text[:n-1]+"…"

def localized(value: float | None, decimals: int = 1) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value:.{decimals}f}".replace(".", ",")


def end_names(items: list[dict[str, Any]]) -> str:
    values = [f"{e['end']}." for e in items]
    if len(values) <= 2:
        return " a ".join(values)
    *leading, last = values
    return ", ".join(leading) + " a " + last


def qualitative_findings(stats: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """Read numeric data, not translated statistics. No unsubstantiated weaknesses."""
    rates = {r["id"]: r for r in stats.get("rates", [])}
    weaknesses: list[str] = []
    tactics: list[str] = []
    cautions: list[str] = []

    def eligible(key: str) -> dict[str, Any] | None:
        row = rates.get(key)
        if not row or row.get("denominator", 0) < 8:
            return None
        value = row.get("value")
        if value is None or not math.isfinite(value) or not 0 <= value <= 1:
            return None
        return row

    def league_gap(row: dict[str, Any], higher_is_worse: bool = False) -> float | None:
        benchmark = row.get("leagueValue")
        if benchmark is None or row.get("leagueCount", 0) < 16:
            return None
        return row["value"] - benchmark if higher_is_worse else benchmark - row["value"]

    loss = eligible("lossWithHammer")
    if loss:
        gap = league_gap(loss, True)
        if loss["value"] >= 0.5:
            weaknesses.append("Často ztrácejí end, i když mají výhodu posledního kamene.")
            tactics.append("Bez výhody vytvářejte tlak na poslední kámen soupeře a chraňte vlastní bodovací kámen.")
        elif gap is not None and gap >= 0.1:
            weaknesses.append("S posledním kamenem ztrácejí endy častěji než ostatní v lize.")
            tactics.append("Bez výhody vytvářejte tlak na poslední kámen soupeře.")

    ends = stats.get("endHighlights") or {}
    weak = [e for e in ends.get("weak", []) if e["played"] >= 4 and e["diff"] <= -0.5]
    strong = [e for e in ends.get("strong", []) if e["played"] >= 4 and e["diff"] > 0]
    if weak:
        label = end_names(weak)
        weaknesses.append(f"Nejslabší jsou v {label} endu." if len(weak) <= 2 else f"Nejvíce ztrácejí v endech {label}.")
        if any(e["end"] <= 3 for e in weak):
            tactics.insert(0,"Využijte jejich slabší začátky a snažte se vybudovat náskok.")
        else:
            tactics.insert(0,f"Zkuste vystupňovat tlak v jejich slabších endech ({label}).")
    force = eligible("forceOne")
    if force:
        gap = league_gap(force)
        if force["value"] <= 0.25 or (gap is not None and gap >= 0.15):
            weaknesses.append("Když proti nim soupeř skóruje s výhodou, jen zřídka ho omezí na jeden bod." if force["value"] <= 0.25 else "Skórujícího soupeře s výhodou omezují na jediný bod hůře než průměr ligy.")
            tactics.append("S výhodou posledního kamene aktivně budujte dvojku, pokud to stav zápasu dovolí.")

    # Secondary findings are useful when fewer than three primary weaknesses
    # are supported. Avoid overwhelming players with overlapping indicators.
    multi = eligible("multiWithHammer")
    if multi and len(weaknesses) < 3:
        gap = league_gap(multi)
        if multi["value"] <= 0.2 or (gap is not None and gap >= 0.15):
            weaknesses.append("S výhodou posledního kamene obtížně získávají dva a více bodů.")
            tactics.append("Bez výhody se snažte soupeře omezit na jediný bod.")
    steal = eligible("steal")
    if steal and len(weaknesses) < 3:
        gap = league_gap(steal)
        if gap is not None and gap >= 0.15:
            weaknesses.append("Bez výhody posledního kamene získávají body méně často než ostatní v lize.")
            tactics.append("S výhodou si zachovejte bezpečnou cestu k bodování; neriskujte zbytečně.")
    if strong:
        label = end_names(strong)
        cautions.append(f"Nejlépe jim vychází {label} end." if len(strong) == 1 else f"Nejlépe jim vycházejí endy {label}.")
        if any(e["end"] >= 6 for e in strong):
            tactics.append("Při vedení v závěru hrajte bezpečně a upravte riziko podle skóre.")
    if not weaknesses:
        cautions.append("Z dostupných dat nelze spolehlivě určit konkrétní slabiny.")
    if not tactics:
        tactics.append("Volte taktiku podle vývoje zápasu, skóre a výhody posledního kamene.")
    return weaknesses[:3], list(dict.fromkeys(tactics))[:4], cautions


def analysis_fields_for(stats: dict[str, Any] | None) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    if not stats or not stats.get("n") or not stats.get("overview"):
        fields.append({"name": "Analýza soupeře", "value": "Pro soupeře nejsou dostupné ověřené statistiky v této sezóně a lize."})
    else:
        overview = stats["overview"]
        fields.extend([
            {"name": "Bilance zápasů", "value": f"**{overview['wins']} V · {overview['draws']} R · {overview['losses']} P**", "inline": True},
            {"name": "Průměrné skóre", "value": f"**{localized(overview['pointsFor'])} : {localized(overview['pointsAgainst'])}**\nzískané : inkasované", "inline": True},
        ])
        weaknesses,tactics,cautions = qualitative_findings(stats)
        if weaknesses:
            fields.append({"name": "Slabiny soupeře", "value": "\n".join(f"• {item}" for item in weaknesses)})
        else:
            fields.append({"name": "Slabiny soupeře", "value": "Ze vzorku nelze spolehlivě určit konkrétní slabiny."})
        fields.append({"name": "Doporučená taktika", "value": "\n".join(f"• {item}" for item in tactics)})
        # Keep a strong end as a warning, not a second list of the same weaknesses.
        if cautions and (weaknesses or len(cautions) > 1):
            warning = [item for item in cautions if not item.startswith("Z dostupných dat")]
            if warning:
                fields.append({"name": "Na co si dát pozor", "value": "\n".join(f"• {item}" for item in warning)})
        lsd = stats.get("lsdDirections", {})
        cw = lsd.get("cw", {}).get("avg")
        ccw = lsd.get("ccw", {}).get("avg")
        lsd_lines = [
            f"Po směru: **{localized(cw)} cm** ({lsd['cw']['count']} hodů)" if cw is not None else "Po směru: bez dat",
            f"Proti směru: **{localized(ccw)} cm** ({lsd['ccw']['count']} hodů)" if ccw is not None else "Proti směru: bez dat",
        ]
        if cw is not None and ccw is not None:
            delta = abs(cw-ccw)
            if delta < 0.05:
                lsd_lines.append("Průměry jsou téměř shodné.")
            else:
                direction = "Po směru" if cw < ccw else "Proti směru"
                lsd_lines.append(f"{direction} jsou v průměru přesnější o **{localized(delta)} cm**.")
        fields.append({"name": "LSD soupeře", "value": "\n".join(lsd_lines)})
    fields.append({"name": "Podrobné statistiky", "value": f"[Zobrazit kompletní analýzu soupeře]({SITE_DEFAULT}/opponents.html)"})
    return fields


def build_message(event,first,stage,roster,now,stats=None,stats_note="",previous=None):
    until=first-timedelta(minutes=15)
    minutes=max(0,int((first-now).total_seconds()//60))
    status=roster.get("status")
    labels={"visible":"✅ Naše sestava je viditelná","empty":"⚠️ Soupiska není veřejně vyplněná","partial":"⚠️ Sestava je neúplná nebo neověřená","hidden":"⚠️ Soupiska zatím není veřejně vidět","unknown":"⚠️ Soupisku nelze ověřit"}
    color=0x23A559 if stage==60 and status=="visible" else 0xEF4444 if stage==30 and status!="visible" else 0xF0B232
    title="🥌 Kontrola soupisky" if stage==60 else "⚠️ POSLEDNÍ KONTROLA SOUPISKY"
    desc=f"**CB Butchers vs. {event['opponent']}**\n{first:%d.%m.%Y} · {event.get('location') or 'hala neuvedena'}"
    if event.get("rink"):desc+=f" · Dráha {event['rink']}"
    if minutes<stage-1:desc+=f"\nKontrola se zpozdila: {minutes} min před první rozehrou."
    desc+="\n\n"+labels.get(status,"⚠️ Stav neznámý")
    if status!="visible":desc+="\n"+roster.get("reason","")
    change=roster_change(roster,previous) if stage==30 else None
    if change:desc+="\n"+change
    try:own=event_time(event,"warmupStartTime")
    except (ValueError,TypeError,KeyError):own=None
    fields=[
        {"name":"👥 Nastupující sestava","value":trunc("\n".join(roster.get("players",[])) or "Sestavu zatím nelze vypsat.")},
        {"name":"Naše rozehra","value":f"**{own:%H:%M}**" if own else "Neověřeno","inline":True},
        {"name":"Začátek zápasu","value":f"**{event_time(event,'startTime'):%H:%M}**","inline":True},
        {"name":"Uzávěrka soupisky","value":f"**{until:%H:%M}**","inline":True},
    ]
    if own!=first:
        fields.append({"name":"První rozehra (určuje uzávěrku)","value":f"**{first:%H:%M}**"})
    if stage==30:
        remaining=max(0,int((until-now).total_seconds()//60))
        seconds=(until-now).total_seconds()
        time_left=f"{remaining} min" if remaining else ("méně než 1 min" if seconds>0 else "0 min")
        fields.append({"name":"⏳ Čas na úpravu soupisky","value":f"**Zbývá {time_left}!**"})
    fields.extend([
        {"name":"🎯 LSD","value":("Poslední připomenutí: zkontrolujte nominaci hráčů a směry rotace pro LSD v IS." if stage==30 else "Nezapomeňte zkontrolovat nominaci hráčů a směry rotace pro LSD v IS.")},
        {"name":"🔗 Upravit naši soupisku","value":f"[Otevřít IS ČSC]({IS_URL}) · Zápasy → Detail → Soupiska"},
    ])
    embeds=[{"title":title,"description":trunc(desc,2000),"color":color,"fields":fields,
             "footer":{"text":"Veřejná sestava nepotvrzuje odevzdání soupisky ani nominaci LSD."},"timestamp":now.isoformat()}]
    if stage==30:
        analysis_fields = analysis_fields_for(stats)
        analysis_footer = "Taktické náměty, nikoli jistá predikce"
        if stats_note.startswith("Archiv (živé výsledky nedostupné)"):
            analysis_footer = "Archivní výsledky – živá data nedostupná · " + analysis_footer
        embeds.append({"title":f"📊 Analýza soupeře – {event['opponent']}","color":0x5865F2,"fields":analysis_fields,"footer":{"text":analysis_footer}})
    return {"username":"BOTcher","embeds":embeds,"allowed_mentions":{"parse":[]}}


def post(webhook: str, payload: dict[str, Any]) -> None:
    if not webhook:raise ValueError("Chybí DISCORD_WEBHOOK_URL nebo DISCORD_WEBHOOK_URL_B")
    url=urlsplit(webhook)
    if url.scheme!="https" or url.hostname not in {"discord.com","discordapp.com","canary.discord.com","ptb.discord.com"} or not url.path.startswith("/api/webhooks/"):
        raise ValueError("Webhook není platný Discord HTTPS webhook")
    # Never print a webhook URL/token (exception repr may contain either).
    req=urllib.request.Request(webhook,data=json.dumps(payload,ensure_ascii=False).encode(),headers={"Content-Type":"application/json","User-Agent":"CB Butchers BOTcher/1.0"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=20) as response:
            if not (200<=response.status<300):raise RuntimeError("Discord odmítl zprávu")
    except Exception:
        raise RuntimeError("Odeslání Discord webhooku selhalo; stav neposouvám.") from None

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Pouze ověř due, bez čtení soupisek nebo odesílání")
    parser.add_argument("--dry-run",action="store_true",help="Vypiš payload, neposílej zprávu a neměň stav")
    parser.add_argument("--events",type=Path,help="Offline události pouze pro dry-run")
    parser.add_argument("--html",type=Path,help="Offline HTML pouze pro dry-run")
    parser.add_argument("--previous-html",type=Path,help="Předchozí soupiska pro simulaci změn; pouze dry-run")
    parser.add_argument("--now",help="Simulovaný ISO čas pouze pro dry-run")
    args=parser.parse_args()
    if (args.events or args.html or args.now or args.previous_html) and not args.dry_run:parser.error("Simulovaná data vyžadují --dry-run")
    now=datetime.fromisoformat(args.now).astimezone(TZ) if args.now else datetime.now(TZ)
    cfg=read_json(CONFIG)
    played: str = cfg["officialResults"]["url"]
    events=read_json(args.events) if args.events else get_events()
    sent={} if args.dry_run else load_state()
    webhooks = [] if args.dry_run else configured_webhooks()
    slots = None if args.dry_run else tuple(slot for slot, _ in webhooks)
    if not args.dry_run and not webhooks:
        print("WARN: není nastaven DISCORD_WEBHOOK_URL ani DISCORD_WEBHOOK_URL_B.", file=sys.stderr)
    due=due_matches(events,now,played,sent,slots)
    if args.check:
        output=os.getenv("GITHUB_OUTPUT")
        if output:
            with open(output,"a",encoding="utf-8") as f:f.write("due="+("true" if due else "false")+"\n")
        print("due="+("true" if due else "false"))
        return
    if not due:
        print("BOTcher: žádná kontrola v aktuálním okně.")
        return
    pages: dict[str, str | None] = {}
    archives = {}
    failed=False
    for event,first,stage,ident in due:
        event_played = event_results_url(event, played)
        if event_played not in pages:
            try:
                pages[event_played] = args.html.read_text(encoding="utf-8") if args.html else fetch(official_url(event_played,"upcoming"))
            except Exception:
                pages[event_played] = None
        page = pages[event_played]
        roster=parse_roster(page,event) if page else {"status":"unknown","players":[],"reason":"Veřejný web ČSC nebyl dostupný. Zkontroluj IS."}
        stats=None
        stats_note=""
        if stage==30:
            try:
                if event_played not in archives:
                    archive = read_json(ARCHIVE)
                    if args.dry_run:
                        stats_note="Archiv · náhled"
                    else:
                        archive,stats_note=fresh_archive(event_played,archive)
                    if event.get("officialLeague"):
                        archive.setdefault("sources", {}).setdefault(event_played, {})["league"] = event["officialLeague"]
                    archives[event_played]=(archive,stats_note)
                archive,stats_note=archives[event_played]
                stats=analyze(event,archive,event_played,events)
            except Exception as exc:
                print("WARN: analýza nedostupná:",type(exc).__name__,file=sys.stderr)
        actual=now if args.now else datetime.now(TZ)
        if args.dry_run:
            current_due = due_matches([event], actual, played, sent)
            if not any(match.stage == stage for match in current_due):
                continue
            previous = None
            if args.previous_html and stage == 30:
                previous = parse_roster(args.previous_html.read_text(encoding="utf-8"),event)
            payload = build_message(event,first,stage,roster,actual,stats,stats_note,previous=previous)
            print(json.dumps(payload,ensure_ascii=False,indent=2))
            continue
        for slot, webhook in webhooks:
            if slot not in pending_slots(sent, ident, (slot,)):
                continue
            actual = datetime.now(TZ)
            # Check each destination individually, including after a slow POST.
            current_due = due_matches([event], actual, played, sent, (slot,))
            if not any(match.stage == stage for match in current_due):
                print(f"BOTcher: kontrola pro webhook {slot} je mimo platné okno.")
                continue
            previous = previous_roster(sent, match_key(event,event_played)+"|60", slot)
            payload = build_message(event,first,stage,roster,actual,stats,stats_note,previous=previous)
            try:
                post(webhook,payload)
                record_delivery(sent, ident, slot, stage, event, actual, roster)
                save_state(sent)
                print(f"BOTcher: odesláno {stage} min na webhook {slot}, zápas {event.get('id')}.")
            except Exception as exc:
                print(f"WARN: BOTcher webhook {slot}: {type(exc).__name__}",file=sys.stderr)
                failed=True
    if failed:sys.exit(1)

if __name__=="__main__":main()
