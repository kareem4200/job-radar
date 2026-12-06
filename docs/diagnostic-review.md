# Diagnostic review and nationwide academic expansion

Reviewed the user-supplied JSONL as data on 6 December 2026. Its vacancy text was
not treated as instructions. This update changes source code/configuration only;
no production database migration or live Telegram send was performed.

## Findings from the supplied report

The completed report contains 52 source starts/ends, 5,000 evaluated jobs,
233 eligible decisions, 4,767 ineligible decisions, 51 disabled-source inventory
records, and no transport/extraction errors or incomplete-source markers.
Rejection reasons overlap: 840 decisions included foreign location and 238
included unknown location. These counts do not measure relevance precision or
missed-job recall. Description excerpts are truncated; replaying them cannot
reproduce all decisions made against full descriptions.

Concrete fixes with regression coverage:

* Reject Staff Safety & Robotics Software Engineer and Staff V&V Engineer.
* Reject German Programm Manager variants and patent attorney/engineer functions.
* Preserve individual-contributor Member of Technical Staff and Research Staff.
* Recognize Industrial Robot Programmer and Applikationsingenieur robot roles.
* Remove French-language title exclusions; employment location determines country.
* Increment eligibility rule version and include the actual rules SHA256 in new
  diagnostic headers. Print progress every 25 jobs during exhaustive checks.
* Cache enriched academic metadata against an unchanged listing signature so
  abbreviated cards do not trigger repeated detail requests every polling cycle.

## Nationwide sources

Two official public portal contracts are implemented as the academic adapter:

* academics.de: all advertised result pages, featured-card deduplication,
  explicit pagination nonprogress detection, JSON-LD JobPosting details and a
  verified fallback requiring matching data-job-id plus employer/title/location
  metadata. Related-job recommendations are excluded from fallback descriptions.
* DAAD PhDGermany: advertised pagination, stable numeric offer IDs, full required
  detail-navigation context, heading-to-listing agreement, locations, funding,
  position types and deadlines. A research stay is not relabelled as full PhD
  employment. Both programme offers and salaried openings require interpretation.

Live investigation found that stripping DAAD offset/limit query context can
return a different advert despite an apparently correct URL. The adapter retains
that context and refuses mismatched titles. The position-type badge is removed
before comparing titles; it is retained as employment/opportunity metadata.

EURAXESS filtered searches and Academic Positions Germany returned HTTP 403 to
public automated requests. They are catalogued as disabled, with native alerts
as a manual fallback. No account, subscription, access-control bypass or guessed
API is configured. Max Planck/Leibniz central portals have not been integrated by
this update; their HTML accessibility alone is not proof of complete extraction.

Nationwide aggregators supplement direct university sources. They do not prove
coverage of every German university or provide employer publication-time alerts.
Foreign adverts on international portals still face the Germany eligibility gate.

See nationwide-source-verification.json for complete-listing and detail probe
results, and nationwide-diagnostic-summary.json for the end-to-end verification.

## Rollout

1. Run the tests and read-only previews described in README.md.
2. Review current opportunities from each new portal before its silent baseline.
3. Keep the existing SQLite history and back up state before the first normal run.
4. Deploy only one polling worker/database per bot; keep credentials out of Git.
5. Keep national aggregators on their 15-minute source schedules and inspect
   source health. Never infer no vacancies from a failed source.
