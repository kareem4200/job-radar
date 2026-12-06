# Current follow-up

The diagnostic follow-up adds academics and DAAD PhDGermany as nationwide
academic sources: 107 catalog entries, 54 enabled. EURAXESS filtered search
and Academic Positions remain disabled after HTTP 403 probes. See
[diagnostic review](diagnostic-review.md) and
[nationwide verification](nationwide-source-verification.json).
The original audit below records the earlier 52-source update.

# Germany robotics source audit

Final integration verification: **52 enabled sources passed their actual adapters, with zero source errors** on 6 December 2026. Paginated boards were fetched completely, including 131 German TRUMPF jobs and 454 German Airbus jobs. Every nonempty source had a detail/enrichment sample; all six Aeon, all four SAFELOG and all three Carrybots detail pages were checked. See [final adapter results](verified-sources.json). The discovery tables below retain initial endpoint/first-page observations, which are distinct from these final adapter counts.

The catalog now contains 103 entries: all 74 original entries plus 29 additions. NODE Robotics was repaired and enabled on its verified Personio `.com` board. Existing manual-application entries and research comments remain intact. Broken or unverified upstream sources remain visibly disabled; no guessed endpoint is enabled.

Verified on **6 December 2026** using unauthenticated public HTTP requests. Counts are snapshots, not confirmation that each vacancy remains unfilled. No applications, subscriptions, Telegram sends, credential reads or production-database writes were performed by this audit.

## Which sources were actually verified?

### Takeaway

All 31 previously enabled endpoints returned parseable XML/JSON. Historical Workday/SuccessFactors failures therefore need retry, cooldown and source-health handling; their current domains are not uniformly broken. Paginated-source probes sampled the first page and do not prove complete coverage.

### Cited findings

