"""Paper library: one record per arXiv ID, joining everything already on disk.

The daily workflow leaves its traces in several places: announcement caches under
``data/raw/arxiv/<date>/``, downloaded sources under ``.../sources/<id>/`` (journal
weeks download into the same tree, so a source is fetched once), daily
reports under ``data/reports/<date>/``, close-reading notes under
``data/notes/<id>.md``, and weekly journal caches under
``data/raw/journals/<journal>/<week>.json``. The library joins them by bare arXiv
ID, so a journal week can tell which of its articles the daily workflow already
saw, recommended or read closely.

The library is derived data: ``build_library`` rebuilds it from those files, and
``data/index/papers.jsonl`` is only a snapshot of that rebuild. Never edit it by hand.

Older reports use different layouts, so a paper counts as recommended on a date
when the HTML report carries its ``paper-<id>`` card anchor or a Markdown heading
of ``recommendations.md`` names its ID.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from .arxiv_client import strip_version

ANNOUNCEMENT_SOURCES = {"list", "catchup"}
ARXIV_ID_PATTERN = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v\d+)?(?![\d])")
HTML_CARD_PATTERN = re.compile(r'id="paper-(\d{4})-(\d{4,5})"')


def build_library(
    *,
    raw_arxiv_dir: Path,
    reports_dir: Path,
    notes_dir: Path,
    journals_dir: Path,
) -> dict[str, dict[str, Any]]:
    library: dict[str, dict[str, Any]] = {}
    for date_dir in _date_dirs(raw_arxiv_dir):
        _add_arxiv_date(library, date_dir)
    for date_dir in _date_dirs(reports_dir):
        for arxiv_id in recommended_ids(date_dir):
            _add(_record(library, arxiv_id)["recommended"], date_dir.name)
    if notes_dir.is_dir():
        for note in sorted(notes_dir.glob("*.md")):
            if ARXIV_ID_PATTERN.fullmatch(note.stem):
                _record(library, note.stem)["note"] = str(note)
    if journals_dir.is_dir():
        for cache in sorted(journals_dir.glob("*/*.json")):
            _add_journal_week(library, cache)
    return library


def _add_arxiv_date(library: dict[str, dict[str, Any]], date_dir: Path) -> None:
    for cache in sorted(date_dir.glob("*.json")):
        payload = _load_json(cache)
        if not isinstance(payload, dict):
            continue
        key = "announced" if payload.get("source") in ANNOUNCEMENT_SOURCES else "cached"
        for paper in payload.get("papers", []):
            arxiv_id = strip_version(str(paper.get("arxiv_id", "")))
            if arxiv_id:
                record = _record(library, arxiv_id)
                record["title"] = record["title"] or paper.get("title")
                _add(record[key], date_dir.name)
    sources_dir = date_dir / "sources"
    if sources_dir.is_dir():
        for paper_dir in sorted(sources_dir.iterdir()):
            if paper_dir.is_dir() and any(paper_dir.iterdir()):
                _add(_record(library, paper_dir.name)["sources"], str(paper_dir))


def _add_journal_week(library: dict[str, dict[str, Any]], cache: Path) -> None:
    payload = _load_json(cache)
    if not isinstance(payload, dict):
        return
    for article in payload.get("articles", []):
        match = article.get("arxiv") or {}
        if not match.get("arxiv_id"):
            continue
        record = _record(library, strip_version(match["arxiv_id"]))
        record["title"] = record["title"] or match.get("title")
        publication = {
            "journal": payload.get("journal"),
            "week": payload.get("week"),
            "doi": article.get("doi"),
            "journal_ref": article.get("journal_ref"),
            "published": article.get("published"),
            "match": match.get("match"),
        }
        if publication not in record["published_in"]:
            record["published_in"].append(publication)


def recommended_ids(report_dir: Path) -> list[str]:
    found: list[str] = []
    html = report_dir / "recommendations.html"
    if html.is_file():
        text = html.read_text(encoding="utf-8", errors="replace")
        for prefix, number in HTML_CARD_PATTERN.findall(text):
            _add(found, f"{prefix}.{number}")
    markdown = report_dir / "recommendations.md"
    if markdown.is_file():
        for line in markdown.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("#"):
                for arxiv_id in ARXIV_ID_PATTERN.findall(line):
                    _add(found, arxiv_id)
    return found


def daily_history(record: dict[str, Any] | None) -> dict[str, Any]:
    """What the daily workflow did with a paper, for a journal-week article."""
    if record is None:
        return {"status": "unseen", "announced": [], "recommended": [], "note": None, "sources": []}
    if record["recommended"]:
        status = "recommended"
    elif record["announced"] or record["cached"]:
        status = "seen_not_recommended"
    else:
        status = "unseen"
    return {
        "status": status,
        "announced": record["announced"] or record["cached"],
        "recommended": record["recommended"],
        "note": record["note"],
        "sources": record["sources"],
    }


def write_library(library: dict[str, dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(library[key], ensure_ascii=False) for key in sorted(library)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _record(library: dict[str, dict[str, Any]], arxiv_id: str) -> dict[str, Any]:
    if arxiv_id not in library:
        library[arxiv_id] = {
            "arxiv_id": arxiv_id,
            "title": None,
            "announced": [],
            "cached": [],
            "recommended": [],
            "note": None,
            "sources": [],
            "published_in": [],
        }
    return library[arxiv_id]


def _date_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    dirs = []
    for child in root.iterdir():
        try:
            date.fromisoformat(child.name)
        except ValueError:
            continue
        if child.is_dir():
            dirs.append(child)
    return sorted(dirs)


def _add(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
