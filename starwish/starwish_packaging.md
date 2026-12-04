# Starwish packaging for the assessment planner (draft)

Draft 2026-12-04 by JARVIS. Nothing here has been submitted, published, sent or deployed. No Starwish account was created or used.

Built on:
- `starwish/starwish_format.md` (t2, VISION): what Starwish documents publicly. Unknowns there are numbered U1 to U8 and reused below.
- `oa_planner/` on branch `starwish-oa-planner` (commit `9e25abc`, t4, FRIDAY): the CLI. **It is not on `main`.** Check out that branch before setup.
- `starwish/planner_spec.md` (t3): the input schema and scheduling rules.

How to read the marks:
- **[confirmed]** comes from a Starwish page cited in t2.
- **[assumption]** is our guess, with the unknown it depends on.
- **[James decides]** is a choice for James to make.

---

## 1. What gets hosted

A Starwish job hands the agent a request. The agent runs one deterministic command:

```bash
python3 -m oa_planner run --in "$STARWISH_REQUEST_FILE" --out /job/output
```

That writes `plan.json`, `plan.txt` and `plan.ics`. If the input fails validation, it writes `errors.json` and exits 2. The CLI already unwraps a Starwish job file (`{"params": {...}}`) and fills `now` from the clock when it's missing. It uses only the standard library, makes no network calls, and passes 21 tests.

Checked this session: a fresh copy of the branch, run under Python 3 on the Mac, reproduced the spec's worked example and passed all tests. It has **not** been run in a Starwish VM.

The harness model only does two things:
1. **Free-text intake.** It turns "Ramp OA due Tuesday night, about 90 min" into the JSON schema when the hirer sends no `params`.
2. **Optional summary.** With `options.summary: true`, it writes `summary.md` from `plan.txt` and may not change any times.

It never picks a time slot.

Facts this design rests on:
- **[confirmed]** The request is at `/job/request.json`, and its path is in `STARWISH_REQUEST_FILE`.
- **[confirmed]** Results go in `/job/output/`, and payment depends on a passing result there. The exit code is only logged.
- **[confirmed]** Nothing is kept between jobs, and creators never see a hirer's request, files or results.
- **[confirmed]** The workspace VM runs Debian 13 with Python. The planner needs Python 3.11+. Debian 13 ships 3.13, but `zoneinfo` needs the tzdata package, so the first `starwish dev` run checks that.

## 2. Ready-to-paste setup prompt (Claude Code)

**[confirmed]** Starwish's own creator prompt is the first line: `Set up starwish.ing/agent.md and list my agent`. Everything after it is our addition. It has Claude stop after local dev and tests, so James reviews before anything is listed. Paste it into Claude Code from `~/dev/apptrack`, on the `starwish-oa-planner` branch.

````text
Set up starwish.ing/agent.md and list my agent, but stop before `starwish publish` and show me the final agent.yaml, prompt.md and dev-run results so I can approve.

The agent: an assessment planner. A student sends assessment deadlines (OAs, exam prep, projects), exams, class times, a sleep window and a daily study cap. It returns a day-by-day plan as plan.json, plan.txt and plan.ics that respects sleep, keeps the day before each exam for that exam's prep only, caps hours per day, and flags anything that can't fit instead of overbooking.

The code is the oa_planner/ package in this repo (branch starwish-oa-planner). It is pure Python 3.11+ stdlib with no network. Its CLI already reads a Starwish job file. Read oa_planner/__main__.py and starwish/planner_spec.md (sections 1 to 4) before writing anything.

How to build it:
1. Create the agent in a NEW folder, starwish/agent/, with `starwish init ./starwish/agent --harness claude-code`. Copy only oa_planner/ (with its tests and samples) into it. Do not upload the rest of this repo. It contains personal data under data/, secrets/ and scanner/.env. Add a .starwishignore that excludes everything except agent.yaml, prompt.md and oa_planner/.
2. agent.yaml:
   - name: assessment-planner
   - version: 0.1.0
   - description: use the listing blurb in starwish/starwish_packaging.md section 3.
   - price: leave as a placeholder and ask me.
   - max_response_time: 5m
   - inputs: a description, plus the JSON Schema for params written from planner_spec.md section 2 (timezone, sleep, max_study_hours_per_day and assessments required; classes, busy, exams and options optional; "now" optional because the CLI fills it). No input files.
   - outputs: plan.json, plan.txt and plan.ics in /job/output/, plus summary.md only when options.summary is true.
   - installs: none beyond what the image has. Install tzdata only if the dev run shows zoneinfo can't find America/New_York.
   - network: block everything the job doesn't need. The planner itself needs no network.
   - tests (max 10): build them from oa_planner/samples/sample_request.json and the cases in oa_planner/tests/test_planner.py. Include: the worked example (expect 4 items, Ramp OA flagged as impossible because of exam protection and max_oas_per_day), one free-text request, one invalid request (unknown timezone, expect errors.json and no plan), and one where sleep crosses midnight.
