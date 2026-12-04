# Standalone assessment planner: spec

Draft 2026-12-04 by JARVIS for the Starwish project. Sources: `oa_scheduler_map.md` / `t1.md` (code map of `scanner/calendar_sync.py`) and `starwish/starwish_format.md` / `t2.md` (Starwish agent format). Nothing here has been sent, published or deployed.

**What it is.** A student sends their assessment deadlines, exams, sleep window and class times as one JSON object. They get back a day-by-day study plan as JSON, plain text and an `.ics` file. The plan respects sleep, protects the run-up to every exam, and flags any load that cannot fit instead of overbooking. This is the apptrack OA scheduler with its James-specific inputs (Gmail, Google Calendar, Tasks naming conventions) swapped for explicit inputs.

## 1. Architecture decision

**Planning is deterministic Python. An LLM is optional and never decides a time slot.**

- **Core:** `planner/core.py`, one pure function `plan(req: dict) -> dict`. Python 3.11+ standard library only (`datetime`, `zoneinfo`, `json`). It does no I/O, makes no network calls and never calls `datetime.now()`. The current time comes in as `now`, so the same input always produces byte-identical output.
- **Exports:** `planner/export.py` has `to_text(plan) -> str` and `to_ics(plan) -> str`. Both are pure.
- **CLI:** `planner/__main__.py`. `python3 -m planner run --in request.json --out DIR` validates the input, writes `plan.json`, `plan.txt` and `plan.ics`, and exits 0. It exits 2 if validation fails and writes the errors to `DIR/errors.json`. If the input is a Starwish `/job/request.json`, it reads `params` from it.
- **Optional LLM, two jobs only, both outside the core:**
  1. *Intake:* if the hirer sends free text ("Ramp OA due Tuesday night, about 90 min") instead of `params`, the harness model turns it into the input schema. The core then validates it like any other input.
  2. *Summary:* if `summary: true`, the harness model writes a 3 to 5 sentence note from `plan.txt` into `summary.md`. It may not change times.
- **Why:** the t1 map shows the current planner already makes no LLM call and is about 150 lines of logic. Deterministic code costs nothing to run, can be tested, and gives a passing result that Starwish's judge can check against fixed tests. Starwish jobs run on an agent harness (claude-code and others), so one model turn per job is unavoidable. The prompt keeps it to "run one command, return the files", so API cost per job stays at a single short turn.
- **Starwish packaging** (`starwish/agent/`): `agent.yaml` (name, version, description, price, `max_response_time: 5m`, `inputs` = the JSON Schema in section 2, `outputs` = `plan.json`, `plan.txt`, `plan.ics`, optional `summary.md`, up to 10 tests built from `planner/tests/cases/`), `prompt.md` (the instructions: run the CLI on `$STARWISH_REQUEST_FILE`, write to `/job/output/`, only use the LLM for intake and summary, never print the request on progress lines), and a copy of `planner/`. A `make agent` target copies `planner/` into the agent folder, and a test fails if the two copies drift.
- **One-session build order:** (1) `core.py` + `export.py` + CLI, (2) `tests/cases/worked_example.json` with the expected output from section 4 as a golden file, plus one test per rule in section 3, (3) `starwish/agent/agent.yaml` + `prompt.md`, (4) `starwish dev` locally. Publishing needs James's account (`starwish login`), so it stops there as a draft.

## 2. Input schema

Every clock time is local to `timezone`. ISO datetimes may include an offset. If one doesn't, it is read in `timezone`.

