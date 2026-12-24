---
name: arxiv-daily
description: "Run the daily arXiv workflow for this project: fetch a date/category batch, recommend papers through both user-profile relevance and a rare field-level-importance screen, perform selective close reading, check missing citations, use cautious gated research-idea generation, and write user-facing reports with citation-email drafts."
---

# arXiv Daily

Use this skill for daily arXiv recommendations, close reading, cautious gated idea generation, or citation checks.

## Inputs

- Date, defaulting to the current local date.
- arXiv categories, defaulting to `quant-ph`.
- Mode: `recommend` or `recommend+citation_check`.
- Local profile files:
  - `user_profile/research_interests.local.md`
  - `user_profile/papers.local.jsonl`

## Core Rules

- Read the local profile before ranking: active and lower-priority topics, methods, citation anchors, email additions, negative preferences. If it is absent or incomplete, ask targeted questions instead of inventing durable preferences.
- Run the two screening tracks of the next section independently — concrete value to the user, and the sparse field-level-importance audit — and rank each by its own criterion rather than by broad keyword overlap.
- The citation check has its own scope: a title-and-abstract screen of the whole batch against the user's own papers, tiered by how central each user paper is, whether or not the paper is recommended. Recommendation ranking never decides which papers get a citation check, and sources are downloaded only for probable suspects.
- Never invent papers: load the fetched JSON, extract actual IDs, and verify every referenced paper exists there before recommending, inspecting or reporting it.
- Recommend up to 10 papers; do not pad weak matches, and do not list non-recommended papers unless the user asks for diagnostics.
- Do not spawn subagents, paper workers or other delegated agents unless the user explicitly asks for them. Depth, thoroughness, a full run or a daily recommendation do not count as permission. The one standing exception is the parallel citation batches described under Citation Checks.

## Two Recommendation Tracks

The normal recommendation list combines two separately judged tracks. Keep the distinction visible in the report so that an out-of-profile paper is not mistaken for a profile match.

### Profile Match

Use the local profile to identify papers that are especially valuable for the user's active questions, prior work, methods, software, citation anchors, and stated preferences. Apply the ordinary relevance and staged-inspection rules below.

### Field-Level Importance

Scan the full batch, including papers with weak or no profile match, for the rare paper that could change the direction of several quantum-information subfields or remove a bottleneck shared across the field. **The bar is roughly one or two papers a month, not one a day.** When in doubt, leave it out; most days nothing qualifies, and then the track is omitted from the report entirely — no candidates, shortlist, honorable mentions or "suspects" just to show the audit ran.

A paper qualifies only when source or full-text reading lets you state all of the following:

- the precise central result and what is genuinely new;
- the concrete protocols, architectures, benchmarks or research practices across several subfields it could change, so that it is breakthrough-level rather than strong within one subfield;
- why it survives comparison with the strongest nearby prior work;
- the decisive theorem, experiment or cross-setting evidence behind the broad claim, and the assumptions that qualify it.

Never label these field-level by themselves: a specialized inequality, converse or capacity bound without a field-wide consequence; a resource theory or diagnostic confined to one construction; a method shown on one model, platform or application; a modest state-of-the-art gain or a large but narrow numerical one; a proof-of-concept whose broad use is hypothetical. Famous authors, prestigious affiliations, venue, a dramatic title, press-release tone, fashionable keywords, or the absence of citations on a same-day paper are not evidence. "Important in its subfield" or "potentially general" stays on the profile track or is omitted.

A qualifying entry is labelled `Field-Level Importance` (or the Chinese equivalent) and described as a high-confidence prospective assessment, never as an unqualified "field-changing" fact. It counts toward the 10-paper limit and may displace a profile match only after clearing this gate.

## Fetching And Paths

Background, page-selection logic and past incidents (stale CDN copies, partially generated pages, the cross-list filter) are in `docs/arxiv_fetching.md`. Read it when a fetch looks wrong or before changing fetch code; the rules below are what a run needs.

