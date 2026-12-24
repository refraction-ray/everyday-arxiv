# User Profile

This directory stores durable user context for arXiv recommendation and citation-check workflows.

## Files

- `research_interests.template.md`: public structure and generic defaults.
- `research_interests.local.md`: private main profile for agents — condensed rules read on every run. Gitignored.
- `research_interests.history.local.md`: private archive of every dated profile observation, verbatim; read only at the weekly review. Gitignored.
- `papers.local.jsonl`: private previous papers, one JSON object per line. Gitignored.
- `ideas.local.jsonl`: private sparse research-idea log, one JSON object per proposed idea. Gitignored.
- `feedback.local.jsonl`: private sparse feedback log for papers and ideas. Gitignored.
- `citations.local.jsonl`: private log of published journal papers that cite the user's work, written by the journal-weekly workflow. Gitignored.
- `papers.example.jsonl`: example schema for `papers.local.jsonl`.
- `ideas.example.jsonl`: example schema for `ideas.local.jsonl`.
- `feedback.example.jsonl`: example schema for `feedback.local.jsonl`.
- `citations.example.jsonl`: example schema for `citations.local.jsonl`.

Legacy or convenience files named `papers.jsonl` are also treated as private and gitignored.

## Updating Rules

Keep the main profile condensed (rules only, under about 2500 words); keep dates, quotations and paper-specific history in the archive. Do not drop older interests from the main profile unless the user says they are obsolete or the weekly review finds them superseded; the archive keeps the original either way.

When the user evaluates a recommendation or idea, first record the raw signal in `feedback.local.jsonl` with a simple score:

- `2`: strongly positive.
- `1`: mildly positive/useful.
- `0`: neutral or unclear.
- `-1`: mildly negative/not useful.
- `-2`: strongly negative.

New observations go to the archive `research_interests.history.local.md`. An explicit user instruction also changes the main profile at once. A weekly review merges stable patterns from the archive into the main profile, especially:

- topics the user wants more of,
- topics the user considers low-value,
- methods the user can apply,
- paper combinations that look promising,
- paper combinations the user rejects as too incremental.

Idea records should stay sparse. Do not log every weak thought; log only ideas that are concrete enough to have a first technical action and distinctive enough to avoid generic "apply method X to nearby system Y" extensions.
