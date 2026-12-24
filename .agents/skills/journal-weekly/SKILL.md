---
name: journal-weekly
description: "Run the weekly journal workflow for this project (Physical Review Letters by default, or the three Nature Portfolio journals as one combined report): fetch one ISO week's table of contents, match each article to its arXiv preprint, sort it against what the daily arXiv workflow already saw, close-read only what is new and relevant, record published papers that cite the user, and write the weekly report."
---

# Journal Weekly

Use this skill for a weekly journal scan (default `prl`, the last complete ISO week), a Nature Portfolio week, or when the user asks what a journal published in some week.

A journal week is downstream of the daily arXiv workflow: most articles appeared on arXiv months earlier, and many of them already passed through a daily batch. The weekly run therefore does not re-recommend what the user already read. Its job is to surface the relevant articles the daily never showed — preprints older than the daily history, preprints the daily screened out, and articles with no preprint at all — and to note publication of papers the user already knows.

Everything the `arxiv-daily` skill says about the user profile, the Profile Match and Field-Level Importance tracks, the Explanation Standard, formulas, idea gating, token discipline and not spawning subagents applies here unchanged. Read that skill first; this one only states what differs.

## Modes

- **Single journal** — `prl`, one journal, one report.
- **Nature Portfolio week** — `nature`, `nphys` and `natmachintell` for the same ISO week, screened together into **one** report. The standing Monday run is this mode; never write three separate reports. Where the sections below differ for it, they say so.

## Inputs

- Journal key, default `prl`. The Nature Portfolio keys are `nature`, `nphys`, and `natmachintell`. Journal settings live under `[journals.<key>]` in `config/default.toml`.
- ISO week `YYYY-Www`, Monday to Sunday; default the last complete week.
- The local profile, as for the daily run.

## Fetch

```bash
.conda/arxiv-daily/bin/arxiv-daily fetch-journal --journal prl --week YYYY-Www
```

For a Nature Portfolio week, fetch all three keys for the same week:

```bash
for journal in nature nphys natmachintell; do
  .conda/arxiv-daily/bin/arxiv-daily fetch-journal --journal "$journal" --week YYYY-Www
done
```

For PRL, the CLI uses APS RSS for recent weeks, falls back to Crossref for older weeks, and keeps the configured sections. For Nature Portfolio, Crossref supplies the online publication dates and the full weekly directory. Publisher RSS supplements the teasers. The Nature Portfolio caches have no section filter. Each journal drops correction and retraction notices and searches `arxiv.org/search` for preprints. Nature Portfolio also searches by DOI when the title search is inconclusive.

The CLI writes `data/raw/journals/<journal>/<week>.json`, rebuilds the paper library, and adds each matched article's daily history. Run it for a completed week and use `--refresh` to replace an existing cache. APS journal pages sit behind a bot challenge, so use OpenAlex or the arXiv preprint for APS abstracts.

The `nature` flagship cache holds about a hundred Crossref records a week, mostly news, comment, careers, obituaries and book reviews; an item with no `abstract` is front matter, not a research article. Skip front matter without reading it, unless a title falls directly in an interest area — then read the abstract on its DOI page before deciding. `nphys` and `natmachintell` are a handful of research articles each. Most Nature Portfolio research articles have no preprint, so the abstract-only section carries real weight here.

Per article, the cache carries:

- `section`, `journal_ref`, `published`, `doi`, `url`, and `teaser` (the RSS one-line summary or a truncated abstract; not the abstract).
- `abstract` holds the full text for an article without a preprint. OpenAlex is the first choice. For Nature Portfolio the CLI can also use a Crossref abstract or the publisher's public Abstract section. When all sources lack a full abstract, the field is `null` and the teaser may still be available.
- `arxiv`: the matched preprint with its full arXiv abstract in `summary`, its v1 `submitted` date, and `match` — `doi` (the arXiv record carries this DOI: certain), `title` (near-identical title and shared authors: reliable), or `authors` (same first author, most authors shared, some title words shared: a renamed paper, **to be confirmed** by comparing the arXiv abstract with the teaser before using it). `null` means no preprint was found; `arxiv_candidates` lists weaker hits and `arxiv_queries` the searches made.
- `daily.status`: `recommended` (a daily report recommended it), `seen_not_recommended` (it sat in a daily batch or cache but was not recommended), or `unseen`; plus the dates, any `data/notes/<id>.md` note, and any downloaded source folders. `daily` is `null` when there is no preprint to look up.

If the fetch fails, report the failure with journal, week and the concrete error; do not substitute another week. A missed preprint search (network error) shows in `arxiv_error`; re-run with `--refresh` before treating such an article as having no preprint.

## Screening

Screen every article in the cache against the profile from its title and abstract — the arXiv `summary` when matched, otherwise `abstract`, otherwise the teaser. Articles without a preprint are screened with the same care as the rest: missing full text is a reason to label them, not to skip them. Then handle each relevant article by its daily status:

- **`recommended`** — already read. One line in the report: the daily date it was recommended, the published reference, and a link to the note when one exists. No close reading. If the published title or framing differs materially from the preprint, say so in that line.
- **`seen_not_recommended`** — the daily screened it out. If it is relevant now, treat it like `unseen` and add it to the calibration list (below); otherwise skip it silently.
- **`unseen`** with a preprint — the main work of the run. Rank, inspect and explain exactly as a daily batch: the two tracks, staged inspection, Explanation Standard. Download its source with the preprint's v1 date as the folder, which avoids the rate-limited arXiv API:

  ```bash
  .conda/arxiv-daily/bin/arxiv-daily download ARXIV_ID --date <arxiv.submitted>
  ```