```jsonc
{
  "timezone": "America/New_York",          // required, IANA name
  "now": "2026-12-07T12:00:00-05:00",      // required, plan starts here (the CLI fills it from the job clock if missing, and echoes it back)
  "sleep": { "bedtime": "00:00", "wake": "08:00" },   // required. Bedtime may be before or after midnight
  "max_study_hours_per_day": 4,            // required, 0.5..16, counts every planned block
  "classes": [                             // optional, weekly repeating busy time
    { "label": "CMSC351", "days": ["Mon","Wed"], "start": "10:00", "end": "11:15" }
  ],
  "busy": [                                // optional, one-off busy time (work shift, flight)
    { "label": "Work", "start": "2026-12-08T18:00", "end": "2026-12-08T22:00" }
  ],
  "exams": [                               // optional
    { "id": "e1", "course": "CMSC351", "title": "CMSC351 Final",
      "start": "2026-12-09T16:00", "minutes": 120 }
  ],
  "assessments": [                         // required, 1..50
    { "id": "a1", "title": "Ramp OA", "type": "oa",          // oa | exam | project
      "deadline": "2026-12-08T23:59", "estimated_hours": 1.5,
      "course": null,                      // required when type = exam, must match an exams[].course
      "splittable": null }                 // default: oa=false, exam=true, project=true
  ],
  "options": {                             // optional, defaults shown
    "buffer_minutes": 15,                  // padding around every busy item, planned block, wake and bedtime
    "deadline_buffer_minutes": 60,         // work must end this long before its deadline
    "slot_minutes": 30,                    // start-time grid and block-length step
    "min_block_minutes": 30, "max_block_minutes": 120,
    "max_oas_per_day": 1,
    "protect_days_before_exam": 1,
    "summary": false
  }
}
```

**Validation** (exit 2, no plan): the timezone is unknown; an end comes before its start; a `type: exam` assessment has no matching exam; a deadline is more than 12h in the past or more than 365 days after `now` (the `_plausible` rule from calendar_sync); there are duplicate ids; `estimated_hours` is 0 or more than 100.

## 3. Scheduling rules

1. **Sleep is hard.** No block overlaps `[bedtime, wake)` on any night. Blocks also start at least `buffer_minutes` after wake and end at least `buffer_minutes` before bedtime.
2. **Busy time is hard.** Classes, `busy` items, exams and already-placed blocks are padded by `buffer_minutes` on both sides. Nothing may overlap them.
3. **Exam protection.** For each exam, the *protected window* runs from wake on the day `protect_days_before_exam` days before the exam until the exam starts. Only study for that exam (`type: exam` with the same `course`) may go in it. OAs, projects and other courses' study are kept out, even when that makes them impossible.
4. **Daily cap.** Planned minutes per calendar day (all types) never go over `max_study_hours_per_day`.
5. **Deadlines.** Every block for an assessment ends at least `deadline_buffer_minutes` before its deadline. Exam study counts the exam start as its deadline.
6. **OAs are one sitting.** An unsplittable item gets exactly one block of its full length. No more than `max_oas_per_day` OA blocks go on one day.
7. **Splittable work** (exam study, projects) goes into chunks between `min_block_minutes` and `max_block_minutes`, in `slot_minutes` steps.
8. **Order is earliest deadline first.** Ties go to type (oa, exam, project), then `id`. Each item is placed completely before the next one starts.
9. **Placement is earliest-fit.** Walk the days from `now`. On each day, take the earliest gap (start rounded up to the slot grid) and give it the largest chunk that fits the gap, the item's remaining time, the day's remaining cap and `max_block_minutes`. Repeat until the item is done or its deadline passes. On the first day, the search starts at `now` rounded up to the slot grid.
10. **Flag, never overbook.** If an item can't be fully placed, keep any chunks that did fit (`status: partial`) or none (`status: impossible`, always the case for an OA that didn't fit). Record `shortfall_minutes` and add a flag that names the rule that blocked it, plus one fix the student can make. No rule is relaxed to make something fit.
11. **Load warning.** Before placing anything, for each deadline D compare the total work due by D with the free minutes before D, with each day's free minutes capped at the daily limit (protection ignored, so this is a coarse check). If the work is bigger, add an `OVERLOAD` flag even if some items still end up placed.
12. **Determinism.** No randomness and no wall-clock reads. Output keys and lists are sorted (days by date, blocks by start time). ICS UIDs are `<assessment_id>-<n>@planner`, and DTSTAMP is `now`.