| Existing company | Adapter | Observed jobs | Verification |
|---|---|---:|---|
| Wandelbots | personio | 8 | [HTTP 200, schema valid](https://wandelbots.jobs.personio.de/xml?language=en); complete endpoint response |
| Filics | personio | 14 | [HTTP 200, schema valid](https://filics.jobs.personio.de/xml?language=en); complete endpoint response |
| Magazino | personio | 12 | [HTTP 200, schema valid](https://magazino.jobs.personio.de/xml?language=en); complete endpoint response |
| Unchained Robotics | personio | 7 | [HTTP 200, schema valid](https://unchained-robotics-gmbh.jobs.personio.de/xml?language=en); complete endpoint response |
| fruitcore robotics | personio | 8 | [HTTP 200, schema valid](https://fruitcore-robotics-gmbh.jobs.personio.de/xml?language=en); complete endpoint response |
| cellumation | personio | 4 | [HTTP 200, schema valid](https://cellumation.jobs.personio.de/xml?language=en); complete endpoint response |
| Gestalt Robotics | personio | 0 | [HTTP 200, schema valid](https://gestalt-robotics.jobs.personio.com/xml?language=en); complete endpoint response |
| Synapticon | personio | 18 | [HTTP 200, schema valid](https://synapticon.jobs.personio.com/xml?language=en); complete endpoint response |
| sewts | personio | 14 | [HTTP 200, schema valid](https://sewts.jobs.personio.de/xml?language=en); complete endpoint response |
| Hive Robotics | personio | 4 | [HTTP 200, schema valid](https://hive-robotics.jobs.personio.com/xml?language=en); complete endpoint response |
| Franka Robotics | personio | 2 | [HTTP 200, schema valid](https://franka-robotics.jobs.personio.de/xml?language=en); complete endpoint response |
| Blickfeld | personio | 5 | [HTTP 200, schema valid](https://blickfeld.jobs.personio.de/xml?language=en); complete endpoint response |
| Sereact | ashby | 45 | [HTTP 200, schema valid](https://api.ashbyhq.com/posting-api/job-board/sereact); complete endpoint response |
| RobCo | ashby | 33 | [HTTP 200, schema valid](https://api.ashbyhq.com/posting-api/job-board/robco); complete endpoint response |
| NEURA Robotics | ashby | 417 | [HTTP 200, schema valid](https://api.ashbyhq.com/posting-api/job-board/neura-robotics-gmbh); complete endpoint response |
| Navflex | ashby | 1 | [HTTP 200, schema valid](https://api.ashbyhq.com/posting-api/job-board/navflex); complete endpoint response |
| Apex.AI | lever | 0 | [HTTP 200, schema valid](https://api.lever.co/v0/postings/apex-ai?mode=json); complete endpoint response |
| Helsing | greenhouse | 173 | [HTTP 200, schema valid](https://boards-api.greenhouse.io/v1/boards/helsing/jobs?content=true); complete endpoint response |
| ARX Robotics | greenhouse | 44 | [HTTP 200, schema valid](https://boards-api.greenhouse.io/v1/boards/arxroboticsgmbh/jobs?content=true); complete endpoint response |
| Agile Robots | greenhouse | 72 | [HTTP 200, schema valid](https://boards-api.greenhouse.io/v1/boards/agilerobotsse/jobs?content=true); complete endpoint response |
| Korial (Energy Robotics) | teamtailor | 0 | [HTTP 200, schema valid](https://careers.korial.com/jobs.rss?per_page=200); complete endpoint response |
| Bosch Rexroth (Bosch Group) | smartrecruiters | 100 | [HTTP 200, schema valid](https://api.smartrecruiters.com/v1/companies/BoschGroup/postings?limit=100&country=de); first page; total 793 |
| Continental | smartrecruiters | 100 | [HTTP 200, schema valid](https://api.smartrecruiters.com/v1/companies/Continental/postings?limit=100&country=de); first page; total 127 |
| DLR | successfactors | 337 | [HTTP 200, schema valid](https://jobs.dlr.de/sitemal.xml); complete endpoint response |
| SICK AG | successfactors | 160 | [HTTP 200, schema valid](https://jobs.sick.com/sitemal.xml); complete endpoint response |
| Fraunhofer IPA | successfactors | 729 | [HTTP 200, schema valid](https://jobs.fraunhofer.de/sitemal.xml); complete endpoint response |
| TRUMPF | workday | 20 | [HTTP 200, schema valid](https://trumpf.wd3.myworkdayjobs.com/wday/cxs/trumpf/TRUMPF_Graduates_and_Professionals/jobs); first page; total 329 |
| Airbus | workday | 20 | [HTTP 200, schema valid](https://ag.wd3.myworkdayjobs.com/wday/cxs/ag/Airbus/jobs); first page; total 2000 |
| KUKA | successfactors | 213 | [HTTP 200, schema valid](https://jobs.kuka.com/sitemal.xml); complete endpoint response |
| Festo | successfactors | 131 | [HTTP 200, schema valid](https://jobs.festo.com/sitemal.xml); complete endpoint response |
| Schaeffler / Vitesco | successfactors | 689 | [HTTP 200, schema valid](https://jobs.schaeffler.com/sitemal.xml); complete endpoint response |

Workday exposes German country facets. TRUMPF nests locationCountry under locationMainGroup. Discover these at runtime rather than hardcoding tenant UUIDs. Unfiltered Airbus reported total 2,000, so a first-500 slice is insufficient. [TRUMPF](https://trumpf.wd3.myworkdayjobs.com/wday/cxs/trumpf/TRUMPF_Graduates_and_Professionals/jobs), [Airbus](https://ag.wd3.myworkdayjobs.com/wday/cxs/ag/Airbus/jobs).

SuccessFactors responses can be large: DLR approximately 7.28 MB, Fraunhofer 6.45 MB, Schaeffler 5.84 MB. A low generic body-size cap would truncate valid feeds. [DLR](https://jobs.dlr.de/sitemal.xml), [Fraunhofer](https://jobs.fraunhofer.de/sitemal.xml), [Schaeffler](https://jobs.schaeffler.com/sitemal.xml).

| New or repaired candidate | German location | Verified source | Observed jobs |
|---|---|---|---:|
| NODE Robotics | Stuttgart | [personio](https://node-robotics-gmbh.jobs.personio.com/xml?language=en) | 3 |
| Intrinsic | Munich; global board | [greenhouse](https://boards-api.greenhouse.io/v1/boards/intrinsicrobotics/jobs?content=true) | 17 |
| arculus | Munich | [personio](https://arculus.jobs.personio.com/xml?language=en) | 2 |
| idealworks | Munich | [personio](https://idealworks.jobs.personio.com/xml?language=en) | 10 |
| goodBytz | Hamburg | [personio](https://goodbytz.jobs.personio.de/xml?language=en) | 16 |
| Ubica Robotics | Bremen | [personio](https://ubica-robotics.jobs.personio.com/xml?language=en) | 6 |
| Circus | Munich, Hamburg; global board | [personio](https://circus.jobs.personio.com/xml?language=en) | 10 |
| SYNAOS | Hannover; Germany remote | [personio](https://synaos-gmbh.jobs.personio.com/xml?language=en) | 5 |
| Auterion | Munich; global board | [greenhouse](https://boards-api.greenhouse.io/v1/boards/auterion/jobs?content=true) | 28 |
| Quantum Systems | Gilching, Wessling; global board | [recruitee](https://career.quantum-systems.com/api/offers/) | 217 |
| Gessmann | Leingarten, Baden-Württemberg | [peonity](https://gessmann.peonity.io/api/v1/public/jobboards/gessmann/jobs) | 11 |

NODE’s identifier is correct, but its working Personio host is .com, not the default .de. [Official careers](https://node-robotics.com/career), [XML](https://node-robotics-gmbh.jobs.personio.com/xml?language=en).

Gessmann’s own widget exposes a public Peonity API. Detail payloads contain HTML descriptions and structured German locations. Shareable employer-page links use ?job=<slug>. [Official page](https://www.gessmann.com/de/karriere-bei-gessmann-jobs-ausbildung-studium/offene-stellen/), [public list](https://gessmann.peonity.io/api/v1/public/jobboards/gessmann/jobs), [widget script](https://gessmann.peonity.io/static/widget/peonity-jobboard.js).

Quantum Systems has 217 offers, 162 with a German location in this response. Country remains a per-job rule. [Offers API](https://career.quantum-systems.com/api/offers/).

### Inferences

- Prefer employer feeds over third-party daily digests, with job-level country, role and seniority checks.
- German offices are not proof that every remote/global-board role can be employed in Germany.
- Verified sources expand beyond Munich/Berlin into Hamburg, Bremen, Hannover and Leingarten; HTML/research candidates add Braunschweig, Bonn, Freiburg and Darmstadt.

### Gaps

- Endpoint/schema validation must be followed by application-adapter smoke tests; adapter_probe_pending records the distinction in source-audit.json.
- Schema-valid empty feeds may be stale employer accounts. Compare their official career links and track last success.

## Which HTML and research sources can be monitored?

### Takeaway

Require verified job-link patterns, explicit empty markers or clearly labelled standing opportunities. Generic HTML 200 responses are insufficient evidence of an empty job board.

### Cited findings

| Source | Observed contract | Notes |
|---|---|---|
| [Aeon Robotics](https://www.aeonrobotics.com/careers.html) — Braunschweig | Job-link regex; 6 links | Listing and marker verified; detail adapter must be smoke-tested. |
| [SAFELOG](https://www.safelog.de/unternehmen/) — Markt Schwaben | Job-link regex; 4 links | Listing and marker verified; detail adapter must be smoke-tested. |
| [Nature Robots](https://naturerobots.com/en/jobs/) — Osnabrück | Job-link regex; explicit empty marker | Explicitly empty currently; PDF detail support is implemented and verified on Carrybots. Future source-specific layouts remain guarded. |
| [Neobotix](https://www.neobotix-robots.com/de/jobs/index.html) — Heilbronn | Job-link regex; explicit empty marker | Currently explicitly empty; historically PDF advertisements. |
| [University of Bonn Humanoid Robots Lab](https://www.hrl.uni-bonn.de/jobs/application) — Bonn | Standing opportunity: PhD|doctoral | One advertisement describes two funded posts; no individual job URLs. Grouped standing call, not two asserted unique vacancy IDs. |
| [University of Freiburg Robot Learning Lab](https://rl.informatik.uni-freiburg.de/open-positions) — Freiburg | Standing opportunity: We are seeking highly motivated PhD | Listing and marker verified; detail adapter must be smoke-tested. |
| [University of Bonn Autonomous Intelligent Systems](https://www.ais.uni-bonn.de/jobs.html) — Bonn | Standing opportunity: fully funded PhD | Standing call; embedded 2018 PDF and old salary estimates must not be presented as current vacancies/pay. |
| [TU Darmstadt Intelligent Autonomous Systems](https://www.ias.informatik.tu-darmstadt.de/index.php/Main/OpenPositions) — Darmstadt | Standing opportunity: openings for top PhD|PH\.D\. STUDENTS | Standing call; employment funding and project to verify individually. |
| [R3 Robotics](https://r3robotics.jobs.personio.com/) — Karlsruhe; Luxembourg | Job-link regex; 13 links | Official current r3robotics.ai/careers links this new board. XML404; HTML listings200. Generic adapter detail/country parsing must be validated before enabling. |
| [Carrybots](https://www.carrybots.de/de/unternehmen) — Karlsruhe | Strict `/file_download/<digits>/<filename>.pdf` job links; visible `Stellenangebot` marker | Actual HTMLAdapter verified 3 listings and all 3 PDF details; Karlsruhe confirmed in each PDF. |

[Aeon Robotics](https://www.aeonrobotics.com/jobs/robotic_software.html) explicitly accepts graduates or experienced applicants for robot software work starting January 2027 or agreement. It covers locomotion, learned manipulation, teleoperation and ROS 2. Very good German is required. Monitor its [career list](https://www.aeonrobotics.com/careers.html), which also links five other roles.

[Bonn Humanoid Robots Lab](https://www.hrl.uni-bonn.de/jobs/application) advertises two funded doctoral posts, 100% TV-L E13, early-2027 start, until filled. Treat one page as a grouped advertisement unless individual requisition identities become available. [Freiburg Robot Learning](https://rl.informatik.uni-freiburg.de/open-positions) advertises doctoral/postdoctoral recruitment in robot learning and embodied AI; the combined advertised grades do not mean every doctoral candidate receives E14.

[Bonn AIS](https://www.ais.uni-bonn.de/jobs.html) and [Darmstadt IAS](https://www.ias.informatik.tu-darmstadt.de/index.php/Main/OpenPositions) publish standing doctoral calls. They are opportunities for review, not independently guaranteed funded admissions for a specific project. Bonn’s embedded 2018 PDF and old numeric salary estimates must not be treated as fresh adverts/current pay. Darmstadt requires its application portal rather than emailed applications.

Discovery portals complement lab feeds: [EURAXESS](https://euraxess.ec.europa.eu/jobs/search), [DAAD PhDGermany](https://www.daad.de/en/studying-in-germany/phd-studies-research/phd-germany/), [academics.de](https://www.academics.de/stellenanzeigen), [Academic Positions Germany](https://academicpositions.com/jobs/country/germany), [Max Planck](https://www.mpg.de/jobboard). No undocumented RSS/API is asserted here.

### Inferences

- Distinguish industry jobs, funded doctoral vacancies, research jobs with doctoral opportunities and annual programme calls.
- Standing calls belong in initial review, without repeated alerts for unrelated footer changes. They cannot provide vacancy-by-vacancy immediacy when the lab publishes no individual identities.
- Initialize empty sources explicitly so a first future opening is alerted rather than silently re-baselined.

### Gaps

- Nature Robots and Neobotix explicitly have no open jobs currently; historical advertisements are PDFs. Generic PDF extraction is now implemented and live verified on all three Carrybots adverts. Future source-specific layout remains guarded at fetch time.
- R3’s official new Personio HTML board has 13 job links, while old and new XML routes return 404. Validate HTML detail/country extraction before enabling; the board mixes Karlsruhe and Luxembourg. [Current official careers](https://r3robotics.ai/careers).
- Latest IMPRS-IS November 15 and ELLIS October 31 deadlines were past at audit date. Watch future programme cycles rather than presenting these as open calls. [IMPRS-IS](https://imprs.is.mpg.de/application), [ELLIS](https://ellis.eu/news/ellis-phd-program-call-for-applications-2026).

## Which candidates remain manual or blocked?

### Takeaway

Preserve every existing manual-application entry and comment. Report broken upstream sources truthfully: this project cannot repair an employer’s TLS, DNS, authentication or unpublished feeds.

### Cited findings

| Candidate | Observed state | Treatment |
|---|---|---|
| [German Bionic](https://german-bionic.jobs.personio.de/xml?language=en) — Augsburg | HTTP 404 | Official current about page still links broken Personio board; no verified replacement. Keep disabled; acquisition does not establish defunct business. |
| [Daedalus](https://daedalus.jobs.personio.de/xml?language=en) — Karlsruhe | HTTP 404 | Both .de/.com XML404; official .de site has DNS/certificate failures in this environment. No safe verified replacement; preserve existing manual note. |
| [Micropsi Industries](https://www.micropsi-industries.com/careers) — Berlin | HTTP 403 | Public careers blocked; no verified alternate source. |
| [Olive Robotics](https://olive-robotics.com/company/career/) — Ottobrunn | HTTP TLS/network failure | TLS certificate expired; do not disable certificate validation to include source. |
| [Plim Robotics (formerly Devanthro)](https://www.plim.com/careers) — Munich | HTTP 200 | Verified robotics employer/open-application page, no named open vacancies or job links; manual/watchlist. |
| [Angsa Robotics](https://angsa-robotics.com/en/career/) — Munich | HTTP 200 | Contradictory explicit no-open-positions and template job cards; do not enable unverified jobs. |
| [HD Vision Systems](https://www.hdvisionsystems.com/en/company/careers/) — Heidelberg | HTTP 200 | Official careers currently open-application/contact only; manual/watchlist. |
| [United Robotics Group](https://jobs.unitedrobotics.group/en) — Bochum/Bremen | HTTP 200 | Official HRworks board explicitly no vacancies but privacy warning; no reliable parser integration verified. |
| [MetraLabs](https://www.metralabs.com/) — Ilmenau | HTTP 200 | Official active autonomous robot manufacturer; no careers route found; guessed /karriere/404. Watchlist. |
| [ArtiMinds Robotics](https://www.artiminds.com/company/career/) — Karlsruhe | HTTP 503 | Official careers503; JOIN public company board no openings; watchlist. |
| [NAiSE](https://naise.eu/company/) — Stuttgart | HTTP 200 | Official current inline job cards; no independent detail links found; manual/watchlist pending card parser. |
| [3D.aero](https://3d-aero.com/karriere/) — Hamburg | HTTP 200 | Careers200 but jobs behind external-service consent/embedded widget. No verified listing feed. |

German Bionic’s current official [about/careers page](https://www.germanbionic.com/de/about) still links the old Personio board; the XML returned 404. This does not establish that the business is defunct.

Daedalus identity must remain Karlsruhe precision manufacturing. Both Personio regions returned 404; the official .de site had DNS or TLS hostname failures, and its indexed Webflow subdomain failed DNS. No trustworthy replacement was found. Do not substitute similarly named US industrial, Dutch aviation or Chinese AI businesses. [Historical official careers](https://webflow.daedalus.de/karriere), [old XML](https://daedalus.jobs.personio.de/xml?language=en).

[MetraLabs](https://www.metralabs.com/) is a verified Ilmenau AMR manufacturer, but no working careers route was found. [Carrybots](https://www.carrybots.de/de/unternehmen) in Karlsruhe exposes three current PDF job links. All three now pass actual HTMLAdapter listing and pypdf detail extraction: ROS robot software (1,175 text characters), mobile-robot commissioning (1,408), and ERP internship (1,362). Every PDF confirms Karlsruhe. Role eligibility remains separate: the internship should be rejected and commissioning belongs to deployment/service routing.

### Inferences

- Manual-apply companies remain useful leads without a pollable ATS. Preserve emails, URLs and research notes.
- Verified emptiness is preferable to scraping template jobs: Angsa explicitly says no positions while also rendering sample cards.
- Unverified must be a visible source state, not a successful-monitoring claim.

### Gaps

- Manual/unsupported entries were preserved, rather than automatically reclassified; no application was sent.
- ArtiMinds, Micropsi and Olive need later upstream/public-access rechecks. Authentication, access blocks and certificate validation were not bypassed.

Carrybots adapter verification used the strict `https://www.carrybots.de/file_download/<digits>/<filename>.pdf` path contract and visible `Stellenangebot` marker. Unrelated company-terms PDFs under `/files/` are excluded. All three title/location/content checks passed; no production state or notifications were touched.
