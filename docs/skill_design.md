# Project Skill Design

This file records the project-local Skill boundary for the current workflow.

## Skill 1: User Bootstrap

Purpose: initialize and maintain `user_profile/`.

Project-local Skill: `.agents/skills/user-bootstrap/SKILL.md`.

Inputs may include:

- Google Scholar profile URL.
- User-provided paper list.
- Titles and abstracts.
- Explicit research-interest notes.
- User feedback from prior recommendations.

Outputs:

- `user_profile/papers.local.jsonl`
- `user_profile/research_interests.local.md`

The bootstrap process should infer topics, methods, recurring setups, citation-check anchors, and negative preferences. Profile updates should be additive and dated unless the user explicitly requests replacement.

Only templates and examples should be committed. User-specific bootstrap outputs should use `*.local.*` filenames and remain gitignored.

## Skill 2: ArXiv Daily

Purpose: run the daily paper-reading workflow.

Project-local Skill: `.agents/skills/arxiv-daily/SKILL.md`.

Inputs:

- Date, defaulting to the current local date.
- arXiv categories, defaulting to `quant-ph`.
- Mode.
- Existing `user_profile/`.

Mode `recommend`:

- Fetch or read cached arXiv papers.
- Rank papers against user interests and prior work.
- Recommend up to 10 papers, but do not pad weak matches.
- Deep-read selected papers when needed.
- Generate research ideas only for unusually promising papers.

Mode `recommend+citation_check`:

- Run everything in `recommend`.
- Screen the whole batch by title and abstract, whether or not a paper is recommended, for papers probably related to a specific user paper; screen mainline anchors closely and skip off-mainline ones.
- Download sources and inspect references only for those probable suspects, optionally in parallel subagent batches; record each suspect's outcome.
- Flag likely missing citations.
- Draft factual, polite citation-request emails.

## Skill 3: Journal Weekly

Purpose: cover a journal's weekly issue (Physical Review Letters by default) without repeating the daily workflow.

Project-local Skill: `.agents/skills/journal-weekly/SKILL.md`.

- `arxiv-daily fetch-journal` reads the journal's table of contents for one ISO week (APS RSS, Crossref for older weeks), keeps the configured sections, and matches each article to its arXiv preprint through the arXiv search page; full text comes from arXiv because the publisher site is not reachable.
- The paper library joins each matched preprint with the daily history, so the agent close-reads only relevant articles the daily never recommended, lists already-read papers in one line, and lists relevant papers the daily screened out as a calibration signal.
- No citation alerts: a published paper cannot change its references. Papers that do cite the user are recorded in `user_profile/citations.local.jsonl`.

## Idea Generation Standard

Ideas should be sparse and high-value. The agent should not produce one idea per recommended paper.

Good ideas usually combine:

- a technical ingredient from the new paper,
- a concrete setup, theorem, method, or prior result from the user,
- a specific question that becomes newly feasible,
- a reason the combination is nontrivial.

Reject generic ideas such as adding noise, scaling up numerics, or applying the same method to a nearby model unless there is a precise mechanism that makes the extension scientifically meaningful.
