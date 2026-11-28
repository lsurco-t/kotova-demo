# Sick-leave replacement for cleaning shifts

A small web demo for Kotova's pre-task 1: *"Minidemo siivousvuorojen toiminnanohjaukseen"*.
All data is invented. The UI is in Finnish, the code in English.

**Demo:** _link added after deployment_

## The problem

A cleaner calls in sick in the morning. The supervisor has to find a replacement fast,
often by going through spreadsheets and calling people one by one.

This demo helps the **supervisor**. Mark a cleaner as sick and the app:

1. lists the shifts that lost their cleaner,
2. suggests replacements for each shift, ranked, with the reason behind every point,
3. explains why the other cleaners were excluded (sick, overlapping shift, weekly hours),
4. flags a shift red when nobody can take it,
5. reassigns the shift when the supervisor picks someone, and writes it to a log.

## Try it

1. Open the demo link.
2. In **Siivoojat**, click **Merkitse sairaaksi** next to **Matti Virtanen**.
3. Under **Sijaista tarvitaan** you see Matti's two shifts:
   - **Tikkurilan logistiikkakeskus 06:00–10:00** is red. Everyone is busy or would go over
     their weekly hours. Open **Pois suljetut** to see each reason.
   - **Aviapoliksen hotelli 15:00–18:00** has ranked candidates. Aino is the best match
     (has worked there before, knows window cleaning). Mikko and Elina are excluded because
     they would exceed their weekly hours.
4. Click **Valitse** next to Aino. The shift moves to her and the log shows the change.
5. Click **Nollaa demo** to start over.

## Run locally

Requires Python 3.12.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload
```

Open http://localhost:8000. A SQLite file `kotova.db` is created and filled with fake data on first start.

With Docker:

```bash
docker build -t kotova-demo .
docker run --rm -p 8000:8000 kotova-demo
```

Configuration is one environment variable (see `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///kotova.db` | Set to a PostgreSQL URL in production |
| `PORT` | `8000` | Port inside the Docker container |

## How it works

```
app/
  main.py       routes only: read input, call a service, return HTML
  services.py   use cases: load data, call the pure logic, save the result
  ranking.py    pure: who is excluded, scores and reasons
  workflow.py   pure: which shifts a sickness affects, new statuses, log texts
  schedule.py   pure: rows and totals for the today view
  db.py         SQLAlchemy Core tables and queries
  models.py     plain dataclasses shared by all layers
  config.py     every tunable number (weights, limits) in one place
  seed.py       invented cleaners, sites and today's shifts
  templates/    Jinja2 + HTMX
tests/          pytest
```

### Ranking rules

A cleaner is **excluded** if they are sick, already have an overlapping shift, or would go over
their weekly hour limit. Everyone else gets points:

| Rule | Points |
|---|---|
| Has worked at this site before | +3 |
| Has the skill the site needs (e.g. window cleaning) | +3 |
| Lives in the same area as the site | +2 |
| Weekly hours after the shift ≤ 50 % of their limit | +2 |
| Weekly hours after the shift ≤ 80 % of their limit | +1 |

Ties go to the cleaner with fewer hours this week. Each point comes with a short reason shown in the UI,
so the supervisor can see *why* someone is suggested, not just a number.

## Key choices

- **Pure ranking module.** `ranking.py` takes plain data in and returns a result. It has no database
  or web code, so every rule is tested in milliseconds without setup, and the rules are easy to read
  and change. The same exclusion check runs again on the server when a replacement is picked, so a
  stale page cannot assign someone who is no longer eligible.
- **Plan, then save.** `workflow.py` works out what should change (new statuses and a log line) without
  touching the database. `services.py` saves that plan in one transaction, so a sickness or reassignment
  is saved fully or not at all.
- **Statuses are rechecked after every change.** Giving a shift to Aino can leave another open shift
  with no candidates, so all open shifts are re-ranked after each sickness and reassignment.
- **Server-rendered HTML with HTMX.** No frontend build and no separate API. HTMX is used for one thing:
  each open shift loads its candidate list into the page. Everything else is plain forms with a redirect
  after each POST.
- **Seed on startup.** An empty database is filled with fake data on start, so the demo works right
  after deploy with no manual steps. The data is built to show both the normal case and the
  "no candidates" case. **Nollaa demo** reloads it for today.
- **SQLAlchemy Core.** The same queries run on SQLite locally and PostgreSQL in production; only
  `DATABASE_URL` changes.
- **Weekly hours are calculated, not stored.** Hours = earlier this week + today's shifts the cleaner
  will actually work. Nothing to keep in sync when shifts move.
- **Finnish time.** Times use `Europe/Helsinki`, so "today" is correct even when the server runs in UTC.

## Testing

```bash
.venv/bin/pytest -q
.venv/bin/ruff check .
```

62 tests:

- `test_ranking.py`: every exclusion and scoring rule, including edge cases (shifts that only touch
  do not overlap, reaching the hour limit exactly is allowed, 50 % and 80 % boundaries, empty cleaner list),
  plus the two demo scenarios from the seed data.
- `test_workflow.py`: affected shifts, "no candidates" status, rechecking other open shifts after
  a change, server-side eligibility check, log texts.
- `test_schedule.py`, `test_db.py`: view rows and totals, seeding, saving and loading data.
- `test_routes.py`: the full flow through HTTP (mark sick, list candidates, reassign, reset) and error
  cases (unknown ids, invalid input, assigning an excluded cleaner) on a temporary database.

I also ran the Docker image and clicked through the demo flow by hand.

## Unfinished / known limitations

- **No login.** Anyone with the link can use it. A real version needs supervisor accounts.
- **No notifications.** The chosen replacement is not told by SMS or app message.
- **Simple scoring.** Fixed weights, chosen by hand. A real version would tune them with supervisors.
- **No real travel times.** "Same area" is a simple match on area name, not distance or public transport.
- **Late check-in not done.** The optional "not checked in 15 min after start" flag is not built.
- **One day only.** The view shows today; sickness cannot be undone except by resetting the demo.
- **No protection against two supervisors at once.** Two people picking a replacement at the same
  moment are not handled.
