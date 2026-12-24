from __future__ import annotations

import argparse
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .announcement_batch import (
    CatchupOutOfRange,
    NoAnnouncementBatch,
    build_catchup_url,
    build_listing_url,
    fetch_papers_from_announcement_batch,
)
from .arxiv_client import (
    download_paper_source_or_pdf,
    fetch_papers_by_ids,
    strip_version,
)
from .config import load_config
from .journals import (
    JournalArticle,
    WeekNotOver,
    fetch_journal_week,
    fetch_nature_description,
    fetch_openalex_abstract,
    last_complete_week,
    match_arxiv,
    parse_week,
)
from .library import build_library, daily_history, write_library
from .scholar_client import bootstrap_scholar_profile
from .submitted_slice import fetch_submitted_slice

SUBMITTED_SLICE_SOURCE = "api-submitted-slice"
ANNOUNCEMENT_SOURCES = {"list", "catchup"}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    handlers = {
        "fetch": run_fetch,
        "reconcile": run_reconcile,
        "download": run_download,
        "profile": run_profile,
        "fetch-journal": run_fetch_journal,
        "library": run_library,
    }
    handler = handlers.get(args.command)
    if handler is None:
        parser.error("No command provided.")
        return 2
    return handler(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="arXiv Daily assistant tooling")
    subparsers = parser.add_subparsers(dest="command")

    fetch = subparsers.add_parser("fetch", help="Fetch one arXiv announcement batch into a cache")
    fetch.add_argument(
        "--date",
        default=None,
        help=(
            "Announcement date, YYYY-MM-DD, or 'latest' (the default). 'latest' reads the date "
            "printed on arxiv.org/list/<category>/new, i.e. the newest announced batch, and then "
            "serves that date from its catch-up page. A calendar date is served from "
            "arxiv.org/catchup/<category>/<date> (the past 90 days) and may still be filling in "
            "on the day itself; the listing page is otherwise used only to name the newest batch "
            "or to serve it when its catch-up page is empty."
        ),
    )
    fetch.add_argument(
        "--category",
        action="append",
        default=[],
        help="arXiv category, repeatable. Defaults to config.",
    )
    fetch.add_argument(
        "--max-results",
        type=int,
        default=None,
        help="Optional cap; the whole batch is kept by default and a cap is reported.",
    )
    fetch.add_argument("--config", default="config/default.toml", help="Path to TOML config.")
    fetch.add_argument(
        "--output-dir", default=None, help="Root output directory for raw arXiv caches."
    )
    fetch.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the candidate listing/catch-up URLs and output path without network access.",
    )
    fetch.add_argument(
        "--no-api",
        action="store_true",
        help=(
            "Never call the arXiv API. Skips the optional enrichment that fills real submission "
            "timestamps (the batch itself always comes from the arxiv.org listing page), and "
            "disables the submittedDate-slice fallback for dates beyond the catch-up window."
        ),
    )
    fetch.add_argument(
        "--no-reconcile",
        action="store_true",
        help=(
            "Skip the re-check of the most recent earlier batch. By default a fetch for today "
            "first re-reads the previous batch's page and backfills papers that arXiv added "
            "after that batch was first cached."
        ),
    )

    profile = subparsers.add_parser("profile", help="Initialize or update local user profile files")
    profile_subparsers = profile.add_subparsers(dest="profile_command")
    scholar = profile_subparsers.add_parser(
        "bootstrap-scholar",
        help="Bootstrap user_profile from a public Google Scholar profile",
    )
    scholar.add_argument(
        "url", help="Google Scholar profile URL. Use --user-id if URL has no user=..."
    )
    scholar.add_argument(
        "--user-id", default=None, help="Google Scholar user id, e.g. Ut8nVqIAAAAJ."
    )
    scholar.add_argument(
        "--from-html",
        default=None,
        help="Parse a saved Google Scholar profile HTML file instead of fetching the list page.",
    )
    scholar.add_argument(
        "--output-jsonl",
        default="user_profile/papers.local.jsonl",
        help="Private JSONL output for user papers.",
    )
    scholar.add_argument(
        "--raw-output",
        default="user_profile/google_scholar.local.json",
        help="Private raw JSON export.",
    )
    scholar.add_argument("--pagesize", type=int, default=100, help="Google Scholar list page size.")
    scholar.add_argument("--limit", type=int, default=None, help="Maximum papers to export.")
    scholar.add_argument(
        "--no-details",
        action="store_true",
        help="Only parse list metadata; skip per-paper detail pages and abstracts.",
    )
    scholar.add_argument(
        "--delay-seconds",
        type=float,
        default=1.0,
        help="Delay between Scholar detail requests.",
    )
    scholar.add_argument("--timeout-seconds", type=int, default=30, help="HTTP request timeout.")
    scholar.add_argument(
        "--include-non-articles",
        action="store_true",
        help="Include patents, conference abstracts, and unknown records in papers.local.jsonl.",
    )

    download = subparsers.add_parser(
        "download",
        help="Download paper sources (source preferred, fallback to PDF) and extract them",
    )
    download.add_argument(
        "arxiv_ids",
        nargs="+",
        help="Specific arXiv ID(s) to download.",
    )
    download.add_argument(
        "--date",
        default=None,
        help="Batch date (source folder), YYYY-MM-DD. If omitted, auto-resolves from cache/API.",
    )
    download.add_argument(
        "--delay-seconds",
        type=float,
        default=3.0,
        help="Delay between sequential paper downloads in seconds to prevent rate limiting.",
    )
    download.add_argument("--config", default="config/default.toml", help="Path to TOML config.")
    download.add_argument(
        "--output-dir", default=None, help="Root output directory for raw arXiv caches."
    )
    download.add_argument(
        "--dry-run", action="store_true", help="Print download plans without downloading."
    )

    journal = subparsers.add_parser(
        "fetch-journal",
        help="Fetch one journal week's table of contents and match each article to arXiv",
    )
    journal.add_argument("--journal", default="prl", help="Journal key in config. Default prl.")
    journal.add_argument(
        "--week",
        default=None,
        help="ISO week, YYYY-Www (Monday to Sunday). Defaults to the last complete week.",
    )
    journal.add_argument(
        "--all-sections",
        action="store_true",
        help="Keep every section instead of the journal's configured sections.",
    )
    journal.add_argument("--no-match", action="store_true", help="Skip the arXiv preprint search.")
    journal.add_argument(
        "--refresh", action="store_true", help="Re-fetch a week that already has a cache."
    )
    journal.add_argument("--config", default="config/default.toml", help="Path to TOML config.")

    reconcile = subparsers.add_parser(
        "reconcile",
        help="Re-read recently cached dates and fold in papers that arrived after the first read",
    )
    reconcile.add_argument(
        "--days",
        type=int,
        default=1,
        help=(
            "How many days back to re-check (default 1: yesterday's batch only). "
            "A fetch for today runs the same check for the most recent earlier batch."
        ),
    )
    reconcile.add_argument(
        "--category",
        action="append",
        default=[],
        help="Restrict to these categories; defaults to the categories each cache recorded.",
    )
    reconcile.add_argument("--config", default="config/default.toml", help="Path to TOML config.")
    reconcile.add_argument(
        "--output-dir", default=None, help="Root output directory for raw arXiv caches."
    )
    reconcile.add_argument(
        "--no-api", action="store_true", help="Skip the optional arXiv API enrichment."
    )

    library = subparsers.add_parser(
        "library",
        help="Rebuild the paper library (data/index/papers.jsonl) or show one paper's record",
    )
    library.add_argument("arxiv_ids", nargs="*", help="Show these papers' records.")
    library.add_argument("--config", default="config/default.toml", help="Path to TOML config.")

    return parser