```bash
.conda/arxiv-daily/bin/arxiv-daily fetch --category quant-ph
```

- **Date.** Without `--date` the batch is today's; `--date YYYY-MM-DD` re-fetches one day. Each fetch also re-reads the most recent earlier batch and backfills late additions (`--no-reconcile` skips it; `arxiv-daily reconcile --days N` does it by hand). Screen the late additions in today's report, attributed to their own batch date.
- **Announcement date.** A batch is every paper first announced that day — new submissions plus cross-lists (`listing_section` `new`/`cross`), replacements excluded — read from the catch-up page. Never rebuild a batch from `submittedDate`; a Monday batch routinely holds Friday-to-Sunday submissions. Before the 20:00 ET announcement the current date has no batch; that is not a failure.
- **Counts are snapshots.** A same-day page can be partially generated and grow later, so never state that a same-day batch is complete, and never treat `complete` in run metadata (which only checks `new + cross = count`) as proof of finality.
- **Limits.** Catch-up pages exist only for the past 90 days. A date with no announcement has no batch, and the CLI names the newest batch in a one-line message. Outside the window the CLI degrades to a **submitted-date slice** (`source: "api-submitted-slice"`, `date_convention: "submitted_date_slice"`). A slice is not the batch: say so in the first sentence of the chat reply, at the top of the Markdown report, and in `Run Metadata`, naming what it misses (earlier-submitted papers announced that day, and same-day submissions announced the next day). Never compare its count with a listing figure, and never let it become the "today" baseline.
- **Truncation and the API.** The whole batch is always collected. `--max-results N` caps it and marks the cache `query` with `[truncated to N of M papers]`. The arXiv API is used only for optional timestamp enrichment; `--no-api` disables it. An enrichment failure is recorded in `query` and does not fail the fetch.
- **Failures.** Report the date, category and concrete error to the user. Never substitute a cached or adjacent-date batch unless the user asks for it after seeing the failure.
- **Source of truth.** Recommend only papers in the generated JSON cache. Record its `source` (`catchup`, `list`, or `api-submitted-slice`) and `query` in `Run Metadata`. All paths use the announcement date, not the run date.
- **Already processed.** If `data/reports/YYYY-MM-DD/recommendations.md` or `.html` exists and `run_metadata.json` names the same `source_date` and category, the batch is done: tell the user and link the files, and do not re-rank, re-download or overwrite anything. Re-run only on an explicit refresh or re-audit request, or when the existing report is incomplete or its metadata does not match. On a day with no batch yet (before the announcement, a weekend or holiday) the CLI names the newest batch; if that batch already has a report, stop and say so.

Paths:

- Metadata JSON: `data/raw/arxiv/YYYY-MM-DD/quant-ph.json` (or another category filename).
- Sources: `data/raw/arxiv/YYYY-MM-DD/sources/ARXIV_ID/`, bare ID without `vN`.
- Reports: `data/reports/YYYY-MM-DD/recommendations.md`, `recommendations.html`, `citation_alerts.md`, `run_metadata.json`.
- Idea log: `user_profile/ideas.local.jsonl`.

The paper library (`data/index/papers.jsonl`, see `agents.md`) indexes these paths, and the journal-weekly workflow reads a paper's daily history from it, so keep the report filenames and the `paper-<slug>` card anchors stable.

### Downloading And Extracting Sources

To programmatically download specific paper sources (source preferred, fallback to PDF) and extract/unpack them into the raw folder:

```bash
# Download and extract one or more specific paper IDs
.conda/arxiv-daily/bin/arxiv-daily download ARXIV_ID [ARXIV_ID ...]
```

Options:
- `--date`: Batch date, i.e. the date folder the source tree is written under, YYYY-MM-DD. If omitted, the CLI scans every date folder under the raw arXiv directory, ignoring version suffixes: a `list`/`catchup` batch cache that lists the paper wins, then any older cache, then an existing `sources/<id>` folder, with the earliest date winning within each rank. Only when nothing local matches does it query the arXiv API, whose date is the v1 *submission* date rather than an announcement date.
- `--delay-seconds`: Delay in seconds between sequential downloads to prevent rate limits (defaults to `3.0`).
- `--dry-run`: Preview download actions without calling the network.

