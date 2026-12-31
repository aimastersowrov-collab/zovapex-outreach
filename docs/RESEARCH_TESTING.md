# Testing website research

## What the automated tests prove

They run the real visitor service and a real Chromium against small local websites with known faults (`apps/api/tests/website.py`, names ending in `.test`). They prove that the rules, the refusals, the safety limits and the storage behave as written. **They do not prove that reports about real business websites are right.**

## Limits of the development environment

The cloud container used for development allows only package registries and a few documentation sites, so:

| Not possible there | Where it is done |
|---|---|
| Opening real business websites | *Live research* workflow |
| Building the visitor image (Debian's package server is blocked) | CI, job `images` |
| Starting Chromium's sandbox (the container runs as root) | CI, job `images`, and *Live research* |

## Live research workflow

`.github/workflows/live-research.yml` starts only by hand. It builds the production visitor image, runs it with its sandbox and the read-only settings from `docker-compose.yml`, creates a disposable database, and researches each address through the real API, job and database.

1. On GitHub, open **Actions → Live research → Run workflow**.
2. Enter one or more website addresses, separated by spaces. The input and the log are public, so do not enter clients or prospects.
3. Read the log. For each website it lists the pages, every finding with evidence, and everything not tested. Lines starting with `second look` come from a separate plain request, to compare with the report.

The run fails if a job fails, a finding has no evidence, a check is missing or a screenshot is missing. It does not fail because a website refuses the visit. That is a valid result.

### Plan

| Step | Websites | Passes when |
|---|---|---|
| 1 Smoke | `https://example.com` | Report completes |
| 2 Real businesses | At least 5 public websites, Australia first, then another country | No crash; refusals are named; no reported problem is contradicted by the second look |
| 3 By hand | 10 small local businesses, as customers would research | A person opens each website on a phone and marks every finding right, wrong or unclear. Target: at most 5% wrong |
| 4 Repeat | Step 2 again on another day | The same problems, apart from real changes and speed |

Results are recorded below. Until steps 1 and 2 have passed, research must not be described as working on real websites. Until step 3 is done, its accuracy is unknown.

## Results

### 31 December 2026: steps 1 and 2 passed, steps 3 and 4 open

`example.com` and 13 business addresses, from GitHub's servers in the production image with the sandbox on.

| Outcome | Websites |
|---|---|
| Report completed (7) | Australia: Ultra Tune, Hairhouse, Poolwerx, Bakers Delight. USA: Mr. Rooter. UK: Pimlico Plumbers. Germany: Fielmann |
| Refused with code 403, reported as unreadable (3) | Australia: Jim's, Pacific Smiles Dental, mycar |
| No answer or no such domain, reported as unreadable (3) | fantasticservices.com.au, laser.co.nz, hirerush.com.au |

On the last run of each website, every "no main heading" finding we compared was confirmed by the second look. The other findings were only read for plausibility.

The first runs produced wrong or misleading results, which local test websites had not shown. Each is fixed and has a test:

| Wrong result | Cause |
|---|---|
| No social profile, reviews or enquiry option (Hairhouse) | Only the first 400 links were read, so a huge menu hid the footer |
| Page without a main heading (Mr. Rooter) | The heading exists but is hidden on phones |
| Footer year taken from a Google map (Ultra Tune) | Any © line counted |
| "Sign In or Sign Up" as the next step (Mr. Rooter) | "Sign up" counted as reaching the business |
| Contact lenses as the contact page (Fielmann) | "Kontaktlinsen" starts like "Kontakt" |
| Account form judged as an enquiry form (Bakers Delight) | Account pages were not recognised |

Known weaknesses:

- These are large companies. Small local businesses, the real target, are untested.
- 3 of 10 reachable websites refused us. Some block data centres, so the share can differ on other hosting.
- Speed varied between runs, for example 4.4 and 5.4 seconds on Ultra Tune, and pages that build themselves late can give a different answer on another visit.
- Service matching was tested with local websites only, because the live run has no services list.
