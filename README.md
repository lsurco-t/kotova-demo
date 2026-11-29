# Sick-leave replacement for cleaning shifts

A small web demo for Kotova's pre-task 1: *"Minidemo siivousvuorojen toiminnanohjaukseen"*.
All data is invented. The UI is in Finnish, the code in English.

**Demo:** the link is sent with the application (no login needed; **Nollaa demo** resets the data).

## The problem

A cleaner calls in sick in the morning. The supervisor has to find a replacement fast,
often by going through spreadsheets and calling people one by one.

This demo helps the **supervisor**. Mark a cleaner as sick and the app:

1. lists the shifts that lost their cleaner,
2. suggests replacements for each shift, ranked, with the reason behind every point,
3. explains why the other cleaners were excluded (sick, overlapping shift, weekly hours),
4. when nobody can take a shift, flags it red and offers to **move it** to the nearest earlier or later
   time when someone is free, or to **cancel it**,
5. offers the shift to the chosen replacement and records their answer; a moved shift also needs the
   **client's** answer. Each step comes with a ready-made message to send, and every change goes to a log.

Nothing is confirmed until the people affected say yes:

```
open ──offer──► waiting for cleaner ──yes──► confirmed
                     │   (moved shift) └─yes──► waiting for client ──yes──► confirmed (new time)
                     no                                │
                     ▼                                 ├─ wants the original time ──► open again
               open again, that cleaner                └─ does not want the service ──► cancelled
               is not suggested again
```

## Try it

1. Open the demo link.
2. The page shows today as a timeline: one row per cleaner, each shift as a bar. Click
   **Merkitse Matti sairaaksi →** in the guide bar. The blue bar below always shows the latest change
   (click **Loki** for the full log).
3. Matti's row turns red and his shifts turn red (nobody free) or orange (replacements exist), right
   where they are. Click **Ratkaise seuraava →** or a bar to open it in a drawer on the right:
   - **Aviapoliksen hotelli 15:00–18:00**: Aino is recommended (has worked there, knows window
     cleaning). Hover a tag for the full reason; **Pois suljetut** shows that Mikko and Elina would
     exceed their weekly hours. Click **Tarjoa vuoro: Aino Korhonen**. The bar moves to Aino's row as a
     dashed "waiting" bar and the drawer shows an SMS to send her (on a phone, **Avaa tekstiviesti** opens
     the SMS app with the text filled in). Click **Aino hyväksyi**, or try
     **Aino kieltäytyi**: the shift reopens and Aino is no longer suggested for it.
   - **Tikkurilan logistiikkakeskus 06:00–10:00**: nobody can take it at 06:00. The recommended fix is to
     move it to 08:00 for Pekka. Click **Tarjoa siirto: Pekka Heikkinen**, then **Pekka hyväksyi**. Now the
     client must agree: the drawer shows an email for the client (**Avaa sähköposti** opens your mail app;
     the address is a fake `example.com` one) and three answers (accept, keep the
     original time, cancel the service).
4. When every shift is confirmed or cancelled, the guide shows step 3. Click any cleaner's name to see
   their day or mark them sick. **Nollaa demo** in the top bar starts over.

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

## Deployment

The demo runs on **Aiven**: the app on Aiven Runtime, built from this repository's `Dockerfile`, and the
data in Aiven for PostgreSQL. Runtime passes the database address to the app as `DATABASE_URL`; nothing
secret is stored in the repository. GitHub Actions runs lint, tests and a Docker build on every push;
a new version goes live with a redeploy in the Aiven console.

## How it works