## Staged Recommendation Workflow

1. **Metadata pass.** Rank every cached paper from metadata only. The abstract lives under `summary`, not `abstract`; use `title`, `summary`, `categories`, `authors`, `comment`, and verify every referenced ID against the fetched JSON.
2. **Screening.** Over the *complete* batch, run three screens independently:
   - the profile ranking, which picks roughly 5-12 profile-track papers;
   - the field-level-importance screen, where metadata may flag a suspect but cannot establish field-level importance;
   - the citation-check screen described under Citation Checks, which reads titles and abstracts only and keeps the papers probably related to a specific user paper. It is not bounded by the recommendation count and does not depend on the other two screens.

   The candidate set is the union of the three. Do not pad the recommendation tracks with weak papers; a citation-check suspect is inspected for its bibliography and is not thereby recommended.
3. **Source inspection.** Download or reuse the candidates' sources with the CLI `download` command and apply the progressive gates locally. While reading each source, record its provenance from the title block (`\affiliation`, `\institute`, `\email`); the local profile decides what a weak or missing affiliation means for the shortlist, and that test only removes papers — a prestigious affiliation, author or title is never positive evidence of importance.
4. **Aggregation.** Write one unified ranking. Mark each paper `Profile Match`, `Field-Level Importance`, or both; keep a qualifying field-level paper visible even when profile similarity is low; and verify citation-email evidence in the sources before it reaches `citation_alerts.md`.

Paper workers are optional, not the default: spawn them only when the user explicitly asks for subagents, delegation, parallel agents or workers, and only for the bounded candidate set — never one per fetched paper.

## Optional Paper-Worker Subagent Responsibilities

This section applies only when the user explicitly requested subagents, delegation, parallel agents or worker-based paper inspection in the current request (the citation batches under Citation Checks are separately authorized). Call them with `templates/paper_subagent_prompt.md`.

- Handle exactly one paper and return structured evidence, not a polished report.
- The main agent decides whether it prefetches sources for the candidate set (fewer permission prompts) or lets workers acquire their own, says which in the worker prompt, and constrains downloads to the assigned paper. Keep non-overlapping work going while workers inspect, then aggregate their evidence instead of treating it as final.
- Apply progressive gates: relevance first, then a citation check when the title and abstract make a relation to a specific user paper probable (see Citation Checks; low recommendation relevance does not skip it), and close reading only if genuinely promising.
- Stop early for weak or merely keyword-level matches and return a short low-priority assessment.
- Own source/full-text acquisition for the assigned paper when it is needed for close reading or citation checks. Reuse an existing `SOURCE_TREE` first; otherwise download and extract the assigned arXiv source or PDF into `data/raw/arxiv/YYYY-MM-DD/sources/ARXIV_ID/` using the CLI command: `.conda/arxiv-daily/bin/arxiv-daily download ARXIV_ID`.
- Do not install packages, use browser automation, or access unrelated network resources. If a download command needs approval, request only the minimal arXiv source/PDF fetch for the assigned paper.
- Read sources as described under Token And Runtime Discipline.

## Close Reading And Ideas

For top-ranked papers, read source, abstract page, or full text when possible. The strongest profile-match entries should usually get two to three paragraphs explaining:

- What the paper actually does, at the level of the explanation standard below.
- Why it matches the user's profile.
- Which user paper, method, software, or theme it connects to.
- Whether it suggests a concrete future direction.

Use shorter summaries for weaker matches or when the abstract is sufficient.

### Explanation Standard: Write For A Coarse Reproducer

Every user-facing explanation of a paper — a chat walkthrough, a close-reading paragraph, or a report card — addresses the user as a *coarse reproducer*: someone who wants to rebuild the paper's result roughly and judge whether the idea holds, not someone who will clone the code or audit individual runs. State the following five things explicitly, in the paper's own terms:

