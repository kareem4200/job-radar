# job-radar

A Germany-only tracker for robotics industry jobs, research jobs and doctoral
opportunities. It polls employers' public feeds and verified career pages,
evaluates the actual role, and sends qualifying new opportunities to Telegram.

See [requirements and architecture](docs/architecture.md) and the
[source audit](docs/source-audit.md) for the investigated failures, verified
domains, regional coverage, manual application routes and unresolved sources.
Source verification confirms a working extraction contract, not a suitable open
vacancy or permanent availability.

## Install and review

Python 3.10+ is required; the deployment workflows use Python 3.11.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e . pytest
cp .env.example .env
```

Edit `.env` with your Telegram bot token and chat ID. Keep it private and
untracked. Existing Poetry users can instead run
`POETRY_VIRTUALENVS_IN_PROJECT=true poetry install` and use `poetry run`.

```bash
# Unit/regression tests: no live Telegram sends or production DB writes.
PYTHON_DOTENV_DISABLED=1 TELEGRAM_BOT_TOKEN='' TELEGRAM_CHAT_ID='' \
  JOB_RADAR_DB_PATH=/tmp/job-radar-tests.sqlite3 .venv/bin/python -m pytest -q

# Public source requests only; no database or Telegram.
.venv/bin/python -m job_radar.healthcheck --company "NODE" --sample
.venv/bin/python -m job_radar.healthcheck --json

# Review existing openings before a source's first live run.
# Outputs eligibility/reasons as JSON lines; no DB writes or Telegram.
.venv/bin/python -m job_radar.main --review-initial --company "NODE"

# Read persisted source health and delivery counts without polling/migration.
.venv/bin/python -m job_radar.main --status
```

`healthcheck --sample` enriches sample jobs before applying production
eligibility rules. `--include-disabled` checks disabled entries only when they
have an implemented adapter; it does not activate or alter their configuration.
Whole-source checks and reviews can make many requests; narrow by `--company`
or `--ats` when investigating one employer.

## Run one deployment

Choose **one polling deployment and one persistent database per Telegram bot**.
Independent resident and GitHub Actions databases produce duplicate alerts.
When using the resident service, set the GitHub repository variable
`JOB_RADAR_DEPLOYMENT` to `service` to disable the scheduled polling workflow.
Remove that variable only when switching back to the Actions deployment.
The local process lock prevents simultaneous processes using the same local DB;
it cannot coordinate independent machines.

For regular low-latency operation:

```bash
.venv/bin/python -m job_radar.main --watch --interval 120
```

The watcher wakes after each cycle plus 120 seconds. Each source also has its
own `poll_interval_seconds` (default 300), persisted next-poll time and failure
cooldown. Healthy five-minute sources will usually be discovered within that
interval plus a watcher wake/cycle delay, source publication delay, enrichment
and delivery time. Slow boards, network failures, rate limits and delivery
backlogs increase latency. This is polling, not a publication-time webhook.

For a persistent Linux host, [deploy/job-radar.service](deploy/job-radar.service)
expects an unprivileged `job-radar` user/group, the installed checkout and `.venv`
at `/opt/job-radar`, and credentials in `/etc/job-radar.env`. Install the service
unit after preparing those paths. Its `StateDirectory` persists
`/var/lib/job-radar/seen_jobs.sqlite3`; back up that directory. The supplied unit
does not install the application, create the user, or configure credentials.

The [GitHub Actions workflow](.github/workflows/job-radar.yml) is a fallback:
every 15 minutes, at :07/:22/:37/:52 UTC, every day, plus manual dispatch.
Add repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` and permit
Actions to write repository contents. Hosted cron may be delayed or skipped and
does not provide a five-minute service guarantee. Dependencies and polling also
consume runner time.