## 4. Output schema and worked example

Files in `/job/output/` (or `--out DIR`): `plan.json`, `plan.txt`, `plan.ics`, and `summary.md` only when asked for.

### Worked example input

It is Monday 2026-12-07 at noon in New York. The student sleeps from midnight to 8am, caps study at 4h a day, has CMSC351 Mon/Wed 10:00 to 11:15 and CMSC330 Tue/Thu 13:00 to 14:15, and the CMSC351 final is Wednesday 16:00 to 18:00.

```json
{
  "timezone": "America/New_York",
  "now": "2026-12-07T12:00:00-05:00",
  "sleep": { "bedtime": "00:00", "wake": "08:00" },
  "max_study_hours_per_day": 4,
  "classes": [
    { "label": "CMSC351", "days": ["Mon","Wed"], "start": "10:00", "end": "11:15" },
    { "label": "CMSC330", "days": ["Tue","Thu"], "start": "13:00", "end": "14:15" }
  ],
  "exams": [
    { "id": "e1", "course": "CMSC351", "title": "CMSC351 Final", "start": "2026-12-09T16:00", "minutes": 120 }
  ],
  "assessments": [
    { "id": "a1", "title": "Jane Street OA",    "type": "oa",      "deadline": "2026-12-08T17:00", "estimated_hours": 2 },
    { "id": "a2", "title": "Ramp OA",           "type": "oa",      "deadline": "2026-12-08T23:59", "estimated_hours": 1.5 },
    { "id": "a3", "title": "CMSC351 final prep","type": "exam",    "course": "CMSC351", "deadline": "2026-12-09T16:00", "estimated_hours": 5 },
    { "id": "a4", "title": "CMSC330 Project 6", "type": "project", "deadline": "2026-12-10T23:59", "estimated_hours": 5 }
  ]
}
```

How the rules play out:
- a1 Jane Street (due Tue 17:00, so it must end by 16:00): Tuesday is protected for CMSC351 (rule 3), so it goes Monday at 12:00 to 14:00.
- a2 Ramp: Monday already has an OA (rule 6, max 1) and Tuesday is protected (rule 3), so it is **impossible** and gets flagged.
- a3 CMSC351 prep (300 min, end by Wed 15:00): Monday gets 14:30 to 16:30, which hits the 4h cap. Tuesday's first gap opens at 08:30 after the wake buffer, so 08:30 to 10:30, then 11:00 to 12:00, where the CMSC330 class padding starts at 12:45. Done.
- a4 project (300 min, end by Thu 22:59): Monday is full and Tuesday is protected. Wednesday is protected until 16:00, then the exam plus padding runs to 18:15, so 18:30 to 20:30 and 21:00 to 23:00. Thursday 08:30 to 09:30. Done.

### Worked example `plan.json`