```
app/
  main.py       routes only: read input, call a service, return HTML
  services.py   use cases: load data, call the pure logic, save the result
  ranking.py    pure: who is excluded, scores and reasons
  workflow.py   pure: which shifts a sickness affects, new statuses, log texts
  escalation.py pure: other times when someone is free, message drafts
  contact.py    pure: sms: and mailto: links that open a draft in the phone's own app
  schedule.py   pure: rows and totals for the today view
  timeline.py   pure: bar positions (% of the day) and stacking for the timeline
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
- **When nobody is free, move the shift or cancel it.** A flag alone leaves the supervisor stuck.
  The app tries the same shift at every 30-minute step between 05:00 and 22:00, runs the normal
  ranking for each, and shows the 3 nearest times, each with a different cleaner. Brute force is
  fine here: about 35 rankings, which is instant, and easy to verify. Moving or cancelling usually
  needs the client's OK, so each option comes with a message draft. The app does not send it
  (the brief rules out real systems), so the supervisor copies it.
- **A day timeline, like shift-planning tools.** One row per cleaner, shifts as bars. A sick cleaner's
  shifts stay in their row, flagged red or orange, and move to the new cleaner's row once resolved, so
  each shift appears once and you can see whose it was. (Large tools add a separate "open shifts" row,
  which helps with 50+ cleaners; with 10 it only duplicated bars.) The timeline shows *why* the ranking
  says what it says: you can see who is busy when, and where a moved shift fits. Details open in a drawer over the timeline (`/?shift=ID`,
  `/?cleaner=ID`), so the page never changes shape, and each drawer leads with one recommended action.
  Bar positions are percentages from a pure function, so the layout is plain CSS and easy to test.
- **Nothing is confirmed until the people affected say yes.** Picking a replacement only *offers* the
  shift; their time is reserved meanwhile, so nobody double-books them. A "no" puts the shift back to
  open at its original time, and a cleaner who declined is not suggested again. Each answer is a pure
  `plan_*` function in `workflow.py` with its own test.
- **Messages go from the supervisor's own phone, not from the server.** Offers to cleaners are SMS
  (that is how shift changes usually go), messages to clients are email. Each draft has a button
  that opens the phone's SMS app or the mail app with the text filled in (`sms:` / `mailto:` links),
  plus copy. No SMS service, API key or cost, nothing a public demo link could be abused to send, and
  the cleaner gets the message from a number they know. The supervisor records the answer with one
  click. Plugging in an SMS or email API later would only change `contact.py`.
- **Works on a phone.** A supervisor handling a sick call at 6 am is often on their phone. On narrow
  screens the names stay pinned while the day scrolls sideways, the timeline opens at the first shift
  that needs action, the drawer fills the screen and buttons are at least ~40 px high. Same HTML,
  only CSS media queries.
- **Server-rendered HTML with HTMX instead of a single-page app.** One deployable, no frontend build,
  and all logic stays in Python where it is tested. HTMX makes timeline links open and close the drawer
  without reloading the page. Actions (choose, move, cancel, mark sick) are plain forms with a
  redirect, so the log, totals and guide always update. If the tool grew (drag-and-drop planning, live
  updates for many supervisors), I would add a JSON API and a React front end on top of the same
  `services.py` layer.
- **Seed on startup.** An empty database is filled with fake data on start, so the demo works right
  after deploy with no manual steps. The data is built to show both the normal case and the
  "no candidates" case. **Nollaa demo** reloads it for today.
- **SQLAlchemy Core.** The same queries run on SQLite locally and PostgreSQL in production; only
  `DATABASE_URL` changes.
- **Weekly hours are calculated, not stored.** Hours = earlier this week + today's shifts the cleaner
  will actually work. Nothing to keep in sync when shifts move.
- **Finnish time.** Times use `Europe/Helsinki`, so "today" is correct even when the server runs in UTC.
- **A fixed demo clock.** Suggested new times must start at least an hour after "now" (time to get
  there), never in the past. With the real clock the demo would be useless in the evening, when every
  shift is over, so the demo always plans as if it were 05:30, when the sick call comes in (shown in
  the top bar). `DEMO_TIME = None` in `config.py` switches to the real clock. The log keeps real times.
- **Safe with several tabs or supervisors.** Two checks stop an action from being saved on outdated
  data, and both give a clear Finnish message instead of a wrong save:
  - *Outdated page:* every shift has a `version` that goes up on each change, and each form sends the
    version it showed. Example: tab 1 still shows Aino's offer, but in tab 2 Aino declined and the
    shift went to Hanna. Tab 1's "Aino hyväksyi" is rejected instead of being saved as Hanna's yes.
  - *Two saves at the same moment:* each action reads a revision number before reading data, and the
    save transaction only goes through if the revision is unchanged
    (`UPDATE app_state SET revision = revision + 1 WHERE revision = :seen`). This also covers two
    supervisors offering two overlapping shifts to the same cleaner at once. It is optimistic locking:
    no locks are held while the page is open.

## Testing

```bash
.venv/bin/pytest -q
.venv/bin/ruff check .
```

160 tests:

- `test_ranking.py`: every exclusion and scoring rule, including edge cases (shifts that only touch
  do not overlap, reaching the hour limit exactly is allowed, 50 % and 80 % boundaries, empty cleaner list),
  plus the two demo scenarios from the seed data.
- `test_workflow.py`: affected shifts, "no candidates" status, rechecking other open shifts after
  a change, server-side eligibility check for offering and moving, every cleaner and client answer
  (yes, no, original time, cancel), cancelling, log texts.
- `test_escalation.py`: time suggestions (nearest first, inside the working day, never before "now" + notice, one per cleaner,
  none when nobody is ever free) and client messages.
- `test_contact.py`: `sms:` and `mailto:` links (encoding, no phone number, edited text replaces the body).
- `test_timeline.py`: bar positions, clamping to the day, stacking (including touching shifts), the "now" line.
- `test_schedule.py`, `test_db.py`, `test_clock.py`: view rows and totals, seeding, saving and loading
  data, shift versions and the revision check, the demo clock.
- `test_routes.py`: the full flow through HTTP (mark sick, list candidates, reassign, reset) and error
  cases (unknown ids, invalid input, bad time, assigning an excluded cleaner) on a temporary database.
  Also concurrency: an answer from an outdated tab, a double submit, and a simulated race where
  another save lands while an action is deciding (nothing is written).

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs ruff, pytest and a Docker
build on every push and pull request.

I also ran the Docker image and clicked through the demo flow by hand, and ran the whole flow in a
headless browser (Playwright, not part of CI) at phone, tablet and desktop sizes.

### Trying the outdated-page check by hand

Use two browser windows, A and B (or two tabs). The other window does not update by itself; the check
is about pressing a button on a page that is already out of date.

1. In **A**, click **Nollaa demo**, then **Merkitse Matti sairaaksi**.
2. In **A**, click the orange **Aviapoliksen hotelli** bar, then **Tarjoa vuoro: Aino Korhonen**.
3. In **B**, reload and click the dashed Aviapoliksen bar in Aino's row. The drawer shows
   **Aino hyväksyi / Aino kieltäytyi**. Leave it open.
4. In **A**, click **Aino kieltäytyi**, open the shift again and click **Tarjoa vuoro: Hanna Koskinen**.
5. In **B** (not reloaded), click **Aino hyväksyi**. The app refuses with "Vuoroa on muutettu…" and
   **Näytä vuoron tilanne** shows the current state (waiting for Hanna). Without the version check,
   this click would have been saved as Hanna's yes.

Two saves at the very same moment cannot be clicked by hand (they must arrive within milliseconds);
that case is covered by the tests:

```bash
.venv/bin/pytest -v -k "deciding or old_revision or outdated or double_submit"
```

## Unfinished / known limitations

- **No login.** Anyone with the link can use it. A real version needs supervisor accounts.
- **No automatic messages.** The supervisor sends each draft from their own phone or mailbox and
  records the answer by hand. The fake people have no phone numbers, so the SMS app opens without a
  recipient. A real version could send through an SMS/email API and read the replies.
- **No database migrations.** If the tables do not match the code (after a schema change), the demo data
  is rebuilt from scratch on startup. A real system would use a migration tool such as Alembic.
- **No partner companies.** Offering a shift to a subcontractor would be the next escalation step.
- **Simple time window.** Time suggestions assume the client accepts any time between 05:00 and 22:00;
  real sites have opening hours.
- **Simple scoring.** Fixed weights, chosen by hand. A real version would tune them with supervisors.
- **No real travel times.** "Same area" is a simple match on area name, not distance or public transport.
- **Late check-in not done.** The optional "not checked in 15 min after start" flag is not built.
- **One day only.** The view shows today; sickness cannot be undone except by resetting the demo.
- **Small screens.** On a phone the timeline still scrolls sideways (with names pinned). With many
  cleaners, a phone-first list of open shifts would be the next step.
- **No live updates.** Another supervisor's change shows up after a reload (or as a clear error when
  acting on an outdated page), not instantly.
