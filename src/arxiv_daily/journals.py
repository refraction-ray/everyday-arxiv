"""Weekly journal tables of contents, matched to their arXiv preprints.

A journal week is every article the journal published online in one ISO week
(Monday to Sunday). APS RSS supplies sections for recent weeks. For older PRL
weeks, Crossref supplies article numbers that encode sections. Nature Portfolio
uses Crossref for the complete week and joins recent RSS teasers by DOI.

journals.aps.org itself (abstract pages, PDFs) sits behind a bot challenge, so
full text comes from the arXiv preprint. arXiv's API is rate limited hard, so
preprints are found through the ``arxiv.org/search`` HTML page: a title search
first, then an author search, because titles often change between preprint and
publication. A search hit that already carries the article's DOI is a certain
match; otherwise title similarity and author-surname overlap decide.

The feed supplies teasers. For an article without a preprint, OpenAlex supplies
the full abstract when indexed. Nature Portfolio also exposes a public abstract
on the publisher page.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from html import unescape
from typing import Any
from urllib.error import URLError
from urllib.parse import urlencode
from xml.etree import ElementTree

from .arxiv_client import clean_text, fetch_html_page, fetch_url

RSS_NS = {
    "rss": "http://purl.org/rss/1.0/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "prism": "http://prismstandard.org/namespaces/basic/2.0/",
    "content": "http://purl.org/rss/1.0/modules/content/",
}
ARXIV_SEARCH_URL = "https://arxiv.org/search/"
CROSSREF_WORKS_URL = "https://api.crossref.org/journals/{issn}/works"
OPENALEX_WORK_URL = "https://api.openalex.org/works/doi:{doi}?select=abstract_inverted_index"
EXCLUDED_TITLE_PREFIXES = ("erratum:", "publisher's note:", "retraction:")
NATURE_NOTICE_PREFIXES = EXCLUDED_TITLE_PREFIXES + (
    "author correction:",
    "publisher correction:",
    "publisher's correction:",
    "editorial correction:",
    "editorial expression of concern:",
    "retraction note:",
    "addendum:",
)

# PRL article numbers read SSXXNN: the two digits after the issue are the section.
# Codes observed in the 2026 feed; used only when Crossref is the source.
PRL_SECTION_CODES = (
    (range(0, 10), "Quantum Information, Science, and Technology"),
    (range(10, 16), "Cosmology, Astrophysics, and Gravitation"),
    (range(16, 20), "Particles and Fields"),
    (range(20, 30), "Nuclear Physics"),
    (range(30, 40), "Atomic, Molecular, and Optical Physics"),
    (range(40, 50), "Physics of Fluids, Earth & Planetary Science, and Climate"),
    (range(50, 60), "Plasma and Solar Physics, Accelerators and Beams"),
    (range(60, 70), "Condensed Matter and Materials"),
    (range(70, 80), "Statistical Physics; Classical, Nonlinear, and Complex Systems"),
    (range(80, 90), "Polymers, Chemical Physics, Soft Matter, and Biological Physics"),
)

# A certain match carries the DOI; a title match needs a near-identical title and
# shared authors; an author match (renamed paper) needs the same first author and
# most of the author list, and is left for the agent to confirm from the abstract.
TITLE_MATCH_SIMILARITY = 0.9
TITLE_MATCH_AUTHOR_OVERLAP = 0.5
# Character similarity is lenient for unrelated titles (0.5 is common), so the
# author route asks for shared title words instead.
AUTHOR_MATCH_OVERLAP = 0.7
AUTHOR_MATCH_MIN_WORD_OVERLAP = 0.3
TITLE_STOPWORDS = frozenset(
    {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "the", "to", "via", "with"}
)


class WeekNotOver(RuntimeError):
    """The requested week has not ended yet, so its table of contents is incomplete."""


@dataclass
class ArxivHit:
    arxiv_id: str
    title: str
    doi: str | None
    submitted: str | None
    authors: list[str]
    categories: list[str]
    summary: str
    title_similarity: float = 0.0
    author_overlap: float = 0.0
    match: str | None = None


@dataclass
class JournalArticle:
    doi: str
    url: str
    title: str
    authors: list[str]
    section: str | None
    journal_ref: str | None
    published: str
    teaser: str = ""
    abstract: str | None = None
    arxiv: dict[str, Any] | None = None
    arxiv_candidates: list[dict[str, Any]] = field(default_factory=list)
    arxiv_queries: list[str] = field(default_factory=list)
    arxiv_error: str | None = None
    daily: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_week(value: str) -> tuple[date, date]:
    match = re.fullmatch(r"(\d{4})-W(\d{1,2})", value.strip())
    if match is None:
        raise ValueError(f"Invalid week {value!r}; expected YYYY-Www, e.g. 2026-W47.")
    start = date.fromisocalendar(int(match.group(1)), int(match.group(2)), 1)
    return start, date.fromisocalendar(int(match.group(1)), int(match.group(2)), 7)


def week_label(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def last_complete_week(today: date) -> str:
    return week_label(date.fromordinal(today.toordinal() - 7))


def parse_rss(xml_bytes: bytes) -> list[JournalArticle]:
    root = ElementTree.fromstring(xml_bytes)
    articles = []
    for item in root.findall("rss:item", RSS_NS):
        doi = _text(item, "prism:doi")
        published = _text(item, "prism:publicationDate")
        if not doi or not published:
            continue
        articles.append(
            JournalArticle(
                doi=doi,
                url=f"https://doi.org/{doi}",
                title=html_to_text(_text(item, "rss:title")),
                authors=split_author_string(_text(item, "dc:creator")),
                section=_text(item, "prism:section"),
                journal_ref=_text(item, "dc:source"),
                published=published[:10],
                teaser=_rss_teaser(_text(item, "content:encoded")),
            )
        )
    return articles


def parse_nature_rss_teasers(xml_bytes: bytes) -> dict[str, str]:
    teasers = {}
    for item in ElementTree.fromstring(xml_bytes).findall("rss:item", RSS_NS):
        doi = _text(item, "prism:doi")
        encoded = _text(item, "content:encoded")
        if doi and encoded:
            # The first paragraph contains the publication date and DOI.
            teasers[doi.lower()] = html_to_text(
                re.sub(r"^<p>.*?</p>", "", encoded, count=1, flags=re.S)
            )
    return teasers


def _crossref_authors(item: dict[str, Any]) -> list[str]:
    return [
        clean_text(f"{author.get('given', '')} {author.get('family', '')}")
        for author in item.get("author", [])
        if author.get("family")
    ]


def parse_crossref(payload: dict[str, Any], *, journal_abbrev: str) -> list[JournalArticle]:
    articles = []
    for item in payload.get("message", {}).get("items", []):
        number = item.get("article-number")
        if not number:
            # Crossref also lists DOIs registered on acceptance; only a published
            # article has an article number.
            continue
        parts = (item.get("published-online") or item.get("published") or {}).get("date-parts")
        if not parts or len(parts[0]) < 3:
            continue
        titles = item.get("title") or [""]
        volume = item.get("volume")
        year = parts[0][0]
        articles.append(
            JournalArticle(
                doi=item["DOI"],
                url=f"https://doi.org/{item['DOI']}",
                title=html_to_text(titles[0]),
                authors=_crossref_authors(item),
                section=prl_section_from_article_number(str(number)),
                journal_ref=f"{journal_abbrev} {volume}, {number} ({year})" if volume else None,
                published=date(*parts[0][:3]).isoformat(),
                teaser=html_to_text(item.get("abstract", "")),
            )
        )
    return articles


def parse_nature_crossref(
    items: list[dict[str, Any]], *, journal_abbrev: str, start: date, end: date
) -> list[JournalArticle]:
    articles = []
    for item in items:
        parts = item["published-online"]["date-parts"][0]
        published = date(*parts)
        title = html_to_text(item["title"][0])
        if not start <= published <= end or title.lower().startswith(NATURE_NOTICE_PREFIXES):
            continue
        doi = item["DOI"].lower()
        volume = item.get("volume")
        number = item.get("page") or item.get("article-number")
        reference = f"{journal_abbrev} {volume}" if volume else journal_abbrev
        if volume and number:
            reference += f", {number}"
        abstract = html_to_text(item.get("abstract")) or None
        articles.append(
            JournalArticle(
                doi=doi,
                url=f"https://doi.org/{doi}",
                title=title,
                authors=_crossref_authors(item),
                section=None,
                journal_ref=f"{reference} ({published.year})",
                published=published.isoformat(),
                teaser=(abstract or "")[:320],
                abstract=abstract,
            )
        )
    return sorted(articles, key=lambda article: (article.published, article.doi))


def prl_section_from_article_number(number: str) -> str | None:
    if len(number) != 6 or not number.isdigit():
        return None
    code = int(number[2:4])
    for codes, section in PRL_SECTION_CODES:
        if code in codes:
            return section
    return None


def fetch_journal_week(
    *,
    journal: dict[str, Any],
    start: date,
    end: date,
    today: date,
    timeout_seconds: int,
) -> tuple[str, str, list[JournalArticle]]:
    """Return ``(source, query, articles)`` for every article published in the week."""
    if end >= today:
        raise WeekNotOver(
            f"Week {week_label(start)} ends on {end}; its table of contents is complete only "
            "from the following Monday."
        )
    if journal.get("provider") == "nature":
        return fetch_nature_week(
            journal=journal, start=start, end=end, timeout_seconds=timeout_seconds
        )

    rss_url = str(journal["rss_url"])
    feed = parse_rss(fetch_url(rss_url, timeout_seconds=timeout_seconds))
    if any(date.fromisoformat(article.published) < start for article in feed):
        in_week = [a for a in feed if start <= date.fromisoformat(a.published) <= end]
        return "rss", rss_url, _drop_notices(in_week)

    crossref_url = build_crossref_url(journal=journal, start=start, end=end)
    payload = fetch_json(crossref_url, timeout_seconds=timeout_seconds)
    articles = parse_crossref(payload, journal_abbrev=str(journal["abbrev"]))
    return "crossref", crossref_url, _drop_notices(articles)


def fetch_nature_week(
    *, journal: dict[str, Any], start: date, end: date, timeout_seconds: int
) -> tuple[str, str, list[JournalArticle]]:
    query = build_crossref_url(journal=journal, start=start, end=end, cursor="*")
    page_url = query
    items: dict[str, dict[str, Any]] = {}
    while True:
        message = fetch_json(page_url, timeout_seconds=timeout_seconds)["message"]
        raw_page = message["items"]
        page = {item["DOI"].lower(): item for item in raw_page}
        total = message["total-results"]
        if len(raw_page) != len(page) or items.keys() & page.keys():
            raise ValueError("Crossref returned an incomplete Nature journal week.")
        items.update(page)
        if len(items) == total:
            break
        if not page or len(items) > total:
            raise ValueError("Crossref returned an incomplete Nature journal week.")
        page_url = build_crossref_url(
            journal=journal, start=start, end=end, cursor=message["next-cursor"]
        )

    articles = parse_nature_crossref(
        list(items.values()), journal_abbrev=journal["abbrev"], start=start, end=end
    )
    try:
        teasers = parse_nature_rss_teasers(
            fetch_url(journal["rss_url"], timeout_seconds=timeout_seconds)
        )
    except (URLError, ElementTree.ParseError) as exc:
        print(f"Nature RSS teaser lookup failed for {journal['name']}: {exc}")
    else:
        for article in articles:
            article.teaser = teasers.get(article.doi) or article.teaser
    return "crossref", query, articles


def build_crossref_url(
    *, journal: dict[str, Any], start: date, end: date, cursor: str | None = None
) -> str:
    params = {
        "filter": (
            f"from-online-pub-date:{start.isoformat()},until-online-pub-date:{end.isoformat()},"
            "type:journal-article"
        ),
        "rows": "1000",
        "select": "DOI,title,author,article-number,volume,published-online,published,abstract",
    }
    if cursor is not None:
        params["select"] = "DOI,title,author,article-number,page,volume,published-online,abstract"
        params["cursor"] = cursor
    if journal.get("crossref_mailto"):
        params["mailto"] = str(journal["crossref_mailto"])
    return f"{CROSSREF_WORKS_URL.format(issn=journal['issn'])}?{urlencode(params)}"


def fetch_json(url: str, *, timeout_seconds: int) -> dict[str, Any]:
    return json.loads(fetch_url(url, timeout_seconds=timeout_seconds))


def fetch_openalex_abstract(doi: str, *, timeout_seconds: int) -> str | None:
    """Return the article's abstract from OpenAlex, or ``None`` when it has none."""
    payload = fetch_json(OPENALEX_WORK_URL.format(doi=doi), timeout_seconds=timeout_seconds)
    return abstract_from_inverted_index(payload.get("abstract_inverted_index"))


