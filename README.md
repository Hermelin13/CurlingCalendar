# CB BUTchers - týmový curling kalendář

Jednotná dokumentace projektu `CurlingCalendar`.

Web slouží jako týmový kalendář CB BUTchers: sjednocuje zápasy a tréninky z více zdrojů, řeší docházku, ukládá výsledky a zobrazuje statistiky.

## Co aplikace umí

- měsíční kalendář + seznam nejbližších akcí
- filtry podle zdroje (`excel`, `pdf`, `ical`, `manual`, `training_sheet`, `isport`)
- docházku hráčů (`Ano` / `Možná` / `Ne`) s barevným přehledem
- přihlášení jméno + PIN, změnu PINu, odhlášení
- ruční tréninky (podle oprávnění)
- zadání a smazání výsledku zápasu
- export `.ics` podle aktivních filtrů
- statistiky týmu (`stats.html`) a analýzu soupeřů (`opponents.html`)
- předzápasová upozornění BOTcher na Discordu (kontrola soupisky T−60 a T−30)

## Architektura

- frontend: statický web (`index.html`, `app.js`, `styles.css`, `stats.*`, `advanced-stats.js`)
- API: Cloudflare Worker (`cloudflare/src/index.js`)
- databáze: Cloudflare D1 (`cloudflare/migrations/`)
- automatické importy: GitHub Actions (`.github/workflows/update-calendar.yml`)
- předzápasové upozornění: GitHub Actions (`.github/workflows/notify-prematch.yml`)

Frontend neobsahuje žádné tajné tokeny. Přihlášený uživatel používá session token uložený v `sessionStorage`.

## Hlavní endpointy API

### Veřejné

- `GET /api/health`
- `GET /api/events`
- `GET /api/users`
- `GET /api/stats`
- `GET /api/attendance?eventId=...`
- `GET /api/attendance-summary`

### Přihlášený uživatel

- `POST /api/login`
- `GET /api/me`
- `POST /api/change-pin`
- `PUT /api/attendance`
- `PUT /api/results`
- `DELETE /api/results?eventId=...`
- `POST /api/trainings` (jen s oprávněním)
- `DELETE /api/trainings/:id` (jen s oprávněním)
- `PUT /api/events/cancel`

### Kapitán / servisní operace

- `POST /api/sync`
- `GET /api/sync/status`
- `POST /api/isport-sync`
- `POST /api/import` (Bearer `IMPORT_TOKEN`)
- `POST /api/import-training-calendar` (Bearer `IMPORT_TOKEN`)
- `POST /api/import-results` (Bearer `IMPORT_TOKEN`)
- `POST /api/admin/users` (Bearer `ADMIN_TOKEN`)

## Data a importy

### Zdroje dat

- Excel (`sources/*.xlsx`)
- PDF (`sources/*.pdf`)
- iCal (`ICAL_URL`)
- ruční tréninky z webu
- iSport rezervace (`https://curlingbrno.isportsystem.cz/`)

### Soubory a skripty

- `scripts/build_events.py` skládá události do `data/events.json`
- `scripts/import_google_results.py` importuje ruční/externí výsledky
- `scripts/import_official_results.py` importuje oficiální výsledky + LSD
- `scripts/import_advanced_stats.py` vytváří `data/advanced_stats.json`
- `scripts/notify_standings.py` posílá změny do Discord webhooků
- `scripts/notify_prematch.py` připravuje a odesílá předzápasové kontroly BOTcheru
- `scripts/test_botcher.py` vytváří bezpečné testovací zprávy BOTcheru

### Import workflow

Workflow `update-calendar.yml`:

1. sestaví data událostí,
2. odešle import do Workeru,
3. importuje výsledky a pokročilé statistiky,
4. volitelně commitne změněné `data/*.json`.

`update-training-calendar.yml` je v repozitáři pouze pro ruční kontrolu (tréninky z Excelu jsou dočasně vypnuté).

## BOTcher: předzápasové kontroly na Discordu

Workflow `notify-prematch.yml` kontroluje zápasy každých 5 minut v čase 05:00–20:59 (`Europe/Prague`). Odesílá upozornění jen pro nadcházející, nezrušené vlastní zápasy CB Butchers importované z PDF, které mají ověřitelný čas první rozehry. Běžné tréninky, Brněnský pohár, jiné týmy a zápasy s výsledkem se přeskočí.

- **T−60 – kontrola soupisky:** veřejně viditelná základní čtveřice včetně pořadí a rolí S/VS, vlastní a první rozehra, začátek zápasu, uzávěrka a připomenutí LSD.
- **T−30 – poslední kontrola:** stejný přehled, zbývající čas do uzávěrky a porovnání se sestavou z první kontroly. Připojí také analýzu soupeře z dat stejné ligy a sezóny, pokud jsou dostupná.
- Soupiska se čte pouze z veřejného rozpisu ČSC. Náhradníci ani soupiska soupeře se nevypisují; chybějící veřejné údaje se nepovažují za důkaz, že soupiska nebyla odevzdána.
- Uzávěrka je 15 minut před **první** rozehrou, nikoli před začátkem zápasu. Pokud je Butchers v rozpisu druhý, první rozehra může být o 15 minut dříve než vlastní rozehra.
- Zpráva odkazuje na IS ČSC; odkaz není přímým ani ověřeným odkazem na úpravu konkrétního zápasu. Nominaci a směry rotace pro LSD je nutné ověřit v IS.