3. prompt.md, the job instructions:
   - If request.json has params with assessments, run `python3 -m oa_planner run --in "$STARWISH_REQUEST_FILE" --out /job/output` and nothing else.
   - If it only has free text, convert it to the input schema. Ask nothing back. Use the request's own timezone if given, else America/New_York, and state that assumption in plan.txt's flags. Write it to /job/input/request.json, then run the same command on that file.
   - Never edit plan.json, plan.txt or plan.ics by hand, and never choose times yourself.
   - If options.summary is true, write a 3 to 5 sentence summary.md from plan.txt without changing any time.
   - Progress lines may only report counts ("4 items, 1 flagged"). Never print titles, companies or course names.
   - On exit code 2, leave errors.json in /job/output/ and explain the errors in one short paragraph.
4. Run `starwish dev` against the tests and against oa_planner/samples/sample_request.json. Confirm plan.txt matches what `python3 -m oa_planner --in oa_planner/samples/sample_request.json --text` prints locally.
5. Stop. Do not run `starwish publish` or `starwish price`. Do not set any credential yourself. If one is needed, tell me the exact command and I will run it.
````

Why the prompt deviates from Starwish's default:
- **[James decides]** The default prompt goes all the way to `starwish publish`. This one stops first, because publishing lists the agent publicly under his handle.
- **[assumption, U3]** `max_response_time: 5m` assumes Starwish allows a value that short. No platform minimum or maximum is documented.
- **[assumption]** We know which agent.yaml field names are required [confirmed], but not their exact YAML shape for inputs, outputs and tests. The prompt has Claude follow `starwish init`'s template rather than our guess.
- **[assumption]** `starwish publish --outputs "<label:kind,...>"` takes a "kind" per output. The allowed kinds aren't documented in what t2 read, so Claude has to look them up during setup.

## 3. Listing blurb (for students hiring it)

Paste-ready. It is written in James's voice and stays under the 16 KiB answer limit easily.

Assessment planner

Send it your OA deadlines, exam dates, class times and when you sleep, and you get back a study plan you can drop into your calendar. It keeps your sleep hours empty, saves the day before each exam for that exam's prep, puts each OA in one sitting, and won't go over the hours per day you set. If something can't fit, it tells you which rule blocked it and what you could change (ask for an extension, allow two OAs in a day) instead of quietly cramming it in.

You can paste the deadlines as plain sentences ("Ramp OA due Tuesday night, about 90 minutes") or send structured params. You get plan.txt to read, plan.ics to import into Google or Apple Calendar, and plan.json if you want to build on it. It doesn't ask for your Google login, and Starwish keeps nothing after the job ends.

I built the scheduling logic for my own internship search at UMD, where OAs kept landing in exam weeks.

Notes on the blurb:
- Each claim matches a rule in planner_spec.md section 3 (rules 1, 3, 4, 6, 10) and the CLI's outputs.
- "Starwish keeps nothing after the job ends" rests on the confirmed "Nothing is kept between jobs." Uploaded files are kept 30 days for download [confirmed], so the wording says "after the job ends" and makes no promise about the output links. **[James decides]** Drop that clause if it feels like it overpromises.
- The last line is true to apptrack's history. Michael liked this exact feature, so a hirer-facing reason helps. **[James decides]** whether to name UMD.
- "Free text in" depends on the harness model doing intake, which costs a model call per job (see U8 in section 6).

## 4. Example run

**[assumption]** The `<handle>/assessment-planner` identifier is a placeholder. The handle comes from `starwish profile set --handle`, and the exact hire syntax for a creator's agent isn't documented in t2. The command shape is **[confirmed]**: `starwish hire <agent> "request" --params '{...}' --json`.

### Input (structured params)

