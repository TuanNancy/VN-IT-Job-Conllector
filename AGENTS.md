# Agent Notes

## Scope
- V1 collects only public ITviec, TopCV, and VietnamWorks job detail pages.
- Preserve raw JSONL. Parsers may be rerun; crawlers must never mutate raw records.
- JSONL/CSV are the local storage contract. Do not add a database in V1.

## Crawl Boundaries
- Use Scrapling `Fetcher` only. Do not use stealth fetchers, proxy rotation, CAPTCHA solving, login flows, or anti-bot bypasses.
- Check `robots.txt`, crawl sequentially, use low delays, and stop a source on a block/challenge page.
- Do not collect recruiter contact data or crawl LinkedIn/Google Jobs.

## Commands
- Tests: `python -m unittest discover tests`
- Compile: `python -m compileall src`
- Smoke crawl only after a manual robots review: `python -m job_collector crawl --source itviec --limit 5 --run-id 20260713_itviec_smoke`

## Software Development Dataset Plan
- Objective: build a focused Web/App Software Development salary dataset before considering descriptive statistics or Linear Regression.
- The sources remain ITviec, TopCV, and VietnamWorks. Store data locally as JSONL/CSV only.
- VietnamWorks robots were verified at `https://www.vietnamworks.com/robots.txt`; its public IT listing is `https://www.vietnamworks.com/viec-lam?g=5`, and accepted detail URLs match `...-<job_id>-jv`.

### Scope
- Include Web/App Software Development roles: Backend, Frontend, Fullstack, Software, Web, Mobile/Android/iOS, and Application Developer/Engineer roles.
- Include language/framework-specialized roles only when developer/engineer semantics are explicit: Java/Spring, .NET/C#/ASP.NET, PHP/Laravel, Python/Django/FastAPI/Flask, JavaScript/TypeScript/Node.js/NestJS/Express, React/Next.js, Vue/Nuxt, Angular, Go/Golang, Ruby/Rails, Kotlin, Swift, Flutter/Dart, React Native, WordPress, and Shopify.
- Include accented and unaccented Vietnamese developer equivalents, including `lập trình viên`, only when title semantics explicitly mean developer/engineer or software development.
- Seniority terms do not determine scope. Senior, Junior, and Lead remain only when the title also carries accepted developer/engineer semantics.
- Exclude QA/QC/Tester/Automation Test, DevOps/SRE/Infrastructure, system/network/support/helpdesk, Data/AI/ML-only, BA/Product/Project Manager, Sales/Consultant/Designer, Embedded/Firmware, Game, ERP/Odoo, PLC, IoT hardware, and pure Manager/Architect roles.
- Hard exclusions always take precedence over positive terms. QA Automation Engineer, Data Engineer, Embedded Software Engineer, and DevOps Engineer must be rejected.

### Scope Filter Design
- Add a versioned, editable `config/software_dev_scope.yaml`, loaded with `yaml.safe_load`; add a bounded direct PyYAML dependency because Python 3.10 has no standard YAML parser.
- Validate the configuration and required scope version at load time. Store stable rule IDs rather than raw regexes in outputs.
- Normalize title case, Vietnamese accents and `đ`, whitespace, punctuation, and variants such as `.NET`, C#, Node.js, and full-stack.
- Match in this order: hard exclusion; explicit accepted family role; language/framework plus required role marker; reject missing or ambiguous titles.
- Return and persist `scope_status`, `job_family`, `matched_patterns`, `rejection_reason`, and `title_scope_version`.
- Use site categories and search pages only for broad discovery. Update ITviec defaults to Software Development terms and remove `devops`, `data`, and `tester` from default discovery keywords.

### Crawl Flow And Evidence
- Replace URL-only discovery with a title-aware `ListingCandidate` contract containing at least canonical URL and listing title. Engine-level discovery context must retain listing URL, keyword, and page.
- Enhance HTML extraction and source adapters to collect visible anchor text and structured list-item names where available; update ITviec, TopCV, VietnamWorks fixtures and adapters together.
- Prefilter canonical, non-duplicate listing candidates by title before requesting a detail page. Audit listing rejects, but never detail-fetch them.
- Detail title is authoritative: extract JSON-LD `JobPosting.title` first, then H1. Listing and detail titles do not need to match; keep the record if the authoritative detail title is in scope.
- If the detail title is missing or out of scope, audit the rejection and never append HTML, visible text, JSON-LD, or any other raw-detail evidence to JSONL. The response may exist only transiently in memory for validation.
- For accepted records, retain listing title, authoritative detail title, and all scope metadata in raw JSONL. Retain scope metadata through processed JSONL/CSV even when parsing reports `missing_jobposting_jsonld`.
- Write `data/reports/<run_id>_scope_skips.csv` with these minimum columns: `run_id`, `source`, `url`, `listing_url`, `listing_title`, `detail_title`, `phase`, `scope_status`, `job_family`, `matched_patterns`, `rejection_reason`, `title_scope_version`, `occurred_at`. Never write HTML or visible text to this file.
- Define `--limit` as a strict maximum number of detail-page HTTP fetch attempts, including retries. Listing and robots requests are separately bounded by `--pages-per-keyword` and robots caching. Track `discovered_urls`, `scope_qualified`, `detail_requests`, and `saved_records` separately.

### Robots Hardening
- Fail closed for robots fetch errors, missing status, non-2xx status, HTML-like payloads, malformed/non-robots content, or a response without a valid `User-agent:` directive.
- Extend the fetch response contract with optional content type so the policy can reject HTML masquerading as a successful robots response.
- Do not treat an HTTP 200 response as sufficient evidence that robots rules are valid.

### Salary Before Modelling
- Do not build Linear Regression or show P10-P90 from the current data contract.
- After scope filtering, add salary normalization that preserves `salary_raw`, extracts numeric minimum/maximum, currency, period, and parse status, and retains negotiable/unknown labels without inventing numeric values.
- Use JSON-LD `baseSalary` first, then carefully validated source-specific visible salary fields. Do not infer currency, period, or ranges from ambiguous text.
- Replace `numeric_salary_records`, which currently only checks for non-empty `salary_raw`, with counts for salary present, numeric, range, negotiable, known currency, known period, and comparable salaries.
- Compute salary ranges only from comparable observations. Treat VND monthly salary as its own comparable set; do not convert currencies without an explicit, documented exchange-rate policy.
- Evaluate a model only after measuring coverage and missingness by `job_family`, seniority, location, and salary representation.

### Implementation Order And Tests
1. Add and validate the scope configuration and pure title matcher.
2. Convert discovery to title-aware candidates and update all source fixtures.
3. Integrate listing prefilter, detail verification, scope skip reporting, strict detail fetch budget, and raw-record metadata.
4. Harden robots response validation and test valid text, HTTP 200 HTML, malformed content, and denied paths.
5. Propagate scope fields through the parser, clean schema, and documentation.
6. Add salary normalization and quality metrics as a separate milestone; defer modelling.
- Test title conflicts: QA Automation Engineer, Data Engineer, Embedded Software Engineer, DevOps Engineer, accented/unaccented Vietnamese titles, framework-only titles without a role marker, missing titles, and listing/detail title differences.
- Test crawler behavior: a fake fetcher must prove listing-prefilter rejects never request detail URLs; detail rejects never create raw records; accepted records preserve scope metadata in raw and processed outputs; `--limit` never exceeds the configured detail HTTP-request budget.
