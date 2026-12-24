# arXiv Fetching: Background And Incidents

This document holds the background behind the fetch rules in `.agents/skills/arxiv-daily/SKILL.md` (section Fetching And Paths): why the CLI selects by announcement date, how it picks pages, and the incidents that shaped it. The skill keeps only the operational rules; read this file when a fetch behaves oddly — a count that looks low, a missing batch, a stale page — or before changing the fetch code.

The text below was moved verbatim from the skill on 2026-12-24.


Fetch metadata with the project CLI. The normal command is:

```bash
.conda/arxiv-daily/bin/arxiv-daily fetch --category quant-ph
```

Without `--date` the batch is today's; `--date YYYY-MM-DD` re-fetches one day (the backfill path). Before writing today's cache the command re-reads the most recent earlier batch and backfills anything that page has gained since it was first cached (`--no-reconcile` skips that; `arxiv-daily reconcile --days N` does the same for N days by hand). Screened late additions belong in today's report, attributed to their own batch date.

Every fetch selects by **announcement date**: the batch arXiv published on the requested date, which is what a reader actually sees on the listing page that day. That is the one primary selection, because arXiv's API publishes no announcement-date field and `submittedDate` is a UTC submission timestamp that only partly overlaps the batch (a submitted-date slice is used only as the labelled fallback described below):

- Weekend and moderator-held submissions are announced together with the following batch, so a Monday announcement batch routinely contains papers submitted on Friday, Saturday, and Sunday.
- A submission-date window therefore misses 30-50% of a Monday batch, and it also includes same-day submissions that will only be announced the next day.
- Before the 20:00 ET announcement, the current date has no batch at all; that is expected, not a fetch failure.

**Which page serves the date.** The requested date is read from its **catch-up page** (`arxiv.org/catchup/<category>/YYYY-MM-DD`), which is indexed by announcement date and needs no pagination. `arxiv.org/list/<category>/new` mirrors only the newest batch and is regenerated later than the catch-up index, so the CLI uses it for two things only: naming the newest batch when the requested date has none, and serving that batch when the catch-up page is still empty. Do not conclude that a date has no batch from a listing page whose printed date is older — on 2026-11-16 the listing still showed the 2026-11-13 batch while the 2026-11-16 catch-up page already held the complete batch. Both pages are requested with `abs=True` and both have their printed announcement date verified, so titles, authors, comments and abstracts come from the page and a batch fetch never depends on the API.

**What a batch is.** Every paper first announced that day: the page's new submissions plus its cross-lists, tagged in the cache as `listing_section: "new"` or `"cross"`. Replacements are excluded. The cross-list section also carries papers announced on an earlier day that only now gained the category; the CLI filters those locally, without reading a second page. A cross-list survives when its ID is at or above the batch's first new submission, or when it shares its `YYMM` with the batch's newest new submission — the same-month test keeps a genuine new cross-list submitted just before the batch's first new submission (2026-11-16: `2611.17366`), and keeps a first-of-month batch, whose submissions all carry the previous month's `YYMM`. Dropped IDs are recorded in the cache `query` field.

**Stale copies, and pages that grow.** Both pages are cached by arXiv's CDN in copies keyed on `Accept-Encoding`, and the copies go stale at different times: on 2026-11-16 the compressed copy of one catch-up URL listed 44 new submissions while the uncompressed copy listed 64, each internally consistent with its own `(showing N of N entries)` figures, so nothing errors and the batch is silently undercounted. The client therefore requests `Accept-Encoding: identity`.

A catch-up page can also be **partially generated** when it is read: the page exists, prints sections, and is internally consistent, but arXiv has only published part of that day's batch on it. On 2026-11-30, 12-01 and 12-02 the same URLs printed `New 6/22/29` in the morning and carry `New 131/145/101` plus the replacement sections days later; the 11-30 read even had no replacement section at all. A CDN copy cannot explain it (Fastly `age` was minutes, and a stale copy would be an older complete batch, not a prefix of the new one), and pagination cannot either (the page printed `showing N of N` with one page). This is an arXiv-side generation lag, worst on the days after the Thanksgiving suspension (11-26/11-27 carried no quant-ph batch), so a same-day read is a snapshot whose own figures cannot reveal the gap. Every fetch therefore re-checks the most recent earlier batch and backfills what arrived late; never state that a same-day batch was complete, and never treat `complete` in run metadata, which only checks `new + cross = cache count`, as a finality proof.