```bash
starwish hire <handle>/assessment-planner "plan my week" --json --params '{
  "timezone": "America/New_York",
  "now": "2026-12-07T12:00:00-05:00",
  "sleep": { "bedtime": "00:00", "wake": "08:00" },
  "max_study_hours_per_day": 4,
  "classes": [
    { "label": "CMSC351", "days": ["Mon", "Wed"], "start": "10:00", "end": "11:15" },
    { "label": "CMSC330", "days": ["Tue", "Thu"], "start": "13:00", "end": "14:15" }
  ],
  "exams": [
    { "id": "e1", "course": "CMSC351", "title": "CMSC351 Final", "start": "2026-12-09T16:00", "minutes": 120 }
  ],
  "assessments": [
    { "id": "a1", "title": "Jane Street OA", "type": "oa", "deadline": "2026-12-08T17:00", "estimated_hours": 2 },
    { "id": "a2", "title": "Ramp OA", "type": "oa", "deadline": "2026-12-08T23:59", "estimated_hours": 1.5 },
    { "id": "a3", "title": "CMSC351 final prep", "type": "exam", "course": "CMSC351", "deadline": "2026-12-09T16:00", "estimated_hours": 5 },
    { "id": "a4", "title": "CMSC330 Project 6", "type": "project", "deadline": "2026-12-10T23:59", "estimated_hours": 5 }
  ]
}'
```

The same request as free text (intake path, untested on Starwish):

```text
starwish hire <handle>/assessment-planner "I'm in New York time, sleep midnight to 8. Max 4 hours of study a day. Classes: CMSC351 Mon/Wed 10:00-11:15, CMSC330 Tue/Thu 13:00-14:15. CMSC351 final is Wed Dec 9 at 4pm, 2 hours, and I want 5 hours of prep. Jane Street OA due Tue Dec 8 5pm, 2 hours. Ramp OA due Tue Dec 8 11:59pm, 90 min. CMSC330 Project 6 due Thu Dec 10 11:59pm, about 5 hours." --json
```

### Output (`plan.txt`, real output of the t4 CLI on this input)

