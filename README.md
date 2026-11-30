# Sick-leave replacement for cleaning shifts

A small web app that helps a cleaning company's supervisor replace a cleaner who calls in sick.
All data is invented. The UI is in Finnish, the code in English.

![Matti is marked sick: his shifts turn red and the drawer recommends Aino, with the reason for every point](docs/screenshot.png)

## At a glance

- **Problem:** a cleaner calls in sick early in the morning, and the supervisor has to find a
  replacement fast, usually through spreadsheets and phone calls one by one.
- **Workflow:** mark a cleaner sick → the affected shifts are flagged on a day timeline → each shift
  gets ranked replacements with the reason behind every point → offer the shift, record the answer →
  every change goes to a log.
- **Exception handling:** when nobody can take a shift, it turns red and the app suggests moving it to
  the nearest time someone is free, or cancelling it. Each step has a ready SMS or email to send.
  A refusal, the client saying no to a new time, a missing answer and a replacement who falls sick are
  all handled.
- **Stack:** Python 3.12, FastAPI, Jinja2 + HTMX, SQLAlchemy (SQLite locally, PostgreSQL on Aiven),
  Docker.
- **Quality:** 260 tests (about 99 % line coverage), lint and a Docker build in CI on every push.

## Try it

1. The app opens on today with the real Finnish clock; tabs show this week and next.
2. Click **Merkitse Matti sairaaksi →** (mark Matti sick) in the guide bar. It picks the next day
   where Matti's shifts are all still ahead, so the scenario works at any hour.
3. Matti's shifts turn red (nobody free) or orange (replacements exist). Click **Ratkaise seuraava →**
   (resolve next):
   - **Aviapoliksen hotelli 15:00–18:00:** Aino is recommended. Offer it to her, then record
     **Aino hyväksyi** (accepted) or **Aino kieltäytyi** (declined: the shift reopens without her).
   - **Tikkurilan logistiikkakeskus 06:00–10:00:** nobody is free, so the app suggests moving it to
     08:00 for Pekka. After Pekka's yes, the client must accept the new time too.
4. **Nollaa demo** (reset) in the top bar starts over.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload        # http://localhost:8000
```

Or with Docker: `docker build -t kotova-demo . && docker run --rm -p 8000:8000 kotova-demo`.
A SQLite file is created and filled with fake data on first start; set `DATABASE_URL` for PostgreSQL.

## Ranking rules

A cleaner is **excluded** if they are sick that day, have an overlapping shift, or would go over their
weekly hour limit. Everyone else gets points, each shown in the UI with its reason:

| Rule | Points |
|---|---|
| Has worked at this site before | +3 |
| Has the skill the site needs (e.g. window cleaning) | +3 |
| Lives in the same area as the site | +2 |
| Weekly hours after the shift ≤ 50 % / ≤ 80 % of their limit | +2 / +1 |

Ties go to the cleaner with fewer hours that week.

## Key choices

- **Pure logic, thin routes.** Ranking and workflow decisions are pure functions (data in, result out),
  so every rule is tested in milliseconds. Routes only parse input; every rule is checked again on the
  server before saving.
- **Nothing is confirmed until people say yes.** Picking a replacement only *offers* the shift and
  reserves their time. For a moved shift the cleaner is asked first, then the client, so the company
  never promises a customer a time it has not staffed.
- **The app shows facts, not guesses.** A missing answer is flagged ("Vastaus puuttuu", no answer)
  and stays answerable; nothing is cancelled automatically.
- **Messages go from the supervisor's own phone.** Each draft opens the SMS or mail app with the text
  filled in (`sms:` / `mailto:` links). No messaging API, and nothing a public demo could send.
- **Server-rendered HTML with HTMX.** One deployable, no frontend build, works on a phone.
- **Safe with several tabs or supervisors.** Each form sends the version of the shift it showed, and
  each save checks that nothing else was saved meanwhile, so an outdated page gets a clear message
  instead of a wrong save.

The reasons behind these, the full flow diagram and the rest of the decisions are in
[docs/design.md](docs/design.md).

## Testing

```bash
.venv/bin/pytest -q
.venv/bin/ruff check .
```

The tests cover every ranking rule and its edge cases, every answer in the workflow, the full flow
through HTTP on a fixed test clock, concurrent saves, and a table of odd inputs (negative or huge ids,
extreme dates, bad times) that must never crash. GitHub Actions runs lint, tests and a Docker build on
every push. A file-by-file list is in [docs/design.md](docs/design.md#tests-file-by-file).

## Unfinished

- **No login, no automatic messages:** anyone with the link can use it, and the supervisor sends each
  draft and records the answer by hand.
- **Demo data only:** two weeks of fixed weekday shifts that reload when a new week starts; shifts
  cannot be created or edited, and sick leave is marked one day at a time.
- **Simple model:** hand-picked weights, "same area" instead of real travel times, any time between
  05:00 and 22:00 is assumed to suit the client, and the optional late check-in flag is not built.
- **No mid-shift handover:** if a cleaner falls ill during a shift, it stays assigned to them and the
  supervisor arranges the rest outside the app.
- **Next step:** ask the top 3 cleaners at once whether they are available, then the client, then give
  the shift to the best one who said yes ([details](docs/design.md#next-step-ask-several-cleaners-at-once)).

Smaller known limits are listed at the end of [docs/design.md](docs/design.md#all-known-limitations).
