# arXiv Daily Agent Guide

This project supports a daily arXiv reading workflow for quantum-information research.

The product requirements are recorded in `docs/prd.md`. Treat that file as the durable source for the user's original goals when session context is unavailable.

## Core Principle

The Python code is responsible for deterministic tasks: fetching arXiv metadata, parsing papers, caching results, and producing stable machine-readable files. The agent is responsible for judgment-heavy tasks: interest matching, close reading, citation checks, research-idea generation, and user-profile updates.

## User Profile

Read `user_profile/` before making recommendations.

- `research_interests.template.md` documents the public profile structure.
- `research_interests.local.md` stores the user's private current interests, methods, taste, and negative preferences as condensed rules; `research_interests.history.local.md` is its dated archive.
- `papers.local.jsonl` stores the user's private prior papers, one JSON object per line.
- `papers.example.jsonl` documents the expected paper-record schema.
- `ideas.local.jsonl` stores sparse private research ideas when persistent idea tracking is enabled.
- `ideas.example.jsonl` documents the expected idea-record schema.
- `google_scholar.local.json` stores the private raw Google Scholar bootstrap export when generated.

Files matching `*.local.*` are private and must not be committed. Public templates should contain structure and generic examples only.

The profile has two layers: `research_interests.local.md` holds condensed rules read on every run, and `research_interests.history.local.md` archives every dated observation verbatim. New observations go to the archive and are merged at a weekly review; see the feedback-memory skill. Never silently drop the user's research taste: the archive keeps the original wording.

## Project Skills

Specific operational workflows are implemented as project-local skills:

- `.agents/skills/user-bootstrap/SKILL.md`: initialize `user_profile/` from Google Scholar or user-provided publication data and generate research interests.
- `.agents/skills/arxiv-daily/SKILL.md`: fetch arXiv papers, recommend papers, do close reading, run citation checks, and write reports.
- `.agents/skills/journal-weekly/SKILL.md`: scan one journal week (PRL by default), or the three Nature Portfolio journals (`nature`, `nphys`, `natmachintell`) together into one report, match articles to their arXiv preprints, and report what the daily workflow has not already shown; record published papers that cite the user, never citation alerts.
- `.agents/skills/feedback-memory/SKILL.md`: record sparse user feedback on papers and ideas, update idea status, and promote stable feedback patterns into the private research profile.

Keep `agents.md` focused on project-wide environment, privacy boundaries, and high-level architecture. Put detailed daily workflow rules in the corresponding Skill.

## Paper Library

`data/index/papers.jsonl` holds one record per arXiv ID, joining the daily caches, downloaded sources, daily reports, `data/notes/` and journal weeks: when a paper was announced, whether a report recommended it, where its note and source are, and where it was published. It is derived data, rebuilt by `arxiv-daily library` (and by every `fetch-journal`); never edit it by hand. Query one paper with `arxiv-daily library ARXIV_ID`.

Data layout: arXiv batches and sources under `data/raw/arxiv/<date>/`, journal weeks under `data/raw/journals/<journal>/<week>.json`, daily reports under `data/reports/<date>/`, journal reports under `data/reports/journals/<journal>/<week>/` (the combined Nature Portfolio report uses `nature-portfolio` as its key).

## Open-Source Boundary

The repository should remain publishable.

- Commit generic workflow docs, templates, code, and default config.
- Do not commit user-specific papers, interests, idea logs, Google Scholar exports, reports, raw arXiv caches, PDFs, or generated analysis.
- Use `config/local.toml` for machine-specific or user-specific configuration overrides.
- Use `user_profile/*.local.*` for private profile material.
- Public code must work without local files by falling back to templates and defaults.

## Environment And Checks

Use the project-local Conda environment when running Python tooling:

```bash
conda activate .conda/arxiv-daily
```

The environment is defined by `environment.yml` and should include Python 3.11, pytest, Black, Pylint, and pip.

For commands that do not activate the environment, use the environment's Python directly:

```bash
.conda/arxiv-daily/bin/python -m arxiv_daily.cli fetch --dry-run
```

Before handing off code changes, run:

```bash
.conda/arxiv-daily/bin/pytest -q tests
.conda/arxiv-daily/bin/black --check src tests
.conda/arxiv-daily/bin/pylint src/arxiv_daily
```

If package metadata is needed for console scripts or imports without `PYTHONPATH`, install the project in editable mode:

```bash
.conda/arxiv-daily/bin/python -m pip install -e .
```

## Defaults

- Default category `quant-ph`; default date the local current date. Every fetch also re-checks the most recent earlier batch for late additions and backfills them (`reconcile --days N` for older days), because a same-day catch-up page can be only partially generated.
- Every fetch selects by **announcement date** — the batch arXiv published that day, which is what a reader sees on the listing page. Weekend and moderator-held submissions are announced with the next batch, and the API carries no announcement-date field, so a `submittedDate` slice is only a labelled degraded fallback.
- The requested date is read from its catch-up page `arxiv.org/catchup/<category>/YYYY-MM-DD` (90-day window). `arxiv.org/list/<category>/new` mirrors only the newest batch and is regenerated later, so it is read only to name the newest batch when the requested date has none, or to serve that batch when the catch-up page is empty. A listing date older than the requested date is not evidence that the date had no announcement.
- A batch is every paper **first announced** that day: its new submissions plus its cross-lists, tagged `listing_section: "new"` or `"cross"`. Replacements, and cross-lists of papers announced earlier, are excluded; that filter is computed locally from the batch's own IDs, with no extra page read.
- The whole batch is collected; `--max-results` is an explicit cap and the CLI reports any truncation. Never infer a count from `len(json.load(...))`: the cache is an object wrapping the paper list — read `count` or `len(payload["papers"])`.
- Operational rules live in `.agents/skills/arxiv-daily/SKILL.md` (Fetching And Paths); the background and incidents behind them — stale CDN copies, partially generated pages, the 90-day and HTTP-400 behaviour, the submittedDate-slice fallback, API enrichment — are in `docs/arxiv_fetching.md`. Keep them there instead of restating them here.
