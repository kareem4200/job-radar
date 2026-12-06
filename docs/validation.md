# Current diagnostic follow-up

The supplied 5,000-job diagnostic was reviewed and additional eligibility fixes
were regression-tested. The current suite passes 218 tests. Two nationwide
academic sources are now enabled: academics and DAAD PhDGermany. See
[follow-up review](diagnostic-review.md) and
[national diagnostic summary](nationwide-diagnostic-summary.json).
The validation record below describes the earlier migration/source update.

# Validation of the updated tracker

Verified on 6 December 2026 in the project workspace.

* 195 automated tests passed, including captured-log eligibility regressions,
  country precedence, doctoral/student classification, full pagination, source
  retry/caching, HTML title contracts, generated PDF extraction, additive
  migration, interrupted enrichment, confirmed delivery, source incidents,
  aliases, empty-board initialization and read-only previews.
* All 52 enabled sources passed live checks through their actual adapters, with
  no database access or Telegram requests. Paginated sources were fully read.
  Nonempty sources were sampled with detail enrichment; all current Aeon,
  SAFELOG and Carrybots details were checked. Exact results, counts, URLs and
  eligibility decisions are in [verified-sources.json](verified-sources.json).
* Workday fetched 131 German TRUMPF postings and 454 German Airbus postings.
  Live testing exposed later pages returning total=0 despite containing jobs;
  the corrected adapter retains initial totals and observed country-facet counts.
* Migration ran against a temporary copy of the real SQLite database. All
  11,029 original rows remained; 29 sources with existing history were adopted
  without queuing historical alerts. The production database hash stayed equal
  before and after the test. Its tracked file remains unchanged.
* All 74 original company entries remain (two misleading labels have explicit
  migration aliases). All 308 original company research-comment lines remain.
  The only originally disabled source enabled by this update is NODE Robotics,
  whose Personio .com feed was independently tested. Manual routes remain intact.
* Catalog: 103 entries, 52 enabled; 29 additions cover industry and university
  sources plus documented watchlists. Enabled does not mean a suitable vacancy
  is currently available: some verified boards are empty.
* Poetry dependency/lock validation and Git whitespace checks passed. The
  project's existing Poetry metadata format produces deprecation warnings.

No live Telegram message was sent; delivery success, failure, rate limiting,
invalid responses and lost-response uncertainty were tested with mocks. No
system service was installed, GitHub workflow deployed, application submitted,
subscription created or production migration executed.

External interfaces can change after verification. Daedalus, German Bionic and
other blocked/unverified sources are documented rather than falsely enabled.
Continuous deployment still requires the dedicated host/user/environment setup
in the [README](../README.md). Instant publication-time delivery and exactly-once
Telegram delivery are not guarantees of a polling/outbox architecture.