GitHub Actions nemá garantované spuštění přesně na minutu. T−60 lze odeslat pouze v okně více než 45 a nejvýše 60 minut před první rozehrou; T−30 mezi více než 15 a nejvýše 30 minutami. Při zpoždění workflow zprávu po uzávěrce neodešle. Stav úspěšně odeslaných upozornění se ukládá do `data/discord_prematch_state.json` a workflow zapisuje tento soubor do výchozí větve (`contents: write`). Případný výpadek po doručení do Discordu, ale před uložením stavu může vzácně způsobit duplicitní zprávu.

### Nastavení Discordu

V GitHub repository secrets nastav:

- `BOTCHER_WEBHOOK_URL` – doporučený webhook vyhrazený pro BOTcher.
- Pokud není nastaven, workflow použije `DISCORD_WEBHOOK_URL`.

Webhook ukládej pouze jako GitHub Actions secret, nikdy do zdrojového kódu ani souboru v repozitáři. Workflow testu může použít `BOTCHER_TEST_WEBHOOK_URL`; pokud není nastaven, při výslovném zapnutí odesílání použije produkční `BOTCHER_WEBHOOK_URL` nebo `DISCORD_WEBHOOK_URL`.

### Testování bez odesílání

GitHub Actions → **BOTcher – TEST upozornění** → **Run workflow** vytvoří náhledy pro scénáře `beze-zmeny`, `zmena-hrace` nebo `soupiska-neviditelna`. Ve výchozím nastavení se nic neposílá. Zaškrtnutí `send_to_discord` odešle dvě jasně označené testovací zprávy; použij pro ně ideálně samostatný `BOTCHER_TEST_WEBHOOK_URL`. Náhledy jsou dostupné v souhrnu běhu a v artefaktu `BOTcher-test-zpravy`.

Lokální testy (Python 3.12 a Node.js 22):

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_*botcher*.py' -v
python -m unittest discover -s tests -p 'test_notify_prematch.py' -v
node tests/advanced-stats.test.js
python scripts/test_botcher.py --scenario beze-zmeny --output-dir botcher-test-output
```

Pro offline náhled produkčního formátu bez webhooku, živého API a změny stavu:

```bash
python scripts/notify_prematch.py --dry-run --events tests/fixtures/prematch-example-events.json --html tests/fixtures/prematch-example.html --now 2026-12-20T07:00:00+01:00
```

Testovací HTML a události jsou ilustrační a nepotvrzují aktuální soupisku ani rozpis. Analýza soupeře není predikce výsledku; při nedostupnosti živých dat může použít označený archiv.

## Pravidla výsledků (důležité)

- ručně zadaný výsledek má přednost před automatickým importem
- import výsledků nesmí přepsat `result_source='manual'`
- při úklidu importovaných událostí se nemažou zápasy chráněné ručním výsledkem
- pokud externí zdroj změní `eventId`, může vzniknout duplicitní historický záznam, který je potřeba zkontrolovat ručně

## Lokální spuštění frontendu

```bash
python -m http.server 8000
```

Pak otevři `http://localhost:8000`.

## Nastavení Cloudflare (základ)

V adresáři `cloudflare/`:

```bash
npm install
npx wrangler login
npx wrangler d1 create cb-butchers-calendar
npm run db:migrate:remote
npx wrangler secret put SESSION_SECRET
npx wrangler secret put PIN_PEPPER
npx wrangler secret put ADMIN_TOKEN
npx wrangler secret put IMPORT_TOKEN
npm run deploy
```

Povinné proměnné / secrets:

- `SESSION_SECRET`
- `PIN_PEPPER`
- `ADMIN_TOKEN`
- `IMPORT_TOKEN`
- `ALLOWED_ORIGINS` (v `cloudflare/wrangler.toml`)

Poznámka: Worker podporuje oba názvy D1 bindingu: `env.DB` i `env.cb_butchers_calendar`.

## Nasazení změn

Pokud se mění i API i frontend, drž pořadí:

1. nasadit Worker (`cloudflare/`)
2. commit + push repozitáře
3. nechat doběhnout GitHub workflows
4. ověřit web (`index.html`, `stats.html`, `opponents.html`) a data v `data/advanced_stats.json`

## Ověření po deployi

- otevři `GET /api/health` a ověř `ok: true`
- v kalendáři ověř načtení událostí a docházky
- ověř přihlášení + změnu PINu testovacího uživatele
- u jednoho zápasu ověř ruční výsledek a následný import
- ve statistikách ověř načtení přehledu i soupeřů

## Bezpečnostní minimum

- nikdy neukládej tajné hodnoty do `app.js`, `config/config.json` ani do repozitáře
- PINy ukládej jen přes API (hash + salt + pepper)
- `ADMIN_TOKEN` a `IMPORT_TOKEN` používej pouze serverově
- v `users.example.json` nenechávej reálné produkční PINy