Actions commits SQLite state even after a partial polling failure and uploads a
seven-day backup artifact. A failed state push is visible and requires recovery;
the next run does not automatically restore that artifact. Preserve the latest
state before resuming, or previously sent messages can repeat. Frequent binary
database commits grow repository history, especially because source-health
timestamps change on every successful poll. Persistent local storage is the
preferred deployment.

## State, migration and delivery

Stop the old runner before upgrading. Back up the existing database while no
process is writing it; for the default checkout path:

```bash
mkdir -p "$HOME/job-radar-backups"
cp data/seen_jobs.sqlite3 "$HOME/job-radar-backups/seen_jobs.sqlite3.before-upgrade"
```

Back up the configured `JOB_RADAR_DB_PATH` instead when using another location.
Keep backups outside Git. The first normal run creates additional tables and
indexes; it retains the original `seen_jobs` rows and their timestamps. Stable
source IDs and configured `legacy_names` adopt historical display labels.
Do not delete history to test Telegram or automatically replay old exports.

A newly initialized source records its current backlog silently, including an
explicit initialization marker for a valid empty feed. Its later new vacancies
can alert. Use `--review-initial` first to inspect currently open jobs, including
new university sources. `--dry-run` and `--replay --review` also evaluate current
listings read-only; they never enqueue historical alerts.

Normal runs persist observations, snapshots, decisions, rule versions, pending
enrichment and notification outcomes separately. Interrupted evaluations retry;
missing-detail/uncertain-location reviews retry at bounded hourly intervals.
Material changes to rejected jobs trigger another evaluation. Changing keywords
alone does not mass-alert already evaluated history.

Eligible decisions and their outbox messages commit atomically. Confirmed
Telegram success marks delivery; missing credentials, transport failures and
rejected API responses leave messages queued with backoff. Delivery is at least
once: Telegram has no idempotency key, so a lost response after server acceptance
can cause a duplicate. Pending messages survive restarts.

Each cycle attempts at most 20 messages, paced for one chat; adjust with
`--max-alerts`. This includes source incident/recovery notices. `--company` and
`--ats` scope both polling and delivery. A disabled source's pending messages
remain stored. Persistent source failures produce throttled incidents, reminders
and recovery notices; inspect `--status` for last success and next retry.
One-shot runs exit nonzero on partial fetch, evaluation or delivery failures;
the watcher continues polling healthy sources.

## Eligibility and configuration

`config/companies.yaml` contains monitored employers/labs and the preserved
manual application/research backlog. Entries without a verified usable source
remain disabled. Existing email/form instructions and company notes are retained.

Useful per-source fields:

| Field | Meaning |
|---|---|
| `source_id` | Stable identity; retain it when changing a display label or URL |
| `legacy_names` | Historical display labels to adopt during migration |
| `poll_interval_seconds` | Source polling interval, at least 60 seconds |
| `default_country: DE` | Only for a verified German-only source, never a global company board |
| `category` | `industry` or `research` |
| `careers_url`, `status`, `verified_at` | Source provenance and verification state |
| `options` | Adapter-specific extraction, pagination or country-facet settings |

Country eligibility precedes ranking: a German work location must be confirmed.
German-inclusive multi-location jobs can qualify; unknown geography is retained
for review instead of being guessed from employer headquarters. Core robotics
work must appear in the role or actual task evidence. General automation,
mechatronics, department names and company introductions alone do not qualify.
Development/research and deployment/application engineering are separate tracks.

Graduate-level seniority/function checks remain in effect. Doctoral student and
PhD-thesis titles are treated before undergraduate, internship and student-job
exclusions. A research assistant job, E13 salary grade, or mention of a PhD does
not itself establish a funded doctorate. Alerts include available employer/lab,
deadline, employment and funding metadata; verify admission and contract details.

`config/keywords.yaml` provides explainable ranking; `JOB_RADAR_MIN_SCORE`
defaults to 20. A higher score never overrides country or role eligibility.
Conservative duplicate grouping uses requisition/location or strong content
evidence. Uncertain translations remain separate to avoid hiding distinct jobs.

