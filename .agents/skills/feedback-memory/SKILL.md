---
name: feedback-memory
description: "Use proactively whenever the user gives feedback on a paper or idea, or engages in sustained discussion after a recommendation: record sparse feedback, update idea status, and promote stable patterns into the durable research profile."
---

# Feedback Memory

Trigger this skill proactively, not only when the user asks to save something. Check it before ending any turn in which the user gives feedback on a recommended paper, a close-reading result, a citation-check judgment or a research idea, asks to update preferences, or shows an implicit preference signal even without saying "remember":

- repeated follow-up questions about the same paper, mechanism, setup or idea after the first explanation;
- requests for concrete research ideas, extensions, feasibility, implementation routes, or connections to their own work;
- evaluative language such as "interesting", "promising", "worth looking at", "this is useful", or 「有意思」「值得看」「可以做」「有启发」「和我的兴趣相关」;
- favourable contrast with weaker generic recommendations, or asking why something is useful.

Treat these as lightweight feedback: record a modest score and a concise reason rather than ignoring the signal.

This skill is separate from `arxiv-daily`: daily screening finds candidates; feedback-memory maintains the user's evolving taste.

## Files

- Raw feedback log: `user_profile/feedback.local.jsonl` private, gitignored.
- Feedback schema example: `user_profile/feedback.example.jsonl` public.
- Idea log: `user_profile/ideas.local.jsonl` private, gitignored.
- Idea schema example: `user_profile/ideas.example.jsonl` public.
- Main profile: `user_profile/research_interests.local.md` — condensed rules read on every run; private, gitignored.
- Profile archive: `user_profile/research_interests.history.local.md` — every dated observation, verbatim; not read on a normal run; private, gitignored.

If a private file is missing, create it only when needed. Do not write user-specific feedback into public template/example files.

## Scoring

Keep feedback simple but allow intensity:

- `score: 2` means strongly positive; the user clearly values this paper or idea.
- `score: 1` means mildly positive/useful, including implicit interest from sustained follow-up, deeper exploration, or positive but noncommittal language.
- `score: 0` means neutral, unclear, or informational.
- `score: -1` means mildly negative/not useful.
- `score: -2` means strongly negative; the user clearly rejects this paper, idea, or style.

Use an optional `reason` string when the user gives one. If the user only says "good", "useful", "not relevant", or similar, record the score and leave `reason` empty or very short.

Do not invent feedback from isolated ordinary follow-up questions. However, when ordinary follow-up turns into sustained discussion of the same paper or idea, especially with positive language or requests for user-specific research directions, record it as weak positive feedback (`score: 1`) unless the user's stance is clearly neutral or skeptical.

When the signal is implicit, keep the `reason` honest and observation-based, for example "User repeatedly asked for deeper discussion and research connections" rather than claiming stronger enthusiasm than was expressed.

## Feedback Records

Append one JSON object per feedback event to `user_profile/feedback.local.jsonl`.

Paper feedback:

```json
{"schema_version":1,"created_at":"YYYY-MM-DDTHH:MM:SS+08:00","kind":"paper","arxiv_id":"2605.00001","score":2,"reason":"Highly relevant to my current tensor-network direction."}
```

Idea feedback:

```json
{"schema_version":1,"created_at":"YYYY-MM-DDTHH:MM:SS+08:00","kind":"idea","idea_id":"2026-05-21-2605-00001-short-slug","score":-2,"reason":"Too generic; just swapping the physical system is not interesting."}
```

Only include extra fields when they are directly useful for disambiguation, such as `title`, `source_arxiv_ids`, or `context_date`.

Implicit paper-interest example:

```json
{"schema_version":1,"created_at":"YYYY-MM-DDTHH:MM:SS+08:00","kind":"paper","arxiv_id":"2605.22603","score":1,"reason":"User asked multiple follow-up questions and requested research ideas connecting the mechanism to their interests.","title":"Sudden death of entanglement, rebirth of magic","context_date":"2026-05-21"}
```

## Idea Updates

When feedback targets an idea, update the matching record in `user_profile/ideas.local.jsonl` if it exists.