1. **What is implemented** — the model or system being constructed or simulated (Hamiltonian, circuit family, ansatz, algorithm, platform) and the paper's concrete object of study.
2. **Which numerical method** — the algorithm that actually produces the result (for example DMRG/MPS contraction, QMC, exact diagonalization, Monte Carlo sampling, a gradient estimator, an optimization loop), and the assumption that makes it work.
3. **Which quantity is computed** — the observable, benchmark, or figure of merit, and how it is estimated.
4. **What that quantity varies with** — the relation or trend, ideally with its regime and scaling (system size, depth, noise, temperature, bond dimension, sample count), and whether the statement is exact, a scaling argument, or an empirical curve.
5. **What physics the variation means.**

**Use formulas boldly where they belong.** The reader is a professional, so do not omit or dilute the necessary technical content for the sake of accessibility, and do not paraphrase in words a definition that is one equation. Put the defining equation down for the model, the method or update rule, the computed quantity, and the claimed scaling or relation — in the paper's own notation, inline or displayed. The value of the explanation lies in saying which equations are the load-bearing ones and what each means, not in avoiding symbols. Omit the equation only when the paper itself states the point purely in words or the exact form is genuinely irrelevant to following the argument.

Deliberately omit hyperparameters, individual numerical values from specific runs, and random seeds unless the reader needs them to reproduce the setup or the number *is* the result (a threshold, an exponent, an error rate). This does not conflict with writing formulas: formulas define the method and the quantity, while parameter values and run-specific numbers are not the substance of the explanation. The accuracy of the abstract layer matters more than the completeness of the numerical detail.

Every paper recommended through the field-level-importance track requires enough source or full-text inspection to support the high-bar gate, even if it is not closely related to the user's work. Its summary should explain the concrete result, the mechanism or capability that may have broad consequences, the likely affected subfields or bottleneck, and the key limitations. Keep this assessment distinct from any user-profile connection.

Default to generating no research idea on a daily run. Idea generation is an exceptional outcome, not a quota and not a daily requirement. Only propose or persist an idea when the paper appears genuinely high-value after close reading and the idea passes a stricter value, feasibility, and novelty check.

Before generating an idea, do a dedicated idea-gating pass:

- Read the new paper beyond metadata: inspect the source/PDF sections needed to understand the mechanism, assumptions, limitations, and evidence. Usually inspect the abstract, introduction, main result/method section, experiments or derivations, discussion/conclusion, and relevant figures/tables or appendices.
- Read the relevant local profile material, not just the broad profile summary. Check `research_interests.local.md`, matching records in `papers.local.jsonl`, existing `ideas.local.jsonl`, and any related `data/notes/ARXIV_ID.md` notes or prior recommendation reports when they exist.
- Compare the proposed idea against the user's related prior work and existing idea log. Do not create near-duplicates, generic continuations, or ideas that only rename an existing proposal.
- Assess feasibility concretely: identify the first calculation, simulation, derivation, dataset, benchmark, observable, or software prototype; check that it fits the user's practical methods such as TensorCircuit/TensorCircuit-NG, tensor networks, Clifford/stabilizer numerics, VQA/QML workflows, or analytical derivation.
- Assess novelty concretely: explain why the combination is not a routine application of the paper's own setup or a generic "apply to nearby model" extension. Prefer crossed A-plus-B combinations where the new paper supplies a mechanism or method and the user's profile supplies a distinct system, diagnostic, software route, or prior result.
- If any of value, feasibility, or novelty is uncertain after this pass, do not create a persistent idea. Mention at most a tentative reading note in the recommendation text, clearly marked as not promoted to `ideas.local.jsonl`.

Good ideas combine the new paper's system, technique, or observation with a user-specific method, prior work, setup, or implementation route. Avoid generic extensions such as adding noise, changing systems, or doing larger numerics without a concrete nontrivial reason.