def run_fetch(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    arxiv_config: dict[str, Any] = config["arxiv"]
    path_config: dict[str, Any] = config["paths"]

    categories = args.category or list(arxiv_config["default_categories"])
    api_url = str(arxiv_config["base_url"])
    timeout_seconds = int(arxiv_config["request_timeout_seconds"])
    today = date.today()
    target_date = _parse_date(args.date) if args.date else today
    max_results = args.max_results
    output_root = Path(args.output_dir or path_config["raw_arxiv_dir"])
    output_path = _output_path(output_root, target_date, categories)

    if args.dry_run:
        preview_url = {
            "date": target_date.isoformat(),
            "categories": categories,
            "listing_url": " | ".join(
                build_listing_url(category=category) for category in categories
            ),
            "catchup_url": " | ".join(
                build_catchup_url(category=category, target_date=target_date)
                for category in categories
            ),
            "output_path": str(output_path),
            "max_results": max_results,
            "api_enrichment": not args.no_api,
        }
        print(json.dumps(preview_url, indent=2, ensure_ascii=False))
        return 0

    if not args.no_reconcile and target_date >= today:
        # A batch read on its own day can be a snapshot of a page that is still
        # being generated; re-check the most recent earlier batch before adding to it.
        _reconcile_previous_batch(
            root=output_root,
            today=today,
            categories=categories,
            api_url=None if args.no_api else api_url,
            timeout_seconds=timeout_seconds,
        )

    try:
        query, papers, source = fetch_papers_from_announcement_batch(
            base_url=None if args.no_api else api_url,
            categories=categories,
            target_date=target_date,
            timeout_seconds=timeout_seconds,
        )
    except NoAnnouncementBatch as exc:
        # A weekend, a holiday, or a date whose batch is not out yet: report it as a
        # one-line message rather than a traceback.
        raise SystemExit(f"{exc}") from exc
    except CatchupOutOfRange as exc:
        if output_path.exists():
            raise RuntimeError(
                f"{exc} A cache already exists at {output_path}, so it is left untouched. "
                "Delete that file explicitly if you really want to re-fetch this date."
            ) from exc
        if args.no_api:
            raise RuntimeError(
                f"{exc} The only remaining route is a submittedDate slice from the arXiv API, "
                "which --no-api disables; drop --no-api to use it."
            ) from exc
        print(
            f"Warning: {exc}\n"
            "Falling back to a submittedDate slice from the arXiv API. This is NOT the "
            "announcement batch: it misses papers announced that day but submitted earlier and "
            "includes some papers announced the next day. Record this in the report."
        )
        query, papers = fetch_submitted_slice(
            base_url=api_url,
            categories=categories,
            target_date=target_date,
            timeout_seconds=timeout_seconds,
        )
        source = SUBMITTED_SLICE_SOURCE

    if max_results is not None and len(papers) > max_results:
        print(
            f"Warning: fetched {len(papers)} papers; keeping the first {max_results} "
            "because --max-results was given."
        )
        query = f"{query} [truncated to {max_results} of {len(papers)} papers]"
        papers = papers[:max_results]

    payload = {
        "schema_version": 1,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "date": target_date.isoformat(),
        "categories": categories,
        "source": source,
        "date_convention": (
            "submitted_date_slice" if source == SUBMITTED_SLICE_SOURCE else "announcement_batch"
        ),
        "query": query,
        "count": len(papers),
        "papers": [paper.to_dict() for paper in papers],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote {len(papers)} papers to {output_path}")
    return 0


def run_reconcile(args: argparse.Namespace) -> int:
    """Re-read recently cached dates and fold in papers that arrived after the first read.

    A catch-up page can still be filling when it is first read: on 2026-11-30, 12-01 and
    12-02 the fetches recorded 8, 29 and 40 papers while the same pages currently serve
    172, 186 and 127, so a cache is a snapshot, not a verdict on the batch. This pass
    re-reads the cached dates in the window and rewrites any cache whose page has grown,
    recording the added IDs in ``late_additions`` so the report can include them.
    """
    config = load_config(args.config)
    arxiv_config: dict[str, Any] = config["arxiv"]
    path_config: dict[str, Any] = config["paths"]
    root = Path(args.output_dir or path_config["raw_arxiv_dir"])
    api_url = str(arxiv_config["base_url"])
    timeout_seconds = int(arxiv_config["request_timeout_seconds"])
    today = date.today()
    requested_categories = set(args.category)
    changed = 0

    for cache_path in sorted(root.glob("*/*.json")):
        try:
            target_date = date.fromisoformat(cache_path.parent.name)
        except ValueError:
            continue
        age = (today - target_date).days
        if age <= 0 or age > args.days:
            continue
        if _reconcile_cache(
            cache_path,
            target_date=target_date,
            api_url=None if args.no_api else api_url,
            timeout_seconds=timeout_seconds,
            requested_categories=requested_categories,
        ):
            changed += 1

    if not changed:
        print("No cached batch gained papers in the window.")
    return 0


def _reconcile_previous_batch(
    *,
    root: Path,
    today: date,
    categories: list[str],
    api_url: str | None,
    timeout_seconds: int,
) -> None:
    """Re-check the most recent cached batch per category before ``today``."""
    newest: dict[str, tuple[date, Path]] = {}
    for cache_path in root.glob("*/*.json"):
        try:
            batch_date = date.fromisoformat(cache_path.parent.name)
        except ValueError:
            continue
        if batch_date >= today:
            continue
        stem = cache_path.stem
        if stem not in newest or batch_date > newest[stem][0]:
            newest[stem] = (batch_date, cache_path)
    for stem, (batch_date, cache_path) in sorted(newest.items()):
        if categories and stem not in categories:
            continue
        print(f"Checking the {batch_date.isoformat()} {stem} batch for late additions")
        _reconcile_cache(
            cache_path,
            target_date=batch_date,
            api_url=api_url,
            timeout_seconds=timeout_seconds,
            requested_categories=set(categories),
        )


def _reconcile_cache(
    cache_path: Path,
    *,
    target_date: date,
    api_url: str | None,
    timeout_seconds: int,
    requested_categories: set[str],
) -> bool:
    """Re-read one cached date; rewrite the cache when the page has grown."""
    cache: dict[str, Any] = json.loads(cache_path.read_text(encoding="utf-8"))
    if cache.get("source") != "catchup":
        return False
    categories = list(cache.get("categories") or [cache_path.stem])
    if requested_categories and not requested_categories & set(categories):
        return False
    cached = {paper["arxiv_id"]: paper for paper in cache["papers"]}
    reread = _reread_if_grown(
        target_date, categories, cached, api_url=api_url, timeout_seconds=timeout_seconds
    )
    if reread is None:
        return False
    query, fresh, added = reread
    payload = dict(cache)
    payload["papers"] = list(fresh.values())
    payload["count"] = len(fresh)
    payload["first_fetched_at"] = cache.get("first_fetched_at") or cache.get("fetched_at")
    payload["reconciled_at"] = datetime.now(timezone.utc).isoformat()
    payload["late_additions"] = added
    payload["query"] = (
        f"{cache.get('query', '')} [reconciled with {query}: +{len(added)} late additions]"
    )
    cache_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"{target_date}: {len(cached)} -> {len(fresh)} (+{len(added)} late additions)")
    for arxiv_id in added[:10]:
        print(f"  {arxiv_id} {fresh[arxiv_id]['title']}")
    if len(added) > 10:
        print(f"  ... and {len(added) - 10} more")
    return True


def _reread_if_grown(
    target_date: date,
    categories: list[str],
    cached: dict[str, Any],
    *,
    api_url: str | None,
    timeout_seconds: int,
) -> tuple[str, dict[str, Any], list[str]] | None:
    """Re-read one date's page; return (query, papers, added IDs) only if it grew."""
    try:
        query, papers, source = fetch_papers_from_announcement_batch(
            base_url=api_url,
            categories=categories,
            target_date=target_date,
            timeout_seconds=timeout_seconds,
        )
    except (CatchupOutOfRange, NoAnnouncementBatch) as exc:
        print(f"{target_date}: skipped ({exc})")
        return None
    if source != "catchup":
        print(f"{target_date}: skipped (the batch would now be served from the listing page)")
        return None
    fresh = {paper.arxiv_id: paper.to_dict() for paper in papers}
    dropped = set(cached) - set(fresh)
    if dropped:
        print(
            f"{target_date}: kept the cache; a re-read no longer carries "
            f"{len(dropped)} of its papers ({', '.join(sorted(dropped)[:5])}), "
            "so the exclusion rules changed. Check it by hand."
        )
        return None
    added = [arxiv_id for arxiv_id in fresh if arxiv_id not in cached]
    if not added:
        print(f"{target_date}: unchanged ({len(cached)} papers)")
        return None
    if len(fresh) < len(cached):
        print(
            f"{target_date}: kept the cache ({len(cached)} papers); the page now returns "
            f"{len(fresh)}, probably a stale copy. Re-run later."
        )
        return None
    return query, fresh, added


def run_fetch_journal(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    paths: dict[str, Any] = config["paths"]
    journals: dict[str, Any] = config.get("journals", {})
    if args.journal not in journals:
        raise SystemExit(f"Unknown journal {args.journal!r}; configured: {', '.join(journals)}.")
    journal = journals[args.journal]
    nature = journal.get("provider") == "nature"
    week = args.week or last_complete_week(date.today())
    try:
        start, end = parse_week(week)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    week = f"{start.isocalendar()[0]}-W{start.isocalendar()[1]:02d}"
    output_path = Path(paths["raw_journals_dir"]) / args.journal / f"{week}.json"
    if output_path.exists() and not args.refresh:
        payload = json.loads(output_path.read_text(encoding="utf-8"))
        print(
            f"{output_path} already holds {payload['count']} articles of {args.journal} {week}; "
            "pass --refresh to fetch it again."
        )
        return 0

    timeout_seconds = int(config["arxiv"]["request_timeout_seconds"])
    try:
        source, query, articles = fetch_journal_week(
            journal=journal,
            start=start,
            end=end,
            today=date.today(),
            timeout_seconds=timeout_seconds,
        )
    except WeekNotOver as exc:
        raise SystemExit(str(exc)) from exc

    section_counts: dict[str, int] = {}
    for article in articles:
        key = article.section or ("Unsectioned" if nature else "Unknown")
        section_counts[key] = section_counts.get(key, 0) + 1
    sections = None if args.all_sections else list(journal.get("sections") or []) or None
    kept = [a for a in articles if sections is None or a.section in sections]

    if not args.no_match:
        for index, article in enumerate(kept, start=1):
            match_arxiv(article, timeout_seconds=timeout_seconds, search_doi=nature)
            found = article.arxiv["arxiv_id"] if article.arxiv else "no preprint"
            if article.arxiv is None:
                _enrich_journal_abstract(article, nature=nature, timeout_seconds=timeout_seconds)
                found += ", abstract" if article.abstract else ", teaser only"
            elif nature:
                article.abstract = None
            print(f"[{index}/{len(kept)}] {found}: {article.title[:80]}")

    payload = {
        "schema_version": 1,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "journal": args.journal,
        "journal_name": journal.get("name"),
        "week": week,
        "week_start": start.isoformat(),
        "week_end": end.isoformat(),
        "source": source,
        "query": query,
        "sections": sections,
        "section_counts": section_counts,
        "published_count": len(articles),
        "count": len(kept),
        "articles": [article.to_dict() for article in kept],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(output_path, payload)

    # The daily history needs this week's matches in the library, so rebuild after writing.
    library = _rebuild_library(paths)
    for article in payload["articles"]:
        if article["arxiv"]:
            article["daily"] = daily_history(
                library.get(strip_version(article["arxiv"]["arxiv_id"]))
            )
    _write_json(output_path, payload)

    matched = sum(1 for article in payload["articles"] if article["arxiv"])
    statuses: dict[str, int] = {}
    for article in payload["articles"]:
        status = (article["daily"] or {}).get("status", "no_preprint")
        statuses[status] = statuses.get(status, 0) + 1
    print(
        f"Wrote {len(kept)} of {len(articles)} {args.journal} articles of {week} "
        f"({start}..{end}, source {source}) to {output_path}; "
        f"{matched} matched to arXiv; daily history: "
        + ", ".join(f"{key} {value}" for key, value in sorted(statuses.items()))
    )
    return 0


def _enrich_journal_abstract(
    article: JournalArticle, *, nature: bool, timeout_seconds: int
) -> None:
    try:
        abstract = fetch_openalex_abstract(article.doi, timeout_seconds=timeout_seconds)
        article.abstract = abstract or article.abstract
    except Exception as exc:  # pylint: disable=broad-exception-caught
        print(f"OpenAlex abstract lookup failed for {article.doi}: {exc}")
    if nature and not article.abstract:
        try:
            abstract, teaser = fetch_nature_description(
                article.doi, timeout_seconds=timeout_seconds
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            print(f"Nature abstract lookup failed for {article.doi}: {exc}")
        else:
            article.abstract = abstract
            article.teaser = article.teaser or teaser or ""


def run_library(args: argparse.Namespace) -> int:
    paths: dict[str, Any] = load_config(args.config)["paths"]
    library = _rebuild_library(paths)
    if args.arxiv_ids:
        for arxiv_id in args.arxiv_ids:
            record = library.get(strip_version(arxiv_id))
            print(json.dumps(record or {"arxiv_id": arxiv_id, "known": False}, ensure_ascii=False))
        return 0
    print(f"Wrote {len(library)} papers to {paths['library_path']}")
    return 0


def _rebuild_library(paths: dict[str, Any]) -> dict[str, dict[str, Any]]:
    library = build_library(
        raw_arxiv_dir=Path(paths["raw_arxiv_dir"]),
        reports_dir=Path(paths["reports_dir"]),
        notes_dir=Path(paths["notes_dir"]),
        journals_dir=Path(paths["raw_journals_dir"]),
    )
    write_library(library, Path(paths["library_path"]))
    return library


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_profile(args: argparse.Namespace) -> int:
    if args.profile_command == "bootstrap-scholar":
        payload = bootstrap_scholar_profile(
            scholar_url=args.url,
            user_id=args.user_id,
            from_html=Path(args.from_html) if args.from_html else None,
            output_jsonl=Path(args.output_jsonl),
            raw_output=Path(args.raw_output),
            pagesize=args.pagesize,
            limit=args.limit,
            include_details=not args.no_details,
            delay_seconds=args.delay_seconds,
            timeout_seconds=args.timeout_seconds,
            include_non_articles=args.include_non_articles,
        )
        print(
            "Wrote "
            f"{payload['count']} papers to {args.output_jsonl}; "
            f"raw export to {args.raw_output}"
        )
        return 0

    raise SystemExit("No profile subcommand provided.")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"Invalid --date {value!r}; expected YYYY-MM-DD.") from exc


def _output_path(output_root: Path, target_date: date, categories: list[str]) -> Path:
    category_token = "+".join(_safe_filename(category) for category in categories)
    return output_root / target_date.isoformat() / f"{category_token}.json"


def _safe_filename(value: str) -> str:
    safe = []
    for char in value:
        if char.isalnum() or char in {".", "-", "_"}:
            safe.append(char)
        else:
            safe.append("_")
    return "".join(safe)


def run_download(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    arxiv_config: dict[str, Any] = config["arxiv"]
    path_config: dict[str, Any] = config["paths"]

    output_root = Path(args.output_dir or path_config["raw_arxiv_dir"])
    timeout_seconds = int(arxiv_config["request_timeout_seconds"])

    success_count = 0
    failed_count = 0
    last_request_time = 0.0

    def wait_for_rate_limit() -> None:
        nonlocal last_request_time
        if args.delay_seconds > 0 and last_request_time > 0:
            elapsed = time.time() - last_request_time
            sleep_time = args.delay_seconds - elapsed
            if sleep_time > 0:
                print(f"Waiting {sleep_time:.1f} seconds to avoid rate limiting...")
                time.sleep(sleep_time)
        last_request_time = time.time()

    for arxiv_id in args.arxiv_ids:
        # 1. Determine the date folder: --date, else a local cache, else the API
        target_date = None
        if args.date:
            target_date = _parse_date(args.date)
        else:
            target_date = _find_paper_date_locally(output_root, arxiv_id)
            if not target_date:
                print(
                    f"ArXiv ID {arxiv_id} not found in any local date folder. "
                    "Querying the arXiv API for its submission date..."
                )
                wait_for_rate_limit()
                target_date = _fetch_paper_date_from_api(
                    arxiv_id,
                    base_url=str(arxiv_config["base_url"]),
                    timeout_seconds=timeout_seconds,
                )
                if target_date:
                    print(
                        f"Warning: filing {arxiv_id} under its v1 submission date {target_date}, "
                        "not an announcement date; arXiv publishes no announcement date for it. "
                        "Pass --date to choose the folder explicitly."
                    )
                else:
                    target_date = date.today()
                    print(
                        f"Warning: Could not determine a date for {arxiv_id}. "
                        f"Defaulting to today: {target_date}"
                    )

        # The output directory for this paper's source, always under the bare ID so
        # that every version of a paper shares one folder
        paper_dir = output_root / target_date.isoformat() / "sources" / strip_version(arxiv_id)

        if args.dry_run:
            print(f"[DRY-RUN] Would download source for {arxiv_id} to {paper_dir}")
            success_count += 1
            continue

        # 2. Check if already exists to avoid redundant calls
        if paper_dir.exists() and any(paper_dir.iterdir()):
            print(f"Paper {arxiv_id} already has files in {paper_dir}. Skipping.")
            success_count += 1
            continue

        # 3. Handle delay before download request
        wait_for_rate_limit()

        # 4. Download and extract
        _, success = download_paper_source_or_pdf(
            arxiv_id,
            paper_dir,
            timeout_seconds=timeout_seconds,
        )
        if success:
            success_count += 1
        else:
            failed_count += 1

    print(f"Download complete: {success_count} succeeded, {failed_count} failed.")
    return 0 if failed_count == 0 else 1


def _find_paper_date_locally(output_root: Path, arxiv_id: str) -> date | None:
    """Find the date folder that already holds this paper, ignoring version suffixes.

    Every date folder is scanned. An announcement-batch cache that lists the paper
    beats any other cache (a legacy submitted-date cache or a slice), which beats
    a ``sources/<id>`` folder from an earlier download; within one rank the
    earliest date wins, so the result never depends on directory order.
    """
    if not output_root.exists():
        return None
    bare_id = strip_version(arxiv_id)
    candidates: list[tuple[int, date]] = []
    for date_dir in output_root.iterdir():
        try:
            folder_date = date.fromisoformat(date_dir.name)
        except ValueError:
            continue
        rank = _local_paper_rank(date_dir, bare_id=bare_id)
        if rank is not None:
            candidates.append((rank, folder_date))
    return min(candidates)[1] if candidates else None


def _local_paper_rank(date_dir: Path, *, bare_id: str) -> int | None:
    rank = None
    for json_file in date_dir.glob("*.json"):
        try:
            payload = json.loads(json_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        if any(
            strip_version(str(paper.get("arxiv_id", ""))) == bare_id
            for paper in payload.get("papers", [])
        ):
            if payload.get("source") in ANNOUNCEMENT_SOURCES:
                return 0
            rank = 1
    if rank is None and (date_dir / "sources" / bare_id).is_dir():
        rank = 2
    return rank


def _fetch_paper_date_from_api(
    arxiv_id: str, *, base_url: str, timeout_seconds: int = 30
) -> date | None:
    # pylint: disable=broad-exception-caught
    """Look the paper up in the arXiv API to recover its v1 submission date."""
    try:
        papers = fetch_papers_by_ids(
            base_url=base_url, ids=[arxiv_id], timeout_seconds=timeout_seconds
        )
        paper = papers.get(strip_version(arxiv_id))
        if paper is not None and paper.published:
            # E.g. "2026-05-14T12:00:00Z" -> "2026-05-14"
            return date.fromisoformat(paper.published.split("T")[0])
    except Exception as exc:
        print(f"Failed to fetch paper metadata from arXiv API: {exc}")
    return None


if __name__ == "__main__":
    raise SystemExit(main())