```json
{
  "version": "1",
  "timezone": "America/New_York",
  "now": "2026-12-07T12:00:00-05:00",
  "days": [
    { "date": "2026-12-07", "weekday": "Mon", "planned_minutes": 240, "cap_minutes": 240, "protected_for": null,
      "blocks": [
        { "start": "2026-12-07T12:00:00-05:00", "end": "2026-12-07T14:00:00-05:00", "assessment_id": "a1", "title": "Jane Street OA", "type": "oa", "part": "1/1" },
        { "start": "2026-12-07T14:30:00-05:00", "end": "2026-12-07T16:30:00-05:00", "assessment_id": "a3", "title": "CMSC351 final prep", "type": "exam", "part": "1/3" }
      ], "fixed": [] },
    { "date": "2026-12-08", "weekday": "Tue", "planned_minutes": 180, "cap_minutes": 240, "protected_for": "e1",
      "blocks": [
        { "start": "2026-12-08T08:30:00-05:00", "end": "2026-12-08T10:30:00-05:00", "assessment_id": "a3", "title": "CMSC351 final prep", "type": "exam", "part": "2/3" },
        { "start": "2026-12-08T11:00:00-05:00", "end": "2026-12-08T12:00:00-05:00", "assessment_id": "a3", "title": "CMSC351 final prep", "type": "exam", "part": "3/3" }
      ], "fixed": [] },
    { "date": "2026-12-09", "weekday": "Wed", "planned_minutes": 240, "cap_minutes": 240, "protected_for": "e1",
      "blocks": [
        { "start": "2026-12-09T18:30:00-05:00", "end": "2026-12-09T20:30:00-05:00", "assessment_id": "a4", "title": "CMSC330 Project 6", "type": "project", "part": "1/3" },
        { "start": "2026-12-09T21:00:00-05:00", "end": "2026-12-09T23:00:00-05:00", "assessment_id": "a4", "title": "CMSC330 Project 6", "type": "project", "part": "2/3" }
      ],
      "fixed": [ { "start": "2026-12-09T16:00:00-05:00", "end": "2026-12-09T18:00:00-05:00", "title": "CMSC351 Final", "kind": "exam" } ] },
    { "date": "2026-12-10", "weekday": "Thu", "planned_minutes": 60, "cap_minutes": 240, "protected_for": null,
      "blocks": [
        { "start": "2026-12-10T08:30:00-05:00", "end": "2026-12-10T09:30:00-05:00", "assessment_id": "a4", "title": "CMSC330 Project 6", "type": "project", "part": "3/3" }
      ], "fixed": [] }
  ],
  "assessments": [
    { "id": "a1", "status": "scheduled",  "required_minutes": 120, "scheduled_minutes": 120, "shortfall_minutes": 0 },
    { "id": "a2", "status": "impossible", "required_minutes": 90,  "scheduled_minutes": 0,   "shortfall_minutes": 90 },
    { "id": "a3", "status": "scheduled",  "required_minutes": 300, "scheduled_minutes": 300, "shortfall_minutes": 0 },
    { "id": "a4", "status": "scheduled",  "required_minutes": 300, "scheduled_minutes": 300, "shortfall_minutes": 0 }
  ],
  "flags": [
    { "code": "IMPOSSIBLE", "assessment_id": "a2", "rule": 6,
      "message": "Ramp OA (90 min) must end by Tue 12-08 22:59. Mon 12-07 already holds Jane Street OA (max_oas_per_day = 1) and Tue 12-08 is protected for CMSC351 Final.",
      "fix": "Set options.max_oas_per_day to 2, or ask Ramp for an extension past Wed 12-09 18:15." }
  ],
  "summary": null
}
```

`protected_for` is set on any day that a protected window touches. On Wednesday the window ends at 16:00, which is why the project can still go in the evening.

### Worked example `plan.txt`

```
Study plan (America/New_York), made Mon Dec 7 12:00

!! Ramp OA cannot fit. Mon already has Jane Street OA and Tue is protected
   for CMSC351 Final. Fix: allow 2 OAs per day, or ask Ramp for an extension.

Mon Dec 7   (4h of 4h)
  12:00-14:00  Jane Street OA
  14:30-16:30  CMSC351 final prep (1/3)
Tue Dec 8   (3h of 4h)  protected for CMSC351 Final
  08:30-10:30  CMSC351 final prep (2/3)
  11:00-12:00  CMSC351 final prep (3/3)
Wed Dec 9   (4h of 4h)  protected for CMSC351 Final until 16:00
  16:00-18:00  [exam] CMSC351 Final
  18:30-20:30  CMSC330 Project 6 (1/3)
  21:00-23:00  CMSC330 Project 6 (2/3)
Thu Dec 10  (1h of 4h)
  08:30-09:30  CMSC330 Project 6 (3/3)
```

### Worked example `plan.ics` (first event shown)

One VEVENT per block, with times in UTC so no VTIMEZONE block is needed. Exams in `fixed` are left out because the student already has them.