Idea records should be specific enough to retrieve and refine later. Define the proposed diagnostic, model, comparison class, observable, or first calculation instead of only naming a broad theme. Include evidence from the gating pass in `notes` or another concise field: cite the recommendation report date plus the inspected paper section, local note, related prior user paper, existing idea comparison, or source snippet that supports feasibility and novelty.

When a high-value idea is included and persistent idea tracking exists or is requested, append a concise record to `user_profile/ideas.local.jsonl` using `user_profile/ideas.example.jsonl` as the schema:

- `source_arxiv_ids`
- `summary`
- `user_connection`
- `novelty_reason`
- `actionability`
- `status`, starting as `proposed`

Do not promote rejected, weak, duplicate, or merely plausible ideas into `ideas.local.jsonl` or durable profile preferences. Update `research_interests.local.md` from idea feedback only when it reveals a stable preference.

## Citation Checks

**Who gets checked.** Any paper in the batch, new submissions and cross-lists alike, can be a citation-check suspect, whether or not it is recommended. Recommendation-only filters do not remove suspects: negative topic preferences, the provenance filter, "routine application" judgments and the recommendation limit. A paper the user would not want to read can still owe the user a citation. Example of the miss this prevents: a benchmark of AI agents on quantum-lab tasks omitted the user's benchmark of agents on quantum programming, and it was never checked because it was not a recommendation candidate.

**Title and abstract first; sources only for probable suspects.** The suspect screen reads metadata only (`title`, `summary`, `comment`) and downloads nothing. A batch of about 200 papers must not turn into 200 source downloads: download a source only for a paper whose title or abstract makes a relation to a specific user paper probable, and name that paper. Do not download a source just to rule out an unlikely omission.

How closely to screen depends on the tier the local profile assigns to each user paper (`research_interests.local.md`, Citation-Check Tiers):

- **Mainline:** flag a paper when its title or abstract plausibly touches the anchor's topic, even under a different framing.
- **Ordinary:** flag a paper only when it likely builds on, extends, competes with, or reuses a specific user paper (the same model and phenomenon, or the same named method).
- **Off-mainline:** no citation check.
- **Shared keywords alone** ("quantum circuit", "entanglement", "variational") never make a suspect.
- **Authorship:** where the user is neither first nor last author of the matched paper (read from its `authors` list), screen one step more loosely and treat it as a secondary mention in any email. The profile may exempt named anchors.

If the profile has no tiers, treat the named citation anchors as mainline and the rest of `papers.local.jsonl` as ordinary.

For each probable suspect, download or reuse its source and search its `.tex`, `.bbl` and `.bib` files for the named user paper, user-name variants, software/project names, arXiv IDs and the anchor's key phrases. A source already downloaded for recommendation is reused. In `run_metadata.json` under `citation_check`, record each suspect with the user paper it was matched to and its outcome (`needs_email`, `already_cites`, or `no_action` with a one-line reason), so a later miss can be traced.

**Parallel citation batches.** The user has authorized subagents for this step, as a standing exception to the no-subagent rule in Core Rules. When a run has more than about six probable suspects, the main agent may split them into two to four batches and give each batch to one subagent. Each subagent receives the suspect IDs, the user paper each was matched to, and the anchor search terms. It downloads its sources one after another with the CLI `download` command (default delay; several workers pulling at once can trigger arXiv rate limits), searches the bibliographies, extracts contact addresses for any `needs_email` case, and returns per-paper verdicts with the evidence. It does not write reports or modify files. The suspect screen itself stays with the main agent, because it needs the whole profile and one consistent judgment. The main agent verifies every `needs_email` verdict in the source before it reaches `citation_alerts.md`. This permission covers citation batches only; recommendation paper workers still need an explicit request.

**When to draft an email.**

Create citation emails only when all three conditions hold:

- Direct method/software reuse: the paper uses the same method, algorithm, or software framework the user developed.
- Same-problem-space relation: the paper directly builds on, extends, compares against, or competes with the user's work in the same technical setting.
- Obvious missing citation: a domain expert would expect the user's work as a standard reference for that specific method or problem.