def fetch_nature_description(doi: str, *, timeout_seconds: int) -> tuple[str | None, str | None]:
    """Read the publisher's abstract or, when absent, its teaser."""
    slug = doi.removeprefix("10.1038/")
    if not re.fullmatch(r"[a-z0-9-]+", slug) or slug == doi:
        return None, None
    html = fetch_html_page(
        f"https://www.nature.com/articles/{slug}", timeout_seconds=timeout_seconds
    )
    section = _first(r'<section\b[^>]*\bdata-title="Abstract"[^>]*>(.*?)</section>', html)
    if section:
        paragraphs = re.findall(r"<p\b[^>]*>(.*?)</p>", section, flags=re.S)
        abstract = html_to_text(" ".join(paragraphs))
        if abstract:
            return abstract, None
    teaser = html_to_text(_first(r'<meta name="dc\.description" content="([^"]+)"', html))
    return None, teaser or None


def abstract_from_inverted_index(index: dict[str, list[int]] | None) -> str | None:
    if not index:
        return None
    positions = sorted((position, word) for word, places in index.items() for position in places)
    return clean_text(" ".join(word for _, word in positions)) or None


def _drop_notices(articles: list[JournalArticle]) -> list[JournalArticle]:
    return [a for a in articles if not a.title.lower().startswith(EXCLUDED_TITLE_PREFIXES)]


