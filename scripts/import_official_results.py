#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import unicodedata
from difflib import SequenceMatcher
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup, Tag
from typing import TypedDict

if __package__:
    from .import_upcoming_schedule import event_results_url, time_key, team_key
else:
    from import_upcoming_schedule import event_results_url, time_key, team_key

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "config" / "sources.json"
DATA_FILE = ROOT / "data" / "events.json"

TEAM = "CB Butchers"

DATE_RE = re.compile(
    r"(?P<date>\d{1,2}\.\s*\d{1,2}\.\s*\d{4})"
    r"\s+(?P<time>\d{1,2}:\d{2})"
    r"\s+dráha\s+(?P<rink>[A-Za-z0-9]+)",
    re.I,
)


def compact(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def norm_name(value: str | None) -> str:
    text = compact(value).casefold()
    text = "".join(
        ch for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return compact(text)


def clean_team_label(value: str) -> tuple[str, bool]:
    raw = compact(value)
    # Na vysledky.curling.cz je * u týmu s výhodou posledního kamene.
    has_star = "*" in raw or "★" in raw
    cleaned = re.sub(r"[●○◉•*★☆]+", " ", raw)
    return compact(cleaned), has_star


def parse_float(value: str | None) -> float | None:
    text = compact(value).replace(",", ".")
    if not text or text.upper() == "X":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_score(value: str | None) -> int | None:
    text = compact(value)
    if not re.fullmatch(r"\d{1,2}", text):
        return None
    return int(text)


def nearest_match_context(table: Tag) -> tuple[str, str, str] | None:
    # Datum/čas/dráha jsou na stránce před tabulkou zápasu.
    for node in table.find_all_previous(string=True, limit=250):
        text = compact(str(node))
        if not text or len(text) > 180:
            continue
        match = DATE_RE.search(text)
        if not match:
            continue

        parsed = datetime.strptime(
            re.sub(r"\s+", "", match.group("date")),
            "%d.%m.%Y",
        )
        return (
            parsed.strftime("%Y-%m-%d"),
            match.group("time"),
            match.group("rink"),
        )
    return None


class OfficialTeamRow(TypedDict):
    team: str
    score: int
    lsd1: float | None
    lsd2: float | None
    hasStar: bool


def parse_official_page(html: str, team_name: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    wanted = norm_name(team_name)
    matches: list[dict] = []

    tables: list[Tag] = [t for t in soup.find_all("table") if isinstance(t, Tag)]
    print(f"Oficiální výsledky: nalezeno {len(tables)} HTML tabulek")

    for table in tables:
        rows: list[Tag] = [tr for tr in table.find_all("tr") if isinstance(tr, Tag)]
        if len(rows) < 3:
            continue

        header_index: int | None = None
        headers: list[str] | None = None

        for i, tr in enumerate(rows[:4]):
            values = [
                compact(" ".join(c.stripped_strings)).upper()
                for c in tr.find_all(["th", "td"])
                if isinstance(c, Tag)
            ]
            if "TOTAL" in values and "LSD1" in values and "LSD2" in values:
                header_index = i
                headers = values
                break

        if headers is None or header_index is None:
            continue

        try:
            total_i = headers.index("TOTAL")
            lsd1_i = headers.index("LSD1")
            lsd2_i = headers.index("LSD2")
        except ValueError:
            continue

        team_rows: list[OfficialTeamRow] = []
        for tr in rows[header_index + 1:]:
            cells: list[str] = [
                " ".join(c.stripped_strings)
                for c in tr.find_all(["th", "td"])
                if isinstance(c, Tag)
            ]
            if len(cells) <= max(total_i, lsd1_i, lsd2_i):
                continue

            raw_team = compact(cells[0])
            team, has_star = clean_team_label(raw_team)
            score = parse_score(cells[total_i])
            lsd1 = parse_float(cells[lsd1_i])
            lsd2 = parse_float(cells[lsd2_i])

            if not team or score is None:
                continue

            team_rows.append({
                "team": team,
                "score": score,
                "lsd1": lsd1,
                "lsd2": lsd2,
                "hasStar": has_star,
            })

        if len(team_rows) < 2:
            continue

        our = next((r for r in team_rows if norm_name(r["team"]) == wanted), None)
        if not our:
            continue

        opponent = next((r for r in team_rows if r is not our), None)
        if not opponent:
            continue

        context = nearest_match_context(table)
        if context:
            date_str, start_time, rink = context
        else:
            # Datum/čas nejsou pro spárování nutné. Hlavní klíč je soupeř.
            date_str, start_time, rink = None, None, None
            print(f"INFO: datum/čas u zápasu vs {opponent['team']} nečtu, páruji podle soupeře.")

        # Nejdřív použijeme značku * přímo z výsledkové stránky.
        # Kdyby ji HTML někdy přestalo obsahovat jako text, fallback je součet LSD:
        # nižší součet LSD získává výhodu posledního kamene v prvním endu.
        lsd_advantage: bool | None = None
        if our["hasStar"] and not opponent["hasStar"]:
            lsd_advantage = True
        elif opponent["hasStar"] and not our["hasStar"]:
            lsd_advantage = False
        elif (our["lsd1"] is not None and our["lsd2"] is not None
              and opponent["lsd1"] is not None and opponent["lsd2"] is not None):
            our_lsd = our["lsd1"] + our["lsd2"]
            opp_lsd = opponent["lsd1"] + opponent["lsd2"]
            if our_lsd != opp_lsd:
                lsd_advantage = our_lsd < opp_lsd

        matches.append({
            "date": date_str,
            "startTime": start_time,
            "rink": rink,
            "team": our["team"],
            "opponent": opponent["team"],
            "ourScore": our["score"],
            "opponentScore": opponent["score"],
            "lsdAdvantage": lsd_advantage,
            "ourLsd1": our["lsd1"],
            "ourLsd2": our["lsd2"],
            "opponentLsd1": opponent["lsd1"],
            "opponentLsd2": opponent["lsd2"],
        })

    return matches


def opponent_similarity(a: str | None, b: str | None) -> float:
    a = norm_name(a)
    b = norm_name(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.97
    return SequenceMatcher(None, a, b).ratio()


def match_event_id(result: dict, events: list[dict]) -> str | None:
    """Never apply a result to a different match merely because the opponent is the same."""
    candidates = [e for e in events if e.get("type") == "match" or e.get("opponent")]
    result_date = result.get("date")
    if result_date:
        candidates = [e for e in candidates if e.get("date") == result_date]
    result_time = time_key(result.get("startTime"))
    if result_time and any(time_key(e.get("startTime")) for e in candidates):
        candidates = [e for e in candidates if time_key(e.get("startTime")) == result_time]
    if not candidates:
        return None

    exact = [e for e in candidates if team_key(e.get("opponent")) == team_key(result.get("opponent")) and team_key(e.get("opponent"))]
    if len(exact) == 1:
        return exact[0]["id"]
    if len(exact) > 1:
        return None
    scored = sorted(((opponent_similarity(e.get("opponent"), result.get("opponent")), e) for e in candidates), key=lambda p:p[0], reverse=True)
    best_score, best = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    if best_score >= 0.68 and best_score - second_score >= 0.10:
        return best["id"]
    print(f"VAROVÁNÍ: nejisté párování výsledku {result.get('opponent')!r}; neimportuji.")
    return None


def collect_official_payload(events: list[dict], result_cfg: dict) -> list[dict]:
    """Import all leagues explicitly associated with calendar events (including the old default)."""
    team_name = compact(result_cfg.get("team")) or TEAM
    default_url = compact(result_cfg.get("url"))
    if not default_url:
        raise RuntimeError("V config/sources.json chybí officialResults.url")
    groups: dict[str, list[dict]] = {event_results_url({}, default_url): []}
    for event in events:
        if event.get("source", {}).get("type") != "pdf" or event.get("type") != "match":
            continue
        try:
            groups.setdefault(event_results_url(event, default_url), []).append(event)
        except ValueError:
            print(f"VAROVÁNÍ: neplatný zdroj výsledků události {event.get('id')}; vynechán.")
    payload = []
    ok = 0
    for url, candidates in groups.items():
        if not candidates:
            continue
        try:
            response = requests.get(url, timeout=45, allow_redirects=True, headers={
                "User-Agent": "Mozilla/5.0 (compatible; CB-BUTchers-calendar/1.0; +https://curling.adjcode.dev/)",
                "Accept": "text/html,application/xhtml+xml",
            })
            response.raise_for_status()
            official = parse_official_page(response.text, team_name)
            ok += 1
        except (requests.RequestException, ValueError) as exc:
            print(f"WARN: výsledky ČSC {url} nedostupné: {exc}; ponechávám poslední data.")
            continue
        print(f"Oficiální výsledky {url}: {len(official)} zápasů týmu {team_name}")
        for result in official:
            event_id = match_event_id(result, candidates)
            if not event_id:
                print(f"VAROVÁNÍ: nespárovaný výsledek vs {result['opponent']}")
                continue
            payload.append({"eventId": event_id, **result, "resultSource": "official", "sourceUrl": url})
    if not ok and any(groups.values()):
        raise RuntimeError("Žádný zdroj výsledků ČSC není dostupný.")
    # Conflicting duplicate scorecards are not safe to import.
    unique = {}
    ambiguous = set()
    for item in payload:
        ident = item['eventId']
        if ident in unique and unique[ident] != item:
            ambiguous.add(ident)
        unique[ident] = item
    return [item for ident, item in unique.items() if ident not in ambiguous]


def load_current_results(api_base: str) -> tuple[dict[str, tuple[int, int]], set[str]]:
    """Vrátí aktuální skóre z D1 podle event_id."""
    response = requests.get(
        f"{api_base}/api/events",
        timeout=45,
    )
    response.raise_for_status()

    body = response.json()
    events = body.get("events") if isinstance(body, dict) else None
    if not isinstance(events, list):
        raise RuntimeError("API /api/events vrátilo nečekaný formát.")

    current: dict[str, tuple[int, int]] = {}
    protected: set[str] = set()
    for event in events:
        result = event.get("result") or {}
        if result.get("source") == "manual":
            protected.add(str(event.get("id")))
        if (
            result.get("ourScore") is not None
            and result.get("opponentScore") is not None
        ):
            current[str(event.get("id"))] = (
                int(result["ourScore"]),
                int(result["opponentScore"]),
            )
    return current, protected


def send_discord(webhook_urls: list[str], changed: list[dict], default_competition: str) -> None:
    if not changed:
        return

    webhook_urls = [url for url in dict.fromkeys(webhook_urls) if url]
    if not webhook_urls:
        print("Discord: není nastaven žádný webhook; notifikaci přeskakuji.")
        return

    sent = 0

    for item in changed:
        our_score = int(item["ourScore"])
        opponent_score = int(item["opponentScore"])
        opponent = compact(item.get("opponent")) or "Soupeř"
        competition = compact(item.get("competition")) or default_competition

        if our_score > opponent_score:
            result_line = "✅ **Výhra**"
        elif our_score < opponent_score:
            result_line = "❌ **Prohra**"
        else:
            result_line = "➖ **Remíza**"

        message = "\n".join([
            "🥌 **NOVÝ VÝSLEDEK – CB Butchers**",
            "",
            f"**CB Butchers {our_score} : {opponent_score} {opponent}**",
            "",
            f"🏆 {competition}",
            "",
            result_line,
        ])

        for index, webhook_url in enumerate(webhook_urls, start=1):
            try:
                response = requests.post(
                    webhook_url,
                    json={
                        "content": message,
                        "allowed_mentions": {"parse": []},
                    },
                    timeout=30,
                )
                response.raise_for_status()
                sent += 1
            except Exception as exc:
                # Chyba jednoho serveru nesmí zablokovat druhý webhook ani import výsledků.
                print(
                    "VAROVÁNÍ: Discord webhook "
                    f"#{index} pro {opponent} selhal: {type(exc).__name__}"
                )

    if sent:
        print(f"Discord: odesláno {sent} webhook zpráv o výsledcích.")

def main() -> None:
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    result_cfg = cfg.get("officialResults") or {}

    events = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    payload = collect_official_payload(events, result_cfg)

    print(f"Oficiální výsledky: {len(payload)} zápasů spárováno s D1 událostmi")

    if not payload:
        print("Není co importovat.")
        return

    api_base = compact(os.getenv("API_BASE")).rstrip("/")
    import_token = compact(os.getenv("IMPORT_TOKEN"))
    discord_webhook_urls = [
        compact(os.getenv("DISCORD_WEBHOOK_URL")),
        compact(os.getenv("DISCORD_WEBHOOK_URL_B")),
    ]

    if not api_base or not import_token:
        raise RuntimeError("Chybí API_BASE nebo IMPORT_TOKEN.")

    current_results, protected = load_current_results(api_base)
    payload = [item for item in payload if str(item["eventId"]) not in protected]
    if protected:
        print(f"Ručně chráněné výsledky: {len(protected)}")
    if not payload:
        print("Žádné nechráněné výsledky k importu.")
        return
    changed = []

    for item in payload:
        incoming = (item["ourScore"], item["opponentScore"])
        if current_results.get(item["eventId"]) != incoming:
            matched_event = next(
                (event for event in events if event.get("id") == item["eventId"]),
                {},
            )
            changed.append({
                **item,
                "competition": matched_event.get("competition") or "MČR mužů a žen – divize",
            })

    res = requests.post(
        f"{api_base}/api/import-results",
        headers={
            "Authorization": f"Bearer {import_token}",
            "Content-Type": "application/json",
        },
        json={"results": payload},
        timeout=45,
    )

    if not res.ok:
        raise RuntimeError(
            f"Import výsledků selhal HTTP {res.status_code}: {res.text[:1000]}"
        )

    print("D1 import:", res.text)

    accepted = res.json().get("acceptedEventIds")
    if not isinstance(accepted, list):
        # Při postupném nasazení starší API nemusí vracet seznam zápisů.
        accepted = []
        print("::warning::API dosud nevrací potvrzené zápisy; Discord přeskočen.")
    changed = [item for item in changed if item["eventId"] in accepted]
    if changed:
        send_discord(
            discord_webhook_urls,
            changed,
            "MČR mužů a žen – divize",
        )
    else:
        print("Discord: žádný nový ani změněný výsledek.")


if __name__ == "__main__":
    main()
