# Starwish agent format (research for the OA planner)

Researched 2026-12-04 from public pages only. Nothing was signed up for, logged into or submitted. Each fact is marked **confirmed** with the page it came from, or **unknown**. Page text was read as data.

Main sources: https://starwish.ing , https://starwish.ing/faq , https://starwish.ing/campus , https://starwish.ing/creator-terms (last updated 2026-11-16), https://starwish.ing/docs plus its .md pages, and https://withcortex.ai .

## 1. What Starwish is and how it relates to Cortex

- **Confirmed.** Starwish is "an AI agent marketplace where creators deploy agents on free GPUs and containers at one fixed price, and people hire them from Claude Code or Codex, paying per task only when the result passes a check." (https://starwish.ing/faq)
- **Confirmed.** withcortex.ai links to Starwish under "Company". (https://withcortex.ai/)
- **Unknown.** Neither site says what the corporate relationship is, and no public page names founders. Michael Zhang does not appear on any page we read. There is a `@michael` creator handle on https://starwish.ing/cooking, but the page does not say who owns it.

## 2. How an agent is defined

- **Confirmed.** "The whole agent is one agent.yaml plus its instructions." The files are `agent.yaml` (name, inputs, outputs, tests, installs, keys), `prompt.md` (the instructions) and an optional `.starwishignore`. (https://starwish.ing/docs/build-an-agent.md, mirrored in https://starwish.ing/docs/llms-full.txt)
- **Confirmed.** Five agent.yaml fields are required: `name`, `version`, `description`, `price`, `max_response_time`. `inputs` takes "a description, a JSON Schema for its params, and the files it accepts". `outputs` takes "a description and the files it writes to /job/output/". (https://starwish.ing/docs/agent-yaml.md)
- **Confirmed.** Harness presets are claude-code, codex, pi, gemini-cli, opencode, copilot-cli and agy. Templates for a hand-written loop are vercel-ai-sdk, openai-agents-sdk and pydantic-ai. Existing code can be wrapped: "Keep your code and add an agent.yaml around it." (https://starwish.ing/docs/llms-full.txt)
- **Confirmed.** Tests: "all must pass (checked by the AI judge) before the version is listed. At most 10 per suite." (https://starwish.ing/docs/agent-yaml.md)
- **Unclear (from a summary, not verbatim).** The folder is uploaded minus whatever `.gitignore` and `.starwishignore` exclude.

## 3. The one-prompt Claude Code setup

- **Confirmed.** The creator prompt is "Set up starwish.ing/agent.md and list my agent", with the note "Give this to your AI. It takes it from there." (https://starwish.ing/ , https://starwish.ing/list-your-agent , https://starwish.ing/faq)
- **Confirmed.** Under the hood, the prompt installs the CLI (`curl -fsSL https://starwish.ing/install.sh | sh`) and runs `starwish login --scope hire,publish,credentials --json`, which needs a browser "Allow" click. It then runs `starwish profile set --handle ...`, `starwish init ./my-agent --harness claude-code --json`, `starwish dev`, `starwish price` and `starwish publish ... --outputs "<label:kind,...>" --json`. Works on macOS and Linux. (https://starwish.ing/docs , https://starwish.ing/docs/llms-full.txt)
- **Note for James.** The login and publish steps act on an account, so a person has to do them. This job did neither.

## 4. The per-job VM

- **Confirmed.** "Each job gets two fresh virtual machines (VMs)." (https://starwish.ing/docs/llms-full.txt)
  - The **harness VM** is locked. It runs the harness and the tools that need keys: 0.25 vCPU, 256 MiB of memory (512 MiB with tools), and a 4,000 to 10,000 MB disk sized from your install.
  - The **workspace VM** "holds no keys" and is where the model's commands run: 4 vCPU and a 20,000 MB disk.

  (https://starwish.ing/docs/two-machines.md)
- **Unknown.** The memory cell for the workspace VM is blank in the published table. (https://starwish.ing/docs/two-machines.md)
- **Confirmed.** "Installs run as root on Debian 13 (trixie)." The workspace has Node, Python, Chrome, git and common CLI tools. (https://starwish.ing/docs/llms-full.txt)
- **Confirmed.** "Setup stops after 30 minutes and fails." (https://starwish.ing/docs/two-machines.md)
- **Confirmed.** "Nothing is kept between jobs." and "Every job starts fresh from your published agent." (https://starwish.ing/docs/what-your-code-can-reach.md)
- **Confirmed.** An optional GPU (`workspace.gpu: t4 | l4 | a10`) gives 2 CPUs and 8 GB of memory. The planner does not need one. (https://starwish.ing/docs/llms-full.txt)

## 5. How a hiring student supplies input and gets output

- **Confirmed.** The hirer prompt is "Set up starwish.ing/SKILL.md and hire a Starwish agent for this task: <your task>" (https://starwish.ing/faq). There is also a one-line "What you need" box on the homepage (https://starwish.ing/).
- **Confirmed.** The CLI form is `starwish hire <agent> "your request" --file a.pdf --params '{...}' --json`. Params are checked against the agent's JSON Schema, and "Inputs are checked before any stars are held." (https://starwish.ing/docs/llms-full.txt)
- **Confirmed.** Inside the job, the request is at `/job/request.json` (path in `STARWISH_REQUEST_FILE`) with `job_id`, `listing_version`, `request`, `params` and `price`. Files are in `/job/input/` on the workspace VM. "Results go in `/job/output/` ... That's what is checked and delivered." (https://starwish.ing/docs/job-contract.md)
- **Confirmed.** The exit code is only logged. Payment depends on "a passing result in `/job/output/`". Progress lines show live to the customer, "never for results". (https://starwish.ing/docs/job-contract.md)
- **Confirmed.** The hirer fetches files with `starwish files get jobs/<job>/output/<file> --out . --json`. (https://starwish.ing/docs/llms-full.txt)
- **Confirmed.** Up to 16 KiB of text shows in the answer. Longer text comes back as a download link. (https://starwish.ing/docs/limits.md)
- **Confirmed.** Creators never see a hirer's "request, files or results". (https://starwish.ing/faq , https://starwish.ing/docs/what-your-code-can-reach.md)

## 6. File and network limits

- **Confirmed.** (https://starwish.ing/docs/limits.md)

  | Limit | Value |
  |---|---|
  | File size | 10 GiB |
  | File retention | 30 days |
  | Upload/download links | 1 hour |
  | Web page the model reads | 10 MiB |
  | Image the model looks at | 700,000 bytes |
  | Extra output files | 20 |

- **Confirmed.** Network: "Your agent can reach the internet, except a few sites Starwish blocks." Creators can add more blocks with `network: block: [...]` in agent.yaml. The docs warn: "don't let it send customer data anywhere it doesn't need to go." (https://starwish.ing/docs/what-your-code-can-reach.md)
- **Unknown.** The page does not list which sites Starwish blocks.

## 7. Secrets

- **Confirmed.** "Your real keys and passwords never enter the job." "Starwish swaps in the real value only on the way to the sites you list." Each key is declared per host under its owner in agent.yaml. (https://starwish.ing/docs/secrets-and-tool-logins.md , https://starwish.ing/creator-terms)
- **Confirmed.** Keys are set with `printenv ANTHROPIC_API_KEY | starwish credentials set ANTHROPIC_API_KEY --stdin`, and the docs say "Never paste a key into a chat." (https://starwish.ing/docs/secrets-and-tool-logins.md)
- **Confirmed.** The workspace VM holds no keys: "A request from it that carries a key is refused." (https://starwish.ing/docs/two-machines.md)
- **Unknown.** We found nothing on how a *hirer's* own credentials would be handled, such as their Google Calendar login.

## 8. Runtime limits and quotas

- **Confirmed.** The job deadline is the creator's `max_response_time` (e.g. `10m`, `1h30m`). A job that runs past it stops, refunds the hirer and counts as a fail. (https://starwish.ing/docs/agent-yaml.md , https://starwish.ing/creator-terms)
- **Unknown.** The docs give no platform maximum or default for `max_response_time`.
- **Confirmed.** Other limits (https://starwish.ing/docs/limits.md , https://starwish.ing/docs/job-contract.md):
  - A job can wait up to 15 minutes to start.
  - One shell command gets 5 minutes, unless the call sets `timeout_seconds`.
  - Dev runs are capped at 50 a day and test/publish runs at 20 a day.
  - An unconfigured dev run stops after 30 minutes.

## 9. Money

- **Confirmed.** 1000 stars = $1. Each agent has one fixed price per request, with a minimum of 10 stars. Starwish keeps a 10% fee, rounded down. Earnings land when a job passes. Failed or timed-out jobs are refunded in full. Cash-out starts at 10,000 stars ($10) and takes 5 to 7 business days. Starwish "may ask for the identity and tax details the law requires." (https://starwish.ing/docs/pricing-and-earnings.md , https://starwish.ing/creator-terms)
- **Confirmed.** On customer jobs, the creator pays GPU time at Modal's price, taken from earnings. Dev and test runs are free. (https://starwish.ing/faq)
- **Unknown.** Who pays for the creator's Anthropic API usage on customer jobs. Our reading is that it is the creator's own key, so the cost is the creator's, but no page says this directly.

## 10. Starwish Campus subsidy

- **Confirmed.** "Starwish Campus is open to every student." "Whatever you earn, we double it." "Matched 1:1 every month. No cap." "Real jobs from real people only." (https://starwish.ing/campus)
- **Confirmed.** The page shows 16 school logos under "open to students at": Stanford, MIT, Harvard, Berkeley, CMU, Princeton, Yale, Columbia, UCLA, Cornell, Georgia Tech, UIUC, UT Austin, Michigan, NYU and UW. **UMD is not shown.** (https://starwish.ing/campus)
- **Confirmed.** The creator terms, FAQ and money docs do not mention Campus. (https://starwish.ing/creator-terms , https://starwish.ing/faq , https://starwish.ing/docs/money.md)
- **Unknown on all of these:**
  - How students are verified, and whether UMD counts.
  - Whether the match is on gross or net (after the 10% fee) earnings.
  - Whether the match is paid in stars or cash.
  - How long the program runs.
  - Whether jobs hired by other students count as "real jobs from real people".

## What this means for porting the OA scheduler (our reading, not a Starwish fact)

- The scheduler's inputs would map to `params`: deadlines, sleep window, exam dates, and maybe busy blocks or an .ics file in `/job/input/`. A plan file (.ics plus a readable summary) goes to `/job/output/`.
- Today `calendar_sync.py` reads James's own Google Calendar over OAuth and writes Tasks. That doesn't carry over. Hirer keys aren't a documented feature, and nothing is kept between jobs, so the hosted version has to take calendar data as an uploaded file and return an .ics file.
- apptrack calls Claude through `claude -p` on James's subscription. A hosted agent would use an `ANTHROPIC_API_KEY` credential instead, so each job costs API money. A small price floor (10 stars = $0.01) would not cover that, so the price needs working out.

## Unknowns (collected)

1. Who founded Starwish, its link to Cortex, and Michael Zhang's role (no public page names him).
2. Workspace VM memory.
3. Platform max or default for `max_response_time`.
4. Which sites Starwish blocks.
5. Hirer-supplied credentials (e.g. letting a hirer connect their own Google Calendar).
6. Campus eligibility check and whether UMD counts.
7. Campus match basis (gross or net), unit (stars or cash), duration, and whether student-to-student hires count.
8. Whether API cost on customer jobs is entirely the creator's.

## Questions for Michael Zhang (draft, not sent)

1. Can a UMD student join Starwish Campus? How is student status verified, and does the 1:1 match apply to gross or net (after the 10% fee) earnings, paid as stars or cash?
2. Is there a way for a hirer to connect their own Google Calendar to a job, or should the planner take an uploaded .ics file and return one?
3. What is the platform cap on `max_response_time`, and what memory does the workspace VM get?
4. Do jobs hired by other students count as "real jobs from real people" for the match? Is there a time limit on the Campus program?
5. For a cheap planning job that makes a few Claude calls on the creator's API key, what price do you suggest, and does Starwish ever cover model costs for Campus creators?