def build_search_url(query: str, searchtype: str) -> str:
    params = {"query": query, "searchtype": searchtype, "size": "25", "abstracts": "show"}
    return f"{ARXIV_SEARCH_URL}?{urlencode(params)}"


def parse_search_results(html: str) -> list[ArxivHit]:
    hits = []
    for block in html.split('<li class="arxiv-result">')[1:]:
        arxiv_id = _first(
            r'<p class="list-title[^>]*>\s*<a href="https://arxiv\.org/abs/([^"]+)"', block
        )
        if not arxiv_id:
            continue
        summary = _first(r'<span class="abstract-full[^>]*>(.*?)<a class="is-size-7"', block)
        if summary is None:
            summary = _first(r'<span class="abstract-short[^>]*>(.*?)</span>', block)
        submitted = _first(r"v1</span>\s*submitted\s*([^;<]+)", block) or _first(
            r"Submitted</span>\s*([^;<]+)", block
        )
        hits.append(
            ArxivHit(
                arxiv_id=re.sub(r"v\d+$", "", arxiv_id),
                title=html_to_text(_first(r'<p class="title is-5 mathjax">(.*?)</p>', block)),
                authors=[
                    html_to_text(name)
                    for name in re.findall(
                        r"<a href=\"/search/\?searchtype=author[^\"]*\">(.*?)</a>",
                        _first(r'<p class="authors">(.*?)</p>', block) or "",
                        flags=re.S,
                    )
                ],
                summary=html_to_text(summary),
                categories=re.findall(
                    r'<span class="tag is-small[^"]*"[^>]*>([^<]+)</span>', block
                ),
                submitted=_iso_date(clean_text(submitted)) if submitted else None,
                doi=_first(r'href="https://doi\.org/([^"]+)"', block),
            )
        )
    return hits