- **No preprint** — only title and abstract are available, and full text cannot be fetched. When the abstract makes the relevance concrete, include the article in its own section, `仅读了摘要（建议自己看原文）`, not in the ranked main list. For each: what the abstract says it does, why it matters to the profile or the off-profile taste, and that the full text was not read; give the DOI link. Do not claim anything the abstract does not say, and never apply the field-level label from an abstract alone. Skip it silently when it is not relevant.

Up to 10 papers in the main list (abstract-only articles are not counted; the three Nature journals share the limit), without padding; a journal week has fewer relevant papers than a daily batch, and a short list is normal. The field-level gate is unchanged: publication in the journal is not evidence of field-level importance.

### Off-profile interests (Nature Portfolio only)

For the Nature Portfolio week the user's stated taste is wider than the profile: besides quantum information, recommend papers about large language models and AI, and papers that are interesting on their own, whatever the field. Treat this as an ordinary taste track, not a second field-level gate, and label its entries `Off-Profile` in the report so they are not mistaken for profile matches. A paper qualifies only when it is a research article (never news, comment or a careers piece), its abstract states a concrete claim, method or capability, and the reason for the owner is about that result rather than about the topic being fashionable. Good examples are an LLM/agent capability, method, scaling or interpretability result, AI applied to a science problem in a way that transfers, or a sharp physics, biology or complexity finding worth knowing. Do not pad with routine applications, benchmark tickets or press-release science; when nothing qualifies, say so in one line.

### Calibration list

Relevant articles the daily saw and did not recommend are the signal that the daily screen or the profile may be off. List them in the report under their own heading with one sentence each on what the daily missed. Do not change `research_interests.local.md` from this list; a stable pattern goes through the `feedback-memory` skill once the user confirms it.

## Citations: record only

A published article can no longer change its bibliography, so the weekly run never creates citation alerts, missing-citation notes or email drafts, and never mentions an article for not citing the user.

For relevant articles whose source was inspected anyway, search the `.bbl`/`.bib` for the user's anchor papers (as in the daily citation check). When an article cites user work, append one line to `user_profile/citations.local.jsonl` (schema in `user_profile/citations.example.jsonl`) unless the same `doi` is already recorded, and list it briefly in the report. Do not download sources only to look for citations.

## Outputs

Reports go under `data/reports/journals/<journal>/<week>/`. A Nature Portfolio week is one combined report under `data/reports/journals/nature-portfolio/<week>/`, covering all three caches; write no per-journal report beside it. In the template, set `{{JOURNAL_NAME}}` to `Nature 系列` (title `Nature 系列 周报`); each top-list row and card names its own journal through `journal_ref` (`Nature (2026)`, `Nat. Phys. (2026)`, `Nat. Mach. Intell. ...`). The Nature caches carry no section, so put the paper's track (`Profile Match`, `Off-Profile`, `Field-Level Importance`) in the template's section slot.

- `recommendations.html` — follow `templates/journal_weekly_report_template.html` in this skill directory; Chinese UI for a Chinese request. Every paper carries both its journal link (`https://doi.org/<doi>`) and, when matched, its arXiv abstract and PDF links; anchors use the arXiv slug (`paper-2606-13606`), or the DOI suffix (`paper-doi-9b1c-bl53`) for an article without a preprint, which goes in the template's abstract-only section.
- `recommendations.md` — English by default: the main list first, then `Abstract Only (Read the Paper Yourself)`, `Already Read`, `Missed by the Daily`, `Cites User Work`, and a closing `Run Metadata` section.
- `run_metadata.json` — journal, week, source and query from the cache, `published_count`, `count` and `section_counts`, match statistics by kind, daily-status statistics, the recommended papers with their track (including `Off-Profile`) and priority, inspected source folders, and the profile files used. A combined Nature report sets `journal` to `nature-portfolio`, lists `journals` and per-journal counts and cache paths.

A week whose report already exists with matching `run_metadata.json` is done: report it again instead of re-running, unless the user asks for a refresh.

After downloading sources, rebuild the library so they are indexed and a later daily run reuses them:

```bash
.conda/arxiv-daily/bin/arxiv-daily library
```

## Chat or Receipt

The receipt is pushed to the user's phone, so lead with the useful result. This applies to PRL and to the Nature Portfolio run alike.

- **Main papers.** For each: the published reference with its DOI link and, when matched, the arXiv link; the journal (for the Nature Portfolio run); and **two or three sentences** — what it does, the method or mechanism behind it, and why it matters. One line is rarely enough to make a paper clear; three sentences that make it clear is the bar. Name the main authors and their institutional affiliations, read from the source's title block (`\affiliation`, `\institute`, `\email`) or, for an article without a preprint, from Crossref metadata when it carries them. Mark `Off-Profile` entries. Do not reduce a paper to a headline or paste its abstract in place of an explanation.
- **Then**, one line each and only when non-empty: `仅读了摘要（建议自己看原文）` (one line per article with its DOI link, saying the judgment rests on the abstract alone), `已读过、本周发表`, `Daily 漏掉的`, `引用了你的工作`.
- If nothing qualifies, say so in one line. Full detail stays in the report.

## Validation

- Every no-preprint research article in the screened cache was judged on its abstract; the relevant ones are in the abstract-only section, labelled as unread full text.
- Every paper in the report exists in the week's cache, and its `arxiv` match is `doi` or `title`, or an `authors` match you confirmed.
- No citation alert, missing-citation remark or email draft anywhere.
- `recommendations.html` has the top list jumping to matching cards, bare arXiv IDs, a DOI link on every paper, and no provenance block at the bottom.
- A Nature Portfolio run wrote one report under `nature-portfolio/<week>/` for all three caches, and no news, comment, careers or book-review item appears in the main list.
