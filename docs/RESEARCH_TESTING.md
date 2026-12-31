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

None yet.