def match_arxiv(article: JournalArticle, *, timeout_seconds: int, search_doi: bool = False) -> None:
    """Fill ``article.arxiv`` with its preprint, or leave it ``None`` when there is none."""
    queries = [(title_query(article.title), "title")]
    if search_doi:
        queries.append((article.doi, "doi"))
    if article.authors:
        # First and last author: enough to pin the paper, few enough to survive
        # name-spelling differences between the journal and arXiv.
        names = article.authors[:1] + article.authors[1:][-1:]
        queries.append((" ".join(names), "author"))

    scored: dict[str, ArxivHit] = {}
    for query, searchtype in queries:
        url = build_search_url(query, searchtype)
        article.arxiv_queries.append(url)
        try:
            html = fetch_html_page(url, timeout_seconds=timeout_seconds)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            article.arxiv_error = f"{type(exc).__name__}: {exc}"
            continue
        for hit in parse_search_results(html):
            score_hit(hit, article)
            if hit.match:
                scored.setdefault(hit.arxiv_id, hit)
        best = _best(scored.values())
        if best is not None and best.match in {"doi", "title"}:
            break

    best = _best(scored.values())
    article.arxiv = asdict(best) if best is not None else None
    article.arxiv_candidates = [
        asdict(hit) for hit in scored.values() if best is None or hit.arxiv_id != best.arxiv_id
    ]
    if article.arxiv is not None:
        article.arxiv_error = None


