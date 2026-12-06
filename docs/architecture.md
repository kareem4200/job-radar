# Requirements and architecture

## Scope and evidence

Germany employment only; industry engineering and robotics research, including
doctoral employment and research jobs with doctoral opportunities. Preserve
robotics deployment/application engineering, but identify that track separately.
The existing graduate-level experience target remains in effect. Generic
automation, company introductions and department names do not establish robotics
work. Do not equate any research assistant job with a funded doctorate.

The three supplied Telegram exports span 7 September–26 November 2026:
207 real alerts, one test alert, 69 error summaries and 107 source failures.
At least 39 real alerts were explicitly outside Germany. Alert-only exports
cannot establish recall or verify silent sources. Daedalus accounted for 46
failures in the first two exports and German Bionic for eight. TRUMPF delivered a
German robotics PhD; relevant examples at Franka, Magazino and Wandelbots include
the word automation. These are regression requirements, not blacklist additions.
The IPA Physical AI vacancy was already alerted on 15 September: publication
dates may change without creating a new vacancy.

## Pipeline

```
verified public feed / career page
    -> normalize identity, locations, employer, dates and role text
    -> durable observation and retryable enrichment
    -> independent country / role / seniority / robotics-work gates
    -> persisted evaluation, evidence and rule version
    -> atomic notification outbox
    -> confirmed Telegram delivery, or durable retry
```

Country is resolved from structured employment locations first, then explicit
country/city evidence. A company headquarters is never country evidence. Unknown
locations remain visible for review and must be enriched before alerting.
Multiple locations remain eligible when a German option is confirmed. Source
country defaults are only appropriate for explicitly verified German-only lab
or local career pages, never international company boards.

Adapters share bounded HTTP retries, sessions and rate-limit errors. Pagination
must be complete or fail visibly; malformed feeds must not initialize a source
as empty. Each source has a polling interval and durable failure cooldown.
Source incidents/reminders/recoveries replace repeated per-poll error messages.
Static HTML sources require verified extraction rules and explicit active/empty
markers; an arbitrary HTTP 200 is not verification.

The SQLite schema is extended additively. Existing seen_jobs rows are adopted
as history and never mass-alerted again. Source identity is independent of its
display label. Initialization is explicit even after a valid empty feed, so the
first subsequently published job can alert. Observed, evaluated, queued and
delivered are independent states. Missing details and failed sends are retried.
First-source baselines are silent; current vacancies can be reviewed explicitly
without sending or changing the database.

## Consequences and limits

* Strict geography improves precision but unknown locations require review.
  Details and source-health reports make this loss of certainty visible.
* Higher relevance thresholds alone cannot fix geography, seniority or role
  function. Explainable gates precede ranking; PhD student/thesis titles are
  treated before undergraduate/student exclusions.
* Conservative variant grouping requires strong identity/content evidence.
  Similar titles at different sites or different known requisitions stay distinct.
  Uncertain translations are retained to avoid hiding separate opportunities.
* Telegram has no transactional idempotency key. A message accepted immediately
  before a connection loss can be retried and duplicated. Delivery is durable
  at-least-once, not an exactly-once guarantee.
* Polling cannot guarantee publication-time delivery. Continuous polling on a
  persistent host provides the documented interval plus provider/network/send
  latency. GitHub Actions cron is a delayed fallback, not an instant service.
* Responses, snapshots and decisions grow the SQLite file. The continuously
  running service should use a persistent local volume with backups. The Actions
  fallback retains repository-backed state and serializes workflow executions.
* No worker deployment, service installation, secret changes or Telegram test
  messages are part of repository verification.

## Acceptance checks

Preserve legacy history and every manual-application YAML note; reject foreign
roles regardless of score; keep German multi-location opportunities and genuine
robotics automation roles; retain doctoral student titles; reject observed
leadership/dual-study/data-operations false positives; retry enrichment/delivery;
recognize a valid empty initial board; isolate failing sources; expose last
success/cooldown; preview existing openings read-only; verify sources before
enabling; test migrations against a copy, never the tracked production database.

The source audit records verified feeds, empty boards, manual routes and blocked
or unresolved domains separately. A verified domain is not a guarantee of an open
graduate vacancy or future endpoint availability.
