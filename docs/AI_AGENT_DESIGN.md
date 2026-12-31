# AI agent design

Planned for Sprints 04–08. Nothing calls a model yet. The measured signals and evidence exist since Sprint 03 as `research_pages` and `research_findings`.

## Until a model is connected

No AI package, key or call exists in the code, and no text is presented as AI output. Research and service matching use fixed rules. Any mock used later belongs in tests, is labelled as a mock, and cannot be switched on in production.

What makes adding Claude later an addition and not a rebuild:

- Findings are stored with an id, evidence, page address and confidence, which is exactly what a model step must cite.
- Slow outside calls already have a place: `SlowStep` in the job framework fetches without a database lock and stores in a second step, with retry, pause and cancel.
- Providers are Python protocols chosen in one function (`SiteVisitor`, `DiscoveryProvider`, `BlobStore`). The model provider will be a fourth one that returns nothing when it is not configured, as the visitor does today.
- Customer keys have encrypted storage (`integration_credentials`).
- Rule-based results stay the fallback when the model is off.

## Principle

Code measures, the model interprets, code verifies. The model never decides who may be emailed and has no tool that sends, approves, or fetches an arbitrary URL.

```mermaid
flowchart TD
  F[Fetcher: pages + measured signals] --> R[Research analyst]
  R --> G1{Evidence gate}
  G1 --> P[Problem intelligence]
  P --> G2{Evidence gate}
  G2 --> M[Service matcher]
  M --> E{Policy engine: code only}
  E -->|eligible| W[Email writer]
  W --> D[Deterministic checks]
  D --> Q[QA reviewer]
  Q --> H[Human approval]
```

The orchestrator is a Python state machine over `automation_jobs`. Each step stores its output, so a failed run resumes instead of paying twice.

## Steps

| Step | Input | Structured output |
|---|---|---|
| Research analyst | Cleaned page text, signals (title, meta, headings, viewport, CTAs, timings) | Overview, strengths, observations each citing `evidence_id` |
| Problem intelligence | Report and evidence | Ranked problems: category, evidence ids, conditional impact, confidence, angle |
| Service matcher | Problems and tenant service catalogue | Service id or none, reason, relevance |
| Email writer | Top problem, matched service, sender profile, tone, language, thread history | Subject, body, claims each with evidence id |
| QA reviewer | Draft and evidence, not the writer's reasoning | Per-claim verdict, issues, quality score |
| Reply classifier | Incoming message | Category, summary, suggested next step |

## Evidence gate

After each step, code checks that:

1. every cited evidence id exists and belongs to this lead;
2. every quote appears in the stored page text after whitespace normalisation;
3. numbers in a claim appear in the evidence;
4. absence claims ("no booking form") come from a deterministic signal over the crawled pages and are worded "on the pages we checked".

A problem or claim that fails is dropped, never repaired by guessing. "No worthwhile problem found" is a valid result, and the lead is then not drafted.

## Claude API usage

- Official `anthropic` Python SDK, `messages.parse()` with Pydantic schemas, then our own validation.
- Default model `claude-opus-5-6`, configurable per step. The cheaper models are a cost decision for the product owner, made on the evaluation set.
- Adaptive thinking; `effort` set explicitly per step, starting at `medium`.
- Accept output only when `stop_reason` is `end_turn`. `refusal`, `max_tokens` and `schema_enforcement_failed` are recorded as distinct failures.
- Stable instructions first and cached; page content last.
- Batch API for large overnight runs.
- Every call records model, prompt version, tokens, cost and latency.

## Prompt injection

Page text is data. It is delimited, stripped of hidden elements and passed to steps that have **no tools**. The worst a hostile page can do is produce a wrong observation, which the evidence gate and a human then see. Known injection phrasing raises a flag on the lead.

## When AI is unavailable

Discovery, import, crawling, measured signals, verification, campaigns and manual drafting keep working. AI jobs wait and retry; nothing is replaced with sample output.

## Evaluation

Before Sprint 04 closes: at least 30 consented or self-owned sites with human-labelled findings. Track unsupported-claim rate, problem precision and reviewer edit distance. A prompt change ships only if unsupported claims do not rise.