**Two hard limits.** arXiv serves catch-up pages only for the past 90 days, and a date on which arXiv announced nothing has no batch, so no empty cache is written. A catch-up request outside the window answers HTTP 400, and so does a request for a future date; the CLI tells them apart by comparing the requested date with the newest batch, and reports a missing batch as a single-line message naming that newest batch.

A date older than the 90-day window cannot be rebuilt as a batch, because the API has no announcement-date field. For that case the CLI degrades to a **submitted-date slice**: it calls the arXiv API for `submittedDate=[D0000 TO D2359]` and writes the result with `source: "api-submitted-slice"` and `date_convention: "submitted_date_slice"`. This fallback only fires when no cache exists for that date; if one does, the CLI refuses rather than overwriting an announcement batch with a slice. A slice is not the batch, so:

- Say so explicitly at the top of the Markdown report and in `Run Metadata`, naming the convention and what it misses: papers announced that day but submitted on earlier days (weekend and moderator-held submissions), plus papers submitted that day that belong to the next day's batch.
- Say so in your chat reply to the user, in the first sentence about the batch.
- Never compare its `count` against a listing `(showing N of N entries)` figure, and never let it silently become the "today's arXiv" baseline.

The only other role of the API (`export.arxiv.org`) is optional enrichment, which replaces the announcement-date placeholder with real submission timestamps; `--no-api` disables that and the slice, and is the right choice on networks where the host is unreachable. When enrichment fails the fetch still succeeds, the cache `query` records the error, and `published`/`updated` hold the announcement date.

The whole batch is always collected. `--max-results N` is an explicit cap: the CLI prints a warning and appends `[truncated to N of M papers]` to the cache `query` field, so a capped cache can never be mistaken for a complete batch.

For fetch failures (rate limiting, network errors, HTTP errors, parser errors, changed page structure), report the failure directly to the user with the requested date/category and the concrete error. Do not substitute a cached or adjacent-date batch unless the user explicitly asks for that after seeing the failure.

Treat the generated JSON cache as the source of truth for recommendation work, and record it in `Run Metadata`: `source` is `catchup` for the normal path, `list` when the catch-up page was empty and the listing served the newest batch, and `api-submitted-slice` for the out-of-window fallback, whose `date_convention` is then `submitted_date_slice`; the `query` field holds the URLs or search query actually used plus any excluded-cross-list, enrichment or truncation note. Do not recommend any paper unless it appears in the generated JSON cache.

All generated paths use the announcement date, not the agent run date. That date is what the user means by "today's arXiv".

Before starting metadata ranking, source inspection, citation checks, or report generation, check whether the resolved source date and category already have a recommendation report. If `data/reports/YYYY-MM-DD/recommendations.md` or `data/reports/YYYY-MM-DD/recommendations.html` exists and `run_metadata.json` identifies the same `source_date` and category, treat that batch as already processed. For an ordinary daily request on a date with no batch yet (before the announcement, or a weekend/holiday), the CLI refuses and its message names the newest batch date; if that newest batch already has a report, stop and tell the user so, with links to the existing files. Do not reread, re-rank, redownload, or overwrite the report. Only rerun the workflow when the user explicitly requests a refresh, re-audit, updated citation check, or another material change, or when the existing report is incomplete or its metadata does not match the resolved batch.

Required path structure:

- Metadata JSON: `data/raw/arxiv/YYYY-MM-DD/quant-ph.json` or another category filename.
- Source files: `data/raw/arxiv/YYYY-MM-DD/sources/ARXIV_ID/`, where `ARXIV_ID` is the bare ID without a `vN` suffix.
- Recommendation report: `data/reports/YYYY-MM-DD/recommendations.md`.
- HTML recommendation report: `data/reports/YYYY-MM-DD/recommendations.html`.
- Citation alerts: `data/reports/YYYY-MM-DD/citation_alerts.md`.
- Report metadata: `data/reports/YYYY-MM-DD/run_metadata.json`.
- Persistent idea log: `user_profile/ideas.local.jsonl`.

These daily paths are what the paper library (`data/index/papers.jsonl`, see `agents.md`) indexes, and the weekly journal workflow reads a paper's daily history from it; keep the report filenames and the `paper-<slug>` card anchors stable so a recommendation stays recognizable.
