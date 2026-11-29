# Sick-leave replacement for cleaning shifts

A small web demo for Kotova's pre-task 1: *"Minidemo siivousvuorojen toiminnanohjaukseen"*.
All data is invented. The UI is in Finnish, the code in English.

## The problem

A cleaner calls in sick, often early in the morning or the evening before. The supervisor has to find
a replacement fast, often by going through spreadsheets and calling people one by one.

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
open ─┬─ offer at the same time ──► waiting for cleaner ─┬─ yes ───────────────► confirmed
      │                                                  └─ no / falls sick ──► open again
      │
      ├─ offer at a new time ─────► waiting for cleaner ─┬─ yes ──► waiting for client ─┬─ accepts ───────────────► confirmed (new time)
      │                                                  │                              ├─ wants original time* ──► open again
      │                                                  │                              └─ does not want it ──────► cancelled
      │                                                  └─ no / falls sick ──► open again
      │
      └─ cancel (message to the client) ──► cancelled

"open again" = back to the original cleaner and time; a cleaner who said no is not suggested again.
* only while the original time is still ahead.
If the replacement falls sick while the client is deciding, the shift is also open again.
```

The clock adds three states on top: an offer with no answer 15 minutes after the shift starts is
**Vastaus puuttuu** (red, still answerable), an offer whose time ended without an answer is
**Vahvistamatta**, and an open shift whose time ended without a cleaner is **Jäi tekemättä**.

## Try it

1. Open the demo link. It opens on today, on the real Finnish clock. The tabs above the timeline show
   the week (this week and next are filled with Monday–Friday shifts). Past days are read-only;
   worked shifts that have started show as in progress (green edge) or done (faded), and can no longer
   be changed.
2. The timeline has one row per cleaner, each shift as a bar. The guide bar suggests
   **Merkitse Matti sairaaksi (ti 1.12.) →**: today if Matti's day has not started yet, otherwise the
   next working day, so the whole scenario is always ahead of the clock. Click it; the page jumps to
   that day. The blue bar below always shows the latest change (click **Loki** for the full log).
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
   their day or mark them sick for the day shown. A red number on a day tab shows shifts that still need
   action that day. **Nollaa demo** in the top bar starts over.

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

Configuration is through environment variables (`DATABASE_URL` is in `.env.example`; `PORT` is set by
the Dockerfile and can be overridden by the host):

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
  schedule.py   pure: rows and totals for a day, shift progress by the clock, week tabs, demo day
  dates.py      pure: week start, Finnish date texts
  timeline.py   pure: bar positions (% of the day) and stacking for the timeline
  db.py         SQLAlchemy Core tables and queries
  models.py     plain dataclasses shared by all layers
  config.py     every tunable number (weights, limits) in one place
  seed.py       invented cleaners, sites and two weeks of weekday shifts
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
- **Cleaner first, then the client.** For a moved shift the replacement is asked before the client, so
  the company never promises a customer a time it has not staffed (going back to a client twice costs
  more than telling a cleaner "not needed after all"). The cleaner's SMS says the new time still needs
  the client's OK, and the drawer has a ready "vuoroa ei tarvita" SMS for when the client says no.
- **Open and waiting shifts stay changeable until their time is over.** Worked shifts lock when they
  start. A shift without a cleaner, or an offer without an answer, still needs a decision after its
  start: a late answer can be recorded, and an open shift can be moved to later or cancelled (offering
  it at its own time is refused once it has started). An offer with no answer 15 minutes after the start
  turns red ("Vastaus puuttuu") and counts as needing action. When the time is over it stays in the
  history as "Vahvistamatta" (offer never answered) or "Jäi tekemättä" (no cleaner): the app shows what
  is known instead of guessing, for example by cancelling automatically.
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
  "no candidates" case on every weekday. **Nollaa demo** reloads it, and when a new week starts the
  data rolls over by itself (it always covers this week and the next).
- **SQLAlchemy Core.** The same queries run on SQLite locally and PostgreSQL in production; only
  `DATABASE_URL` changes.
- **Weekly hours are calculated, not stored.** Hours = the cleaner's planned shifts that week
  (Monday–Sunday) that they will actually work. Nothing to keep in sync when shifts move. Ranking always
  gets the whole week, so taking a Tuesday shift counts against the same week's limit.
- **Sickness is per day.** Marking someone sick affects only that day's shifts that are not locked: a
  shift they are already working stays as it is. If the sick cleaner had only been *offered* a shift
  and not answered (even if the shift has already started), the offer is undone: the shift goes back to
  its original cleaner and time, because the client never agreed to a new time and a sick cleaner must
  not be able to confirm it later.
- **The real clock, with a demo that still works at any hour.** Locked shifts (see above) are checked
  again on the server, not only hidden in the UI, and suggested new times start at least an hour after
  "now". Because the data covers two weeks and the guide picks the next day where Matti's shifts are
  all ahead, the scenario works whether the demo is opened at 05:00 or 22:00, or on a Sunday.
- **Finnish time.** Times use `Europe/Helsinki`, so "today" is correct even when the server runs in UTC.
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
  - *Resets and new weeks:* **Nollaa demo** and the weekly rollover replace the data in one transaction
    that claims the revision the same way, so two requests arriving together at the start of a week
    reload it once, not twice. Shift ids come from the calendar date (days since 1.1.2000 × 100 + the
    pattern number), so an id always means the same shift on the same day: a form from last week's page
    gets "Vuoroa ei löytynyt" instead of acting on another day's shift. Every action checks for a new
    week before it reads anything.
- **Input is checked at the edge.** `?day=` outside the two demo weeks gets a clear 404 page (this also
  stops far-off dates like 9999-12-31 from overflowing the date maths), and ids or versions too big for
  a database integer get the 400 page instead of a database error.

## Testing

```bash
.venv/bin/pytest -q
.venv/bin/ruff check .
```

260 tests:

- `test_ranking.py`: every exclusion and scoring rule, including edge cases (shifts that only touch
  do not overlap, reaching the hour limit exactly is allowed, 50 % and 80 % boundaries, empty cleaner list),
  plus the two demo scenarios from the seed data.
- `test_workflow.py`: affected shifts, "no candidates" status, rechecking other open shifts after
  a change, server-side eligibility check for offering and moving, every cleaner and client answer
  (yes, no, original time, cancel), cancelling, log texts. Edge cases: sickness of a cleaner who has a
  pending offer, asking for an original time that has already passed, which shifts lock when.
- `test_escalation.py`: time suggestions (nearest first, inside the working day, never before "now" +
  notice, one per cleaner, none when nobody is ever free), client messages, the cleaner's SMS for a
  moved time and the "not needed" SMS.
- `test_contact.py`: `sms:` and `mailto:` links (encoding, no phone number, edited text replaces the body).
- `test_timeline.py`: bar positions, clamping to the day, stacking (including touching shifts), the "now"
  line, in-progress and done colours.
- `test_schedule.py`, `test_dates.py`: view rows and totals, locking, in progress / overdue /
  unconfirmed / missed by the clock, week tabs, which day the demo hint offers, Finnish date and log
  time texts.
- `test_db.py`, `test_clock.py`: two weeks of seed data, date-based shift ids, sick days, saving and
  loading, shift versions and the revision check, rolling over to a new week, two resets at once.
- `test_input_edges.py`: odd input, one table row per case, and never a crash: zero, negative and
  decimal ids, ids at and one over the database limit, the smallest and largest dates, impossible dates,
  versions one off, and reschedule times off the 30-minute grid, outside the working day or not a clock
  time.
- `test_routes.py`: the full flow through HTTP (mark sick, list candidates, reassign, reset) on a fixed
  test clock (Tuesday 05:30), then moving the clock to check started shifts, past days and the new-week
  rollover (also when the first request of the week is an action). Error cases (unknown ids, ids too big
  for the database, invalid input, bad time, assigning an excluded cleaner, days outside the demo, a
  form from last week's page, a sick replacement trying to confirm) on a temporary database.
  Also concurrency: an answer from an outdated tab, a double submit, and a simulated race where
  another save lands while an action is deciding (nothing is written).

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs ruff, pytest and a Docker
build on every push and pull request.

I also ran the Docker image and clicked through the demo flow by hand, and ran the whole flow in a
headless browser (Playwright, not part of CI) at phone, tablet and desktop sizes.

### Trying the outdated-page check by hand

Use two browser windows, A and B (or two tabs). The other window does not update by itself; the check
is about pressing a button on a page that is already out of date.

1. In **A**, click **Nollaa demo**, then **Merkitse Matti sairaaksi (…) →**.
2. In **A**, click the orange **Aviapoliksen hotelli** bar, then **Tarjoa vuoro: Aino Korhonen**.
3. In **B**, reload and click the dashed Aviapoliksen bar in Aino's row. The drawer shows
   **Aino hyväksyi / Aino kieltäytyi**. Leave it open.
4. In **A**, click **Aino kieltäytyi**, open the shift again and click **Tarjoa vuoro: Pekka Heikkinen**.
5. In **B** (not reloaded), click **Aino hyväksyi**. The app refuses with "Vuoroa on muutettu…" and
   **Näytä vuoron tilanne** shows the current state (waiting for Pekka). Without the version check,
   this click would have been saved as Pekka's yes.

Two saves at the very same moment cannot be clicked by hand (they must arrive within milliseconds);
that case is covered by the tests:

```bash
.venv/bin/pytest -v -k "deciding or old_revision or outdated or double_submit"
```

## Next step: ask several cleaners at once

Today the supervisor offers a shift to one cleaner at a time (a ranked cascade run by hand), and the
app works out who is "available" from the schedule, not by asking. Workforce tools usually also have
*open shifts*: the shift goes to the qualified staff, they answer "available", and the manager picks
one. The next version would combine that with the client step:

1. Ask the top 3 ranked cleaners whether they are available (a question, not an offer).
2. With a time that someone can staff, ask the client once.
3. When the client agrees, give the shift to the best-ranked cleaner who said yes (re-checked on the
   server, since availability can change while waiting).

Nobody gets an offer taken back, and the client is never asked twice. The cost: a table of answers per
shift, new statuses, and "asking fatigue" (most who answer are not picked), which is why only a few
are asked. For a demo, the answers could be simulated with a fixed behaviour per fake cleaner (e.g.
Aino always says yes) behind a clearly labelled "Simuloi vastaus" button. Not random, so every
exception can still be shown on purpose and the tests stay repeatable.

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
- **Two weeks of fixed demo data.** No planning tools: shifts cannot be created or edited, there are no
  weekend shifts, and the data reloads when a new week starts. Sick leave is marked one day at a time and
  cannot be undone except by resetting the demo.
- **A very late "no" to a moved shift.** If the replacement declines only after the shift's *original*
  time is over, the shift goes back to that time and shows as "Jäi tekemättä", even if the new time is
  still ahead. Keeping the new time would need its own client confirmation step.
- **The page changes data on a visit.** The weekly rollover runs on the first request of a new week,
  including a plain page load. A real system would plan weeks ahead instead of reloading demo data.
- **Small screens.** On a phone the timeline still scrolls sideways (with names pinned). With many
  cleaners, a phone-first list of open shifts would be the next step.
- **No live updates.** Another supervisor's change shows up after a reload (or as a clear error when
  acting on an outdated page), not instantly.