## Sources and practical limits

Adapters cover Personio, Greenhouse, Lever, Ashby, Teamtailor, SmartRecruiters,
SuccessFactors, Workday, Recruitee, Peonity and explicitly configured HTML pages.
See each adapter and the audit for identifier formats and verified extraction
rules. Test a new source through the actual adapter before enabling it.

Paginated sources must complete or fail visibly rather than silently return an
arbitrary slice. Workday uses discovered German country facets when available;
pagination caps and source-specific configuration can still require attention.
Workday CXS and SuccessFactors' career-site RSS are undocumented interfaces.
Malformed feeds, changed HTML/schema and unsupported JavaScript-only pages need
source maintenance. An HTTP 200 response alone is not a valid empty job board.

Research standing calls are labelled **Research opportunity**. Relevant page
content revisions create reviewable new candidates; they are not automatically
claims of newly funded vacancies. Individual vacancies, standing recruitment and
annual PhD programme calls need different deadline/funding interpretation.
Use direct lab sources alongside [EURAXESS](https://euraxess.ec.europa.eu/jobs/search),
[PhDGermany](https://www.daad.de/en/studying-in-germany/phd-studies-research/phd-germany/)
and [academics](https://www.academics.de/stellenanzeigen).

The database is a historical observation/delivery ledger, not proof that all
stored vacancies are still open. Alert-only historical logs cannot measure
missed jobs. No endpoint test sends applications, subscribes to services or
requires a Telegram test message.

## Shareable full diagnostics

```bash
PYTHON_DOTENV_DISABLED=1 TELEGRAM_BOT_TOKEN='' TELEGRAM_CHAT_ID='' \
  .venv/bin/python -m job_radar.diagnose --output /tmp/job-radar-diagnostic.jsonl
```

This checks every enabled listing and attempts enrichment/evaluation of every
job, including rejected jobs. Disabled/manual sources are inventoried, not
requested. It follows the live preparation/enrichment path, records each failure
without abandoning unrelated jobs, and saves JSON lines incrementally. A rate
limit stops that source's remaining detail requests and explicitly marks them
unexamined; other sources continue. It never opens SQLite or sends Telegram.
The report redacts credential-shaped tokens and secret query parameters; it
contains public job text excerpts and the target-company catalog.

This can take substantially longer than a listing healthcheck because thousands
of detail requests may be needed. Progress appears in the terminal. Ctrl+C
retains a partial report. Attach the complete file for review rather than pasting
thousands of lines; an error exit code does not mean the report was lost.
A report helps identify extraction/classification problems but cannot prove
that all bugs or missed vacancies have been discovered.

## Nationwide university/research discovery

Enabled national portals: **academics nationwide** and **DAAD PhDGermany
nationwide**, with complete advertised pagination and detail identity checks.
These supplement direct university/lab and institute sources. They are broad
aggregators, not a guarantee of every university vacancy or immediate employer
publication-time detection. Research stays/programmes are distinguished from
full doctoral employment; Germany and robotics eligibility still apply.

```bash
.venv/bin/python -m job_radar.healthcheck --company nationwide --sample
.venv/bin/python -m job_radar.main --review-initial --company nationwide
PYTHON_DOTENV_DISABLED=1 TELEGRAM_BOT_TOKEN='' TELEGRAM_CHAT_ID='' \
  .venv/bin/python -m job_radar.diagnose --company nationwide \
  --output /tmp/job-radar-nationwide-diagnostic.jsonl
```

The full diagnostic checks hundreds of adverts and is slower than a listing
check. Both new portals baseline silently on their first normal polling run,
so review existing offers first. EURAXESS filtered searches and Academic Positions
returned HTTP 403 to public automated requests and remain disabled; native
email alerts are a manual alternative, not a configured integration.
See [diagnostic review](docs/diagnostic-review.md) and
[national-source verification](docs/nationwide-source-verification.json).