Do not create citation alerts for broad keyword overlap, indirect conceptual relevance, or different implementations/frameworks unless the user's framework is the standard tool for that task.

Profile-specific citation rules may strengthen these defaults. If the local profile says a field-originating paper is a priority anchor, follow that rule. For QAS, when the profile identifies "Differentiable quantum architecture search" as the first work to introduce the QAS concept, treat papers that propose, use, survey, benchmark, or position quantum architecture search or AutoML/NAS-style quantum circuit architecture design without citing DQAS as likely `Needs Email`, unless the mention is only incidental.

For every missing-citation alert, include:

- Concrete technical relation to one or more user anchor papers.
- Source-level reference or bibliography search evidence when available.
- A short uncertainty note when the judgment is conceptual rather than direct software/method reuse or concept similarity.

Citation reports contain only:

- `Needs Email`
- `Already Cites User Work: No Email Needed`

Do not mention papers that neither need an email nor already cite relevant user work in the report. A suspect checked and cleared (no missing citation) is recorded only in `run_metadata.json` under `citation_check`, with the anchor it matched and a one-line reason.

## Citation Email Style

Where the local profile states its own citation-email style — subject, salutation, sign-off, topic-specific additions — the profile wins; the defaults below apply only where it is silent.

- **Bibliographic integrity.** Look up every cited prior paper's exact metadata in `user_profile/papers.local.jsonl` (keyword or title query) instead of relying on memory, so author lists, venues and years in the draft are the user's real ones.
- **Contact address.** Extract a public contact from the paper's own source or text: `\email{...}`, `mailto:`, `corresponding author`, and raw address patterns in `.tex`, `.bbl`, `.bib`, or the extracted PDF text. Prefer the corresponding author's `\email{...}`; if several are equally likely, list them or pick the most likely and note the evidence in `Run Metadata`. Do not look for private contact information outside the paper unless the user asks.
- **Format.** Put the best contact above the draft as `To: contact@example.edu`. Default subject `On your work arXiv:XXXX.XXXXX` with the bare ID; default salutation `Dear colleagues,`.
- **No manual line wrapping.** Write each paragraph of the email body as one unbroken line and let the recipient's client wrap it. Do not insert hard newlines at a fixed column — the draft is copied out and pasted into a mail client, where pre-wrapped lines produce ragged text.
- **Brief description of the target.** Describe the recipient's work in one short clause: what was read and the single point of interest. Do not paraphrase the abstract, list its results, or spend more than one sentence on it; the draft is about the connection, not a summary of their paper.
- **Tone.** Concise, courteous, indirect. Open with `With great interest, I read...` and one concrete technical point from the target paper, then describe its theme and introduce the user's own work as complementary context — `related context`, `complementary perspective`, `may provide a useful angle`, `in case it is helpful for a future version`. Never write "overlap", and do not ask for a citation outright unless the omission is exceptional and obvious.
- **Priority anchors.** When the profile designates a paper as a priority anchor for the target's topic (first to introduce a concept, standard software for a task), say so plainly and courteously, e.g. "to the best of my knowledge, our X was the first work to introduce ...". The profile carries the wording rules per anchor.

## Report Format

User-facing reports start with useful results, not metadata.

Every close-reading paragraph, Markdown summary, and HTML card follows the Explanation Standard above: the reader is a coarse reproducer, so give the model, method, computed quantity, its variation and the corresponding physics, not hyperparameters or seeds.

Generate Markdown and HTML reports in parallel unless the user explicitly asks for only one format. Use the embedded template at `templates/daily_report_template.html` as the only source of truth for the HTML visual structure and styling. The generated HTML should be plain static HTML with no external JavaScript or remote assets.

Language defaults:

- Markdown `recommendations.md` and `citation_alerts.md`: English by default, including when the user request is in Chinese, unless the user explicitly asks for Chinese Markdown.
- HTML `recommendations.html`: follow the user's request language for readability. For Chinese daily-scan requests, use Chinese section labels, priority labels, action labels, and recommendation prose; keep paper titles, author names, arXiv IDs, technical terms where clearer, and citation email drafts in their natural/original language.