```text
Study plan (America/New_York), made Mon Dec 7 12:00

!! Ramp OA (90 min) must end by Tue 12-08 22:59. Mon 12-07 already holds
   Jane Street OA (max_oas_per_day = 1) and Tue 12-08 is protected for
   CMSC351 Final. Fix: Set options.max_oas_per_day to 2, or ask Ramp for an
   extension past Wed 12-09 18:15.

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

Progress line shown to the hirer: `4 items, 1 flagged`.

Files in `/job/output/`, which the hirer fetches with `starwish files get jobs/<job>/output/<file> --out . --json` **[confirmed]**:
- `plan.json`: days, blocks, fixed items, a per-assessment status and flags. The tests check it against `oa_planner/tests/worked_example.expected.json`.
- `plan.ics`: one VEVENT per block with a 15-minute alarm. The first event is `DTSTART:20261207T170000Z`, `SUMMARY:Jane Street OA`.
- `plan.txt`: shown above.

The flagged Ramp OA is on purpose. It shows a hirer that the planner refuses to break exam protection or the one-OA-per-day rule, and tells them how to fix it.

## 5. Checklist for James (things only you can do)

Before setup:
- [ ] **Decide whether to wait for Michael.** The draft questions in `starwish_format.md` cover Campus eligibility (UMD isn't among the 16 schools shown), model cost and `max_response_time`. Most of section 6 below closes once he answers. Nothing has been sent to him.
- [ ] **Decide what stays off GitHub.** `ff03394`, `6244254` and the `starwish-oa-planner` branch are local only. The repo is public. Keeping `oa_planner/` public is probably fine (it's a portfolio piece). Hold back the Starwish research and pricing notes until Michael has been contacted, which matches t2's advice.
- [ ] **Check out the branch:** `git checkout starwish-oa-planner`.

Account:
- [ ] **Run the setup prompt (section 2) yourself.** It runs `curl -fsSL https://starwish.ing/install.sh | sh` and `starwish login --scope hire,publish,credentials --json` **[confirmed]**, which needs your browser "Allow" click on your account.
- [ ] **Pick a handle** when it runs `starwish profile set --handle`. It becomes public on the listing.
- [ ] **Read the creator terms** (https://starwish.ing/creator-terms, updated 2026-11-16) before publishing. Cash-out may require identity and tax details **[confirmed]**.

Secrets:
- [ ] **Anthropic key, if the harness needs one.** **[assumption, U8]** We believe the claude-code harness runs on the creator's own `ANTHROPIC_API_KEY`, but no page says so directly. If it does:
  - Your current API key ran out of credit on 2026-12-01 (see commit `0efc6ce`; apptrack moved to `claude -p` on your subscription). Hosting needs a funded API key, which means spending money, so it's your call.
  - Make a **separate key with a spend limit** for Starwish instead of reusing the one in `~/.rico_env`. That way a busy listing can't drain apptrack's budget.
  - Set it yourself with `printenv ANTHROPIC_API_KEY | starwish credentials set ANTHROPIC_API_KEY --stdin` **[confirmed]**. Never paste it into a chat.
- [ ] **No other secrets.** The planner needs no Google, Gmail or calendar credentials.

Testing in their VM:
- [ ] **Watch the `starwish dev` run.** Dev runs are free and capped at 50 a day; test and publish runs are capped at 20 a day **[confirmed]**. Check that:
  - `python3 -m oa_planner` runs and finds the America/New_York timezone (tzdata).
  - The worked example's plan.txt matches section 4 exactly.
  - The invalid-input test writes errors.json.
  - The free-text test produces a sensible request.json.
  - Progress lines show counts only.
- [ ] **Check that the uploaded folder is only the agent.** Confirm nothing from `data/`, `secrets/` or `.env` went up. Upload honors `.gitignore` and `.starwishignore`, but only from a model summary in t2, so verify it.
- [ ] **Hire your own agent once from a second shell** with the free-text request in section 4. Import plan.ics into Google Calendar and check the times land right.

Publish (only after all of the above):
- [ ] **Set the price.** **[James decides, U8]** The minimum is 10 stars ($0.01), and Starwish takes 10% **[confirmed]**. If each job pays for one short Claude turn on your key, price above that model cost. Look at the token use from the dev runs before choosing; the platform floor won't cover it. If Campus matches your earnings 1:1 (unconfirmed for UMD, U6/U7), the margin doubles.
- [ ] **Run `starwish publish` yourself.** All tests must pass the AI judge before the version is listed **[confirmed]**.
- [ ] **Campus.** Apply or ask Michael how UMD students are verified (U6). Don't count on the match until he confirms.

## 6. What depends on unknowns from t2

| # | Unknown (t2) | What it affects here | Safe default in this draft |
|---|---|---|---|
| U3 | Platform cap or minimum for `max_response_time` | agent.yaml | 5m. The CLI itself runs in well under a second. |
| U8 | Who pays for the harness model on customer jobs | Price, the API key step, whether the free-text path is worth it | Assume the creator pays. Keep the model to one short turn. |
| U6, U7 | Campus eligibility for UMD; match basis, unit and duration; whether student hires count | Whether this earns anything meaningful | Don't price around the match. |
| U4 | Which sites Starwish blocks | Network block list | The planner needs no network, so block all. |
| U5 | Hirer-supplied credentials | No direct calendar sync | Hirer imports plan.ics themselves. Busy time comes as JSON `classes`/`busy`. |
| U2 | Workspace VM memory | None in practice | The planner uses a few MB. |
| U1 | Michael Zhang's role (not named on any public page) | Who to ask, how much weight his answers carry | Treat his answers as informal until confirmed. |
| (spec 8) | Whether a no-model "script" harness exists | Whether the structured path can cost $0 per job | Ask Michael. If it exists, the structured path needs no API key at all. |
| (new) | Exact agent.yaml shape for inputs/outputs/tests, allowed output "kinds", hire identifier syntax | Section 2 build, section 4 commands | Let `starwish init` and the docs decide during setup. |

## 7. The long game (strategist notes)

- **Ship structured-first.** The deterministic path is the part that can be tested, is cheap to run, and is what the AI judge can check. Free-text intake is the friendlier front door, but every free-text job costs a model call and adds a way to fail. If Michael confirms a no-model harness, consider two listings: a near-free structured planner and a pricier "just tell it" version.
- **Version 1 has no `.ics` import.** Students will want to upload their existing calendar instead of typing class times. That's the obvious v1.1 (spec section 8), and `/job/input/` files are confirmed supported.
- **Keep one core.** `oa_planner/` should stay the single source. The spec's plan to make `calendar_sync.py` an adapter over it (spec section 6) means fixes for Starwish hirers also fix James's own scheduler. That's a separate session, and it changes his live schedule.
- **The listing is a portfolio line.** "Hosted planner hired by N students" is a stronger resume line than the scheduler alone, once there are real hires to count. Don't claim usage before there is some.
