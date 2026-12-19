#!/usr/bin/env python3
"""Manually test both BOTcher messages without touching any live events or state."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

# Both module execution and the original direct CLI remain supported.
if __package__:
    from . import notify_prematch as n
else:
    import notify_prematch as n

FIX = n.ROOT / "tests/fixtures"
SCENARIOS = ("beze-zmeny", "zmena-hrace", "soupiska-neviditelna")


def make_demo(scenario="beze-zmeny"):
    if scenario not in SCENARIOS:
        raise ValueError("Neznámý testovací scénář")
    events = n.read_json(FIX / "prematch-example-events.json")
    event = events[0]
    html = (FIX / "prematch-example.html").read_text(encoding="utf-8")
    archive = n.read_json(FIX / "prematch-example-stats.json")
    played = next(iter(archive["sources"]))
    previous_html = html
    if scenario == "zmena-hrace":
        # Move a reserve into the starting four; only starters may be printed.
        html = html.replace("2. Dominik Hégr", "2. Nikolas Ullrich")
        html = html.replace("5. Nikolas Ullrich", "5. Dominik Hégr")
    elif scenario == "soupiska-neviditelna":
        html = html.replace("col_details", "test-hidden")
    stats = n.analyze(event, archive, played, events)
    if not stats.get("n") or not stats.get("tactics"):
        raise RuntimeError("Testovací analýzu se nepodařilo sestavit.")
    roster60 = n.parse_roster(previous_html, event)
    if roster60["status"] != "visible":
        raise RuntimeError("Chybná testovací výchozí soupiska.")
    roster30 = n.parse_roster(html, event)
    sent = {}
    payloads = []
    for stage, clock, roster in [(60, "07:00", roster60), (30, "07:30", roster30)]:
        now = datetime.fromisoformat(f"2026-12-20T{clock}:00+01:00").astimezone(n.TZ)
        due = n.due_matches(events, now, played, sent)
        if len(due) != 1:
            raise RuntimeError(f"Chybný výpočet času testu T-{stage}.")
        (match,) = due
        if match.stage != stage:
            raise RuntimeError(f"Chybný výpočet času testu T-{stage}.")
        event_due, first, _, ident = match
        payload = n.build_message(
            event_due, first, stage, roster, now,
            stats if stage == 30 else None,
            "Zmrazená historická data · TEST",
            previous=roster60 if stage == 30 else None,
        )
        # All examples must be unmistakable even when viewed outside GitHub.
        payload["content"] = f"🧪 **TEST BOTcher – simulace T-{stage}** · Scénář: {scenario}. Nejde o aktuální zápas ani ověřenou sestavu."
        for embed in payload["embeds"]:
            embed["title"] = "🧪 TEST – " + embed["title"]
        payloads.append(payload)
        # Entirely in-memory: never call save_state or access the production API.
        sent[ident] = {"stage": stage, "roster": roster}
    return payloads


def run_demo(scenario, send=False, output_dir=None):
    payloads = make_demo(scenario)
    output_dir = Path(output_dir) if output_dir else None
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
    for stage, payload in zip((60, 30), payloads):
        rendered = json.dumps(payload, ensure_ascii=False, indent=2)
        print(rendered)
        if output_dir:
            (output_dir / f"botcher-test-{stage}.json").write_text(rendered + "\n", encoding="utf-8")
    summary=os.getenv("GITHUB_STEP_SUMMARY")
    if summary and not send:
        with open(summary,"a",encoding="utf-8") as file:
            file.write("# BOTcher – testovací náhledy\n\n")
            for payload in payloads:
                file.write(payload["content"]+"\n\n")
                for embed in payload["embeds"]:
                    file.write("## "+embed["title"]+"\n\n")
                    if embed.get("description"):
                        file.write(embed["description"]+"\n\n")
                    for field in embed["fields"]:
                        file.write("**"+field["name"]+"**\n\n"+field["value"]+"\n\n")
                file.write("---\n\n")
    if send:
        webhooks = n.configured_webhooks()
        if not webhooks:
            raise RuntimeError("Pro odeslání testu nastav DISCORD_WEBHOOK_URL a DISCORD_WEBHOOK_URL_B.")
        failed = False
        for stage, payload in zip((60, 30), payloads):
            for slot, url in webhooks:
                try:
                    n.post(url, payload)
                    print(f"TEST T-{stage}: webhook {slot} přijal zprávu.")
                except Exception as exc:
                    failed = True
                    print(f"TEST T-{stage}: webhook {slot} selhal ({type(exc).__name__}).")
        if failed:
            raise RuntimeError("Některé testovací zprávy nebyly doručeny.")
    else:
        print("Pouze náhled: nic nebylo posláno na Discord.")
    return payloads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="beze-zmeny")
    parser.add_argument("--send", action="store_true", help="Výslovně odešle dvě označené testovací zprávy.")
    parser.add_argument("--output-dir", type=Path, help="Uloží oba JSON náhledy.")
    args = parser.parse_args()
    run_demo(args.scenario, args.send, args.output_dir)


if __name__ == "__main__":
    main()