def score_hit(hit: ArxivHit, article: JournalArticle) -> None:
    hit.title_similarity = round(title_similarity(hit.title, article.title), 3)
    hit.author_overlap = round(author_overlap(hit.authors, article.authors), 3)
    same_first = bool(hit.authors and article.authors) and surname(hit.authors[0]) == surname(
        article.authors[0]
    )
    if hit.doi and hit.doi.lower() == article.doi.lower():
        hit.match = "doi"
    elif (
        hit.title_similarity >= TITLE_MATCH_SIMILARITY
        and hit.author_overlap >= TITLE_MATCH_AUTHOR_OVERLAP
    ):
        hit.match = "title"
    elif (
        same_first
        and hit.author_overlap >= AUTHOR_MATCH_OVERLAP
        and title_word_overlap(hit.title, article.title) >= AUTHOR_MATCH_MIN_WORD_OVERLAP
        and (hit.submitted is None or hit.submitted <= article.published)
    ):
        hit.match = "authors"


def _best(hits: Any) -> ArxivHit | None:
    rank = {"doi": 2, "title": 1, "authors": 0}
    hits = [hit for hit in hits if hit.match]
    if not hits:
        return None
    return max(hits, key=lambda h: (rank[h.match], h.title_similarity, h.author_overlap))


def title_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize_title(left), normalize_title(right)).ratio()


def title_word_overlap(left: str, right: str) -> float:
    left_words = set(normalize_title(left).split()) - TITLE_STOPWORDS
    right_words = set(normalize_title(right).split()) - TITLE_STOPWORDS
    if not left_words or not right_words:
        return 0.0
    return len(left_words & right_words) / len(left_words | right_words)


def normalize_title(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", folded.lower()).split())


def title_query(title: str) -> str:
    # Inline math and symbols make the search engine return nothing; plain words do.
    return " ".join(word for word in normalize_title(title).split() if len(word) > 1)


def surname(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    tokens = re.findall(r"[a-z][a-z'-]*", folded)
    return tokens[-1] if tokens else ""


def author_overlap(left: list[str], right: list[str]) -> float:
    left_names = {surname(name) for name in left if surname(name)}
    right_names = {surname(name) for name in right if surname(name)}
    if not left_names or not right_names:
        return 0.0
    return len(left_names & right_names) / max(len(left_names), len(right_names))


def split_author_string(value: str | None) -> list[str]:
    if not value:
        return []
    value = re.sub(r",?\s+and\s+", ", ", clean_text(value))
    return [name.strip() for name in value.split(",") if name.strip()]


def html_to_text(value: str | None) -> str:
    if not value:
        return ""
    return clean_text(unescape(re.sub(r"<[^>]+>", " ", unescape(value))).replace(" ,", ","))


def _rss_teaser(encoded: str | None) -> str:
    paragraphs = re.findall(r"<p>(.*?)</p>", encoded or "", flags=re.S)
    # First paragraph is the author list, last the citation line.
    return html_to_text(paragraphs[1]) if len(paragraphs) > 2 else ""


def _text(element: ElementTree.Element, path: str) -> str | None:
    found = element.find(path, RSS_NS)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _first(pattern: str, value: str) -> str | None:
    match = re.search(pattern, value, flags=re.S)
    return match.group(1) if match else None


def _iso_date(value: str) -> str | None:
    try:
        return datetime.strptime(value.strip(), "%d %B, %Y").date().isoformat()
    except ValueError:
        return None