During discussion of an existing idea, also refine the idea record when the user clarifies the scientific question, diagnostic, model, observable, implementation route, novelty, or provenance. Do this even when the user is not giving positive or negative evaluative feedback. In that case, update fields such as `summary`, `novelty_reason`, `actionability`, `notes`, or a concise `feedback` note, but do not append a scored feedback record unless the user actually evaluates the idea.

If a paper discussion produces a concrete user-specific research direction and the user responds positively or asks to develop it further, append or update an idea record. If the idea is still tentative, keep `status: proposed` and use `feedback_score: 1` only when the positive signal is clear. Do not require explicit "save this idea" language for promising ideas that emerge from sustained positive discussion.

Preserve the original source and intent while refining. Prefer additive or clarifying edits over replacing the idea wholesale; keep enough provenance in `notes` to recover why the idea was generated and which discussion refined it.

Maintain these fields when possible:

- `feedback_score`: cumulative integer score for that idea.
- `feedback`: short latest or summarized feedback note.
- `status`: `proposed`, `promising`, `rejected`, `in_progress`, or `done`.

Status rules:

- If the user explicitly rejects an idea, gives `score: -2`, or cumulative `feedback_score <= -2`, set `status` to `rejected`.
- If the user gives `score: 2` or cumulative `feedback_score >= 2`, set `status` to `promising`.
- If the user says they want to work on it, set `status` to `in_progress`.
- If the user says it was completed, set `status` to `done`.

Do not delete rejected ideas. Keeping them helps avoid regenerating the same weak idea later.

## Profile Updates: Archive First, Review Weekly

Single feedback entries are evidence, not profile changes. The profile has two layers: the main profile (condensed rules, under about 2500 words, read on every run) and the archive (dated, verbatim, read only during reviews).

- **Default: append to the archive.** Write a reusable signal as a dated note under `Entries Since Last Review` in the archive: a pattern that looks stable, a calibration lesson, or a paper-specific judgment worth remembering. Do not touch the main profile. Single ordinary signals stay only in `feedback.local.jsonl`.
- **Exception: explicit instructions.** When the user explicitly sets or corrects a rule (for example "remember this", "from now on", a new citation anchor, or an email-style rule), change the matching rule in the main profile at once, in condensed form rather than as a quotation. Log the user's own words in the archive.
- **Weekly review.** Run it when the main profile's `Last reviewed` date is seven or more days old and a recommendation run or a feedback event is being handled. Read only the archive entries added since that date. Merge each refinement into the rule it refines, in condensed wording; add a new rule only when a pattern is stable (two or more agreeing entries, or one strong and clearly reusable entry); leave everything else in the archive. Then move the reviewed entries into a dated `## Reviewed YYYY-MM-DD` block and update `Last reviewed`. If the main profile has grown past about 2500 words, condense it in the same pass; the original wording stays in the archive. Report the review in one line of the reply.

The main profile holds rules, not evidence: no dates, quotations, or paper-by-paper history, apart from the arXiv IDs a rule needs. Do not overfit a rule to one paper.

## Before Future Recommendations

When running recommendations, use the main profile `research_interests.local.md` as the source of preference. Consult the archive's `Entries Since Last Review` and `feedback.local.jsonl` only for recent evidence that the weekly review has not yet merged.

Recent negative feedback can downrank similar papers or ideas even before it becomes a permanent profile rule, but explain this only when it affects a recommendation.

## Operational Routine: Turn-End Check

To ensure feedback and research preferences are recorded smoothly and actively without requiring explicit user commands:

1. **Mandatory Response Checklist**: Before completing any turn, the agent must check if:
   - The user asked two or more consecutive technical questions about a recommended paper, setup, or idea.
   - The user expressed positive/negative sentiment, connected the work to their own research, or discussed concrete extensions/actionability.
2. **Proactive Update Execution**: If either condition is met, log the feedback (kind `paper` or `idea`, with score and reason) to `user_profile/feedback.local.jsonl` in the current turn. A reusable signal also gets a dated archive entry, and an explicit instruction also changes the main profile (see Profile Updates). Run the weekly review if it is due.
3. **Conversational Confirmation**: At the very end of the response, the agent must append a concise, parenthetical confirmation to keep the user informed.
   - *Example*: `*(I have logged your interest in the MixT tensor-structured compression model and noted it in the profile archive for the weekly review.)*`