```
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//starwish-planner//EN
BEGIN:VEVENT
UID:a1-1@planner
DTSTAMP:20261207T170000Z
DTSTART:20261207T170000Z
DTEND:20261207T190000Z
SUMMARY:Jane Street OA
DESCRIPTION:Due Tue Dec 8 17:00. Planned by the assessment planner.
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER:-PT15M
DESCRIPTION:Jane Street OA
END:VALARM
END:VEVENT
...
END:VCALENDAR
```

## 5. Privacy

- **No Gmail, no Google login, no OAuth.** The hosted planner only sees what the hirer puts in the request. The t2 research found no documented way for hirers to pass their own credentials, and the planner doesn't need one.
- **No stored student data.** The core writes nothing except the output files. Starwish VMs start fresh for every job and keep nothing between jobs, and creators can't see requests or results (t2, confirmed). The agent keeps no database, cache or log of its own.
- **No network.** The core makes no network calls. Progress lines report counts only ("4 items, 1 flagged"), never titles or companies. `agent.yaml` blocks every host the summary step doesn't need.
- The LLM sees the request only when intake or summary is used, and then only through the harness's own model call.

## 6. How apptrack keeps using the same core

`planner/` becomes the single source for planning logic. `calendar_sync.sync_oa_blocks` turns into an adapter:

1. **Build the request** from what apptrack already has. OAs come from SQLite (`applications` + `deadlines`, with assumed deadlines from `_due_from_verdict`). `busy` comes from FreeBusy across all calendars (one batched query for the whole horizon, which also fixes the per-day call count t1 flagged), plus `_infer_sleep` intervals for overnight shifts. `exams` come from his exam Tasks matched to class events. `sleep` is `23:00`/`09:00` from `APPTRACK_HOUR_END/START`. `now` is the scan time in `config.TIMEZONE`, which also fixes the `scan.py:417` host-local-time bug.
2. **Call `plan()`,** then diff the returned blocks against `time_blocks` and create or delete only the Calendar events that changed. This replaces the current delete-everything rebuild.
3. **apptrack-only extras stay in the adapter:** the 30-min practice block on a new platform (added to the OA's `estimated_hours`, then split off when writing events), Grape colour and reminders, "Set OA deadline" Tasks, and the accountability hour.
4. **One behaviour change for James:** rule 3 now protects the day before an exam (today only the exam day is walled), and rule 4 adds a daily cap. Both are improvements t1 called out. The current "keep existing blocks, don't slide" behaviour needs one optional input, `locked_blocks`, that the core honours if they are still valid. That is a follow-up session, not part of the Starwish build.
5. Drop `import prep` from the top of `calendar_sync.py` (import it inside `schedule_interview`) so the planner no longer pulls in `claude_sub`.

## 7. Long-term options (not in scope for the first build)

- **Starwish Campus subsidy.** If UMD students qualify (unconfirmed, it's question 1 for Michael), every passing job is matched 1:1. The deterministic core keeps cost per job close to one short harness turn, so even a low price leaves a margin that the match doubles. Pricing waits until Michael answers the API-cost question (t2 question 5).
- **StudyStake tie-in.** `plan.json` already has what a commitment needs: assessment, block times and a deadline. Later, a student could send exam-prep blocks to StudyStake and stake on finishing them. That needs a stable `plan.json` version (hence `"version": "1"`), an export the student starts themselves (the planner never calls StudyStake), and StudyStake's open legal review to finish first. Nothing gets built toward this until the planner has real users.

## 8. Open questions that affect the build

- Can a Starwish agent run with no model turn (a plain script harness)? If so, the default path costs nothing. The t2 research only found LLM harnesses and SDK templates.
- Platform cap on `max_response_time` (t2 unknown 3). This spec assumes 5m is allowed.
- Whether hirers can upload a busy-time `.ics` file. v1 takes `classes` and `busy` as JSON only. `.ics` import is a natural v1.1.