HTML recommendation report requirements:

- Write `data/reports/YYYY-MM-DD/recommendations.html`.
- Set the HTML document title and main `<h1>` to `Everyday arXiv 推荐`.
- Include a top-list table before detailed paper cards.
- Use bare arXiv IDs without version suffixes in HTML visible text and same-page anchors, for example `2605.22555`, `href="#paper-2605-22555"`, and `id="paper-2605-22555"`.
- Include direct arXiv links for every recommended paper, normally `https://arxiv.org/abs/ARXIV_ID` and a PDF link `https://arxiv.org/pdf/ARXIV_ID`, using the bare ID without `vN`.
- Include priority/action badges such as high, medium, low, or citation alert; do not overstate priority for weak matches.
- Include the sparse research-idea box only when there is a genuinely high-value idea.
- Do not put run metadata, source cache, profile files, or date-convention notes at the bottom of HTML reports. Keep provenance in Markdown `Run Metadata` sections and/or `run_metadata.json`.

HTML citation report requirements:

- Do not create a separate HTML citation report by default. If citation alerts exist, merge them into `recommendations.html` as a citation-alert section.
- Include arXiv links for each cited target paper and same-page anchors from any citation-alert summary to the detailed citation card, using bare arXiv IDs without version suffixes in visible text and anchors.
- Keep HTML citation-alert prose concise: say that the relevant user work is not cited and why the target paper is in scope. Do not include detailed source-search, grep, or bibliography-search diagnostics in HTML; keep that evidence in Markdown `citation_alerts.md` and/or `run_metadata.json`.
- Preserve the email draft formatting using a `<pre>` or equivalent preformatted block.

Markdown reports:

- `recommendations.md` starts with the ranked papers, each labelled `Profile Match`, `Field-Level Importance`, or both — a field-level paper stays prominent even when its profile relevance is weak, with its prospective broad impact in its own sentence.
- `citation_alerts.md` starts with `Needs Email`, then `Already Cites User Work: No Email Needed`, and carries the extracted `To:` addresses.
- Both end with a `Run Metadata` section — source cache, inspected files, profile files, run date, date-convention notes — mirrored by the sidecar `run_metadata.json`.

## Chat Or Receipt

A chat reply or push receipt is what the user reads first; lead with the result, not metadata.

Keep the daily summary short: the top papers, urgent citation actions and unusually promising ideas, one or two sentences each. Expand per-paper prose only when the user asks. Journal-weekly receipts follow their own rule in that skill.

## Token And Runtime Discipline

- Prefer source `.tex`, `.bbl` and `.bib` over PDFs. Search them with `rg` and read snippets; never load a whole TeX project.
- For long sources, read only the abstract, introduction, main results or theorem statements, discussion/conclusion, figure captions, bibliography and the relevant appendix snippets.
- Keep non-recommended diagnostics out of reports unless requested.

## Validation

After code changes, run:

```bash
.conda/arxiv-daily/bin/pytest -q tests
.conda/arxiv-daily/bin/black --check src tests
.conda/arxiv-daily/bin/pylint src/arxiv_daily
```

After report generation, verify:

- Reports sit under the source-date folder, and `count` matches the page figures: `New` + `Cross` from the page named in `query`, minus any cross-lists the note lists. A `submitted_date_slice` cache has no such figure to compare, and a cache whose `query` carries a truncation or enrichment note is not a plain complete batch.
- `recommendations.html` is titled `Everyday arXiv 推荐`, its top list jumps to matching card ids, visible IDs and anchors are bare (no `vN`), every paper has an abstract-page link, and there is no bottom provenance block.
- `recommendations.md` opens with the ranking and labels each paper's track; `citation_alerts.md` opens with `Needs Email`; both end in `Run Metadata` or a sidecar `run_metadata.json`.
