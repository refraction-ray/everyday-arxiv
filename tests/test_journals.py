import json
from datetime import date

import pytest

from arxiv_daily.cli import main
from arxiv_daily.journals import (
    abstract_from_inverted_index,
    JournalArticle,
    WeekNotOver,
    fetch_journal_week,
    fetch_nature_description,
    last_complete_week,
    match_arxiv,
    parse_crossref,
    parse_rss,
    parse_search_results,
    parse_week,
    prl_section_from_article_number,
    score_hit,
    split_author_string,
    title_query,
)
from arxiv_daily.library import build_library, daily_history, recommended_ids

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
  xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/"
  xmlns:dc="http://purl.org/dc/elements/1.1/"
  xmlns:content="http://purl.org/rss/1.0/modules/content/"
  xmlns="http://purl.org/rss/1.0/">
  <channel rdf:about="http://journals.aps.org/prl/"><title>PRL</title></channel>
  <item rdf:about="http://link.aps.org/doi/10.1103/aaaa-0001">
    <title>Diffusive Dynamics of Nonstabilizerness</title>
    <content:encoded><![CDATA[<p>Author(s): Zhenyu Xiao and Shinsei Ryu</p><p>Magic spreads diffusively.</p><p>[Phys. Rev. Lett. 137, 220401] Published Wed Nov 25, 2026</p>]]></content:encoded>
    <dc:creator>Zhenyu Xiao and Shinsei Ryu</dc:creator>
    <dc:source>Phys. Rev. Lett. 137, 220401 (2026)</dc:source>
    <prism:doi>10.1103/aaaa-0001</prism:doi>
    <prism:publicationDate>2026-11-25T10:00:00+00:00</prism:publicationDate>
    <prism:section>Quantum Information, Science, and Technology</prism:section>
  </item>
  <item rdf:about="http://link.aps.org/doi/10.1103/aaaa-0002">
    <title>Erratum: Something [Phys. Rev. Lett. &lt;b&gt;137&lt;/b&gt;, 018001 (2026)]</title>
    <dc:creator>A. Author</dc:creator>
    <prism:doi>10.1103/aaaa-0002</prism:doi>
    <prism:publicationDate>2026-11-24T10:00:00+00:00</prism:publicationDate>
  </item>
  <item rdf:about="http://link.aps.org/doi/10.1103/aaaa-0003">
    <title>Older Paper</title>
    <dc:creator>B. Author, C. Author, and D. Author</dc:creator>
    <prism:doi>10.1103/aaaa-0003</prism:doi>
    <prism:publicationDate>2026-11-13T10:00:00+00:00</prism:publicationDate>
    <prism:section>Condensed Matter and Materials</prism:section>
  </item>
</rdf:RDF>
"""

SEARCH_HTML = """
<li class="arxiv-result">
  <p class="list-title is-inline-block"><a href="https://arxiv.org/abs/2606.13606v2">arXiv:2606.13606</a></p>
  <div class="tags is-inline-block">
    <span class="tag is-small is-link tooltip is-tooltip-top" data-tooltip="Quantum Physics">quant-ph</span>
  </div>
  <span class="tag is-light is-size-7"><a class="" href="https://doi.org/10.1103/aaaa-0001">10.1103/aaaa-0001</a></span>
  <p class="title is-5 mathjax">
    <span class="search-hit mathjax">Diffusive</span> Dynamics of Nonstabilizerness
  </p>
  <p class="authors">
    <span>Authors:</span>
    <a href="/search/?searchtype=author&amp;query=Xiao%2C+Z">Zhenyu Xiao</a>,
    <a href="/search/?searchtype=author&amp;query=Ryu%2C+S">Shinsei Ryu</a>
  </p>
  <p class="abstract mathjax">
    <span class="abstract-short has-text-grey-dark mathjax" id="x">Short&hellip;</span>
    <span class="abstract-full has-text-grey-dark mathjax" id="y">Full abstract with $S_4$.
      <a class="is-size-7" style="white-space: nowrap;">Less</a>
    </span>
  </p>
  <p class="is-size-7"><span>Submitted</span> 20 July, 2026; <span class="has-text-black-bis has-text-weight-semibold">v1</span> submitted 11 June, 2026;</p>
</li>
"""


def _article(**overrides):
    values = {
        "doi": "10.1103/zzzz-9999",
        "url": "https://doi.org/10.1103/zzzz-9999",
        "title": "Diffusive Dynamics of Nonstabilizerness",
        "authors": ["Zhenyu Xiao", "Shinsei Ryu"],
        "section": "Quantum Information, Science, and Technology",
        "journal_ref": None,
        "published": "2026-11-25",
    }
    values.update(overrides)
    return JournalArticle(**values)


def test_parse_week_and_last_complete_week():
    assert parse_week("2026-W47") == (date(2026, 11, 16), date(2026, 11, 22))
    assert last_complete_week(date(2026, 11, 30)) == "2026-W48"
    assert last_complete_week(date(2026, 11, 29)) == "2026-W47"
    with pytest.raises(ValueError):
        parse_week("2026-47")


def test_parse_rss_reads_section_authors_and_teaser():
    articles = parse_rss(RSS)
    assert [a.doi for a in articles] == [
        "10.1103/aaaa-0001",
        "10.1103/aaaa-0002",
        "10.1103/aaaa-0003",
    ]
    first = articles[0]
    assert first.authors == ["Zhenyu Xiao", "Shinsei Ryu"]
    assert first.section == "Quantum Information, Science, and Technology"
    assert first.published == "2026-11-25"
    assert first.teaser == "Magic spreads diffusively."
    assert first.journal_ref == "Phys. Rev. Lett. 137, 220401 (2026)"
    assert articles[1].title.startswith("Erratum: Something [Phys. Rev. Lett. 137")


def test_split_author_string_handles_oxford_and():
    assert split_author_string("B. Author, C. Author, and D. Author") == [
        "B. Author",
        "C. Author",
        "D. Author",
    ]


def test_prl_section_from_article_number():
    assert prl_section_from_article_number("220401").startswith("Quantum Information")
    assert prl_section_from_article_number("217201").startswith("Statistical Physics")
    assert prl_section_from_article_number("226601") == "Condensed Matter and Materials"
    assert prl_section_from_article_number("12") is None


def test_parse_crossref_skips_unpublished_and_maps_section():
    payload = {
        "message": {
            "items": [
                {
                    "DOI": "10.1103/x1",
                    "title": ["A <i>quantum</i> result"],
                    "author": [{"given": "Ada", "family": "Lovelace"}],
                    "article-number": "220401",
                    "volume": "137",
                    "published-online": {"date-parts": [[2026, 11, 18]]},
                },
                {"DOI": "10.1103/x2", "title": ["Accepted only"]},
            ]
        }
    }
    articles = parse_crossref(payload, journal_abbrev="Phys. Rev. Lett.")
    assert len(articles) == 1
    assert articles[0].title == "A quantum result"
    assert articles[0].section.startswith("Quantum Information")
    assert articles[0].journal_ref == "Phys. Rev. Lett. 137, 220401 (2026)"


def test_fetch_journal_week_uses_rss_when_it_covers_the_week(monkeypatch):
    monkeypatch.setattr("arxiv_daily.journals.fetch_url", lambda url, **_: RSS)
    source, _, articles = fetch_journal_week(
        journal={"rss_url": "rss", "issn": "0031-9007", "abbrev": "PRL"},
        start=date(2026, 11, 23),
        end=date(2026, 11, 29),
        today=date(2026, 11, 30),
        timeout_seconds=1,
    )
    assert source == "rss"
    # The erratum is dropped; the article of the previous week is outside the window.
    assert [a.doi for a in articles] == ["10.1103/aaaa-0001"]


def test_fetch_journal_week_falls_back_to_crossref(monkeypatch):
    calls = []

    def fake_fetch(url, **_):
        calls.append(url)
        if url == "rss":
            return RSS
        return json.dumps({"message": {"items": []}}).encode()

    monkeypatch.setattr("arxiv_daily.journals.fetch_url", fake_fetch)
    source, query, _ = fetch_journal_week(
        journal={"rss_url": "rss", "issn": "0031-9007", "abbrev": "PRL"},
        start=date(2026, 11, 2),
        end=date(2026, 11, 8),
        today=date(2026, 11, 30),
        timeout_seconds=1,
    )
    assert source == "crossref"
    assert "from-online-pub-date%3A2026-11-02" in query


def test_fetch_journal_week_refuses_an_unfinished_week():
    with pytest.raises(WeekNotOver):
        fetch_journal_week(
            journal={"rss_url": "rss"},
            start=date(2026, 11, 23),
            end=date(2026, 11, 29),
            today=date(2026, 11, 27),
            timeout_seconds=1,
        )


def test_nature_week_uses_crossref_dates_and_pagination_and_joins_rss_teaser(monkeypatch):
    rss = RSS.replace(
        b"<prism:publicationDate>2026-11-25T10:00:00+00:00</prism:publicationDate>",
        b"<dc:date>2026-11-25</dc:date>",
    ).replace(
        b"<p>Author(s): Zhenyu Xiao and Shinsei Ryu</p><p>Magic spreads diffusively.</p><p>[Phys. Rev. Lett. 137, 220401] Published Wed Nov 25, 2026</p>",
        b"<p>Nature, Published online: 25 November 2026</p>Magic spreads diffusively.",
    )
    paper = {
        "DOI": "10.1103/AAAA-0001",
        "title": ["Quantum state &amp; large language models"],
        "author": [{"given": "Ada", "family": "Lovelace"}],
        "published-online": {"date-parts": [[2026, 11, 25]]},
        "volume": "654",
        "page": "101–107",
        "abstract": "<jats:p>Full abstract.</jats:p>",
    }
    notice = {**paper, "DOI": "10.1103/aaaa-0002", "title": ["Author Correction: A result"]}
    earlier = {
        **paper,
        "DOI": "10.1103/aaaa-0003",
        "published-online": {"date-parts": [[2026, 11, 13]]},
    }

    def fake_fetch(url, **_):
        if url == "rss":
            return rss
        items = [paper] if "cursor=%2A" in url else [notice, earlier]
        return json.dumps(
            {"message": {"items": items, "total-results": 3, "next-cursor": "more"}}
        ).encode()

    monkeypatch.setattr("arxiv_daily.journals.fetch_url", fake_fetch)
    source, query, articles = fetch_journal_week(
        journal={
            "provider": "nature",
            "name": "Nature",
            "abbrev": "Nature",
            "rss_url": "rss",
            "issn": "1476-4687",
        },
        start=date(2026, 11, 23),
        end=date(2026, 11, 29),
        today=date(2026, 11, 30),
        timeout_seconds=1,
    )
    assert source == "crossref" and "1476-4687" in query
    [article] = articles
    assert article.doi == "10.1103/aaaa-0001"
    assert article.section is None
    assert article.title == "Quantum state & large language models"
    assert article.authors == ["Ada Lovelace"]
    assert article.journal_ref == "Nature 654, 101–107 (2026)"
    assert article.teaser == "Magic spreads diffusively."
    assert article.abstract == "Full abstract."


def test_doi_search_finds_renamed_preprint(monkeypatch):
    article = _article(doi="10.1103/aaaa-0001", title="A completely different journal title")

    def fetch(url, **_):
        return SEARCH_HTML if "searchtype=doi" in url else ""

    monkeypatch.setattr("arxiv_daily.journals.fetch_html_page", fetch)
    match_arxiv(article, timeout_seconds=1, search_doi=True)
    assert article.arxiv["match"] == "doi"
    assert article.arxiv["arxiv_id"] == "2606.13606"
    assert len(article.arxiv_queries) == 2


@pytest.mark.parametrize(
    "body,expected",
    [
        (
            '<section data-title="Abstract"><h2>Abstract</h2><p>Full &amp; public text.</p></section>',
            ("Full & public text.", None),
        ),
        ('<section data-title="Introduction">', (None, "A teaser.")),
    ],
)
def test_nature_description_distinguishes_abstract_from_teaser(monkeypatch, body, expected):
    def fetch(url, **_):
        assert url == "https://www.nature.com/articles/s42256-026-01327-4"
        return '<meta name="dc.description" content="A teaser."/>' + body

    monkeypatch.setattr("arxiv_daily.journals.fetch_html_page", fetch)
    assert fetch_nature_description("10.1038/s42256-026-01327-4", timeout_seconds=1) == expected


def test_parse_search_results_and_doi_match():
    [hit] = parse_search_results(SEARCH_HTML)
    assert hit.arxiv_id == "2606.13606"
    assert hit.title == "Diffusive Dynamics of Nonstabilizerness"
    assert hit.authors == ["Zhenyu Xiao", "Shinsei Ryu"]
    assert hit.summary == "Full abstract with $S_4$."
    assert hit.submitted == "2026-06-11"
    assert hit.doi == "10.1103/aaaa-0001"
    score_hit(hit, _article(doi="10.1103/AAAA-0001", title="A Renamed Paper"))
    assert hit.match == "doi"


def test_score_hit_title_and_author_matches():
    [hit] = parse_search_results(SEARCH_HTML)
    score_hit(hit, _article())
    assert hit.match == "title"

    [hit] = parse_search_results(SEARCH_HTML)
    score_hit(hit, _article(title="Hydrodynamics of Magic in Symmetric Circuits"))
    assert hit.match is None

    [hit] = parse_search_results(SEARCH_HTML)
    score_hit(hit, _article(title="Diffusive Nonstabilizerness Dynamics in U(1) Circuits"))
    assert hit.match == "authors"

    [hit] = parse_search_results(SEARCH_HTML)
    score_hit(hit, _article(authors=["Someone Else", "Another Person"]))
    assert hit.match is None


def test_title_query_drops_math_markup():
    assert title_query("Strain-Tunable Polar Orders in ${\\mathrm{NbOCl}}_{2}$") == (
        "strain tunable polar orders in mathrm nbocl"
    )


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload) if not isinstance(payload, str) else payload)


def _library_tree(tmp_path):
    _write(
        tmp_path / "raw/2026-06-01/quant-ph.json",
        {"source": "catchup", "papers": [{"arxiv_id": "2606.00001v1", "title": "Seen"}]},
    )
    _write(
        tmp_path / "raw/2026-06-02/quant-ph.json",
        {"source": "api", "papers": [{"arxiv_id": "2606.00002", "title": "Cached"}]},
    )
    (tmp_path / "raw/2026-06-01/sources/2606.00001").mkdir(parents=True)
    (tmp_path / "raw/2026-06-01/sources/2606.00001/main.tex").write_text("x")
    _write(tmp_path / "reports/2026-06-01/recommendations.html", '<article id="paper-2606-00001">')
    _write(
        tmp_path / "reports/2026-06-02/recommendations.md",
        "# Recs\n## 1. 2606.00003v2 - T\nbody 2606.00002\n",
    )
    _write(tmp_path / "notes/2606.00001.md", "note")
    _write(
        tmp_path / "journals/prl/2026-W47.json",
        {
            "journal": "prl",
            "week": "2026-W47",
            "articles": [
                {"doi": "10.1103/a", "arxiv": {"arxiv_id": "2606.00001", "match": "doi"}},
                {"doi": "10.1103/b", "arxiv": None},
            ],
        },
    )


def _build(tmp_path):
    return build_library(
        raw_arxiv_dir=tmp_path / "raw",
        reports_dir=tmp_path / "reports",
        notes_dir=tmp_path / "notes",
        journals_dir=tmp_path / "journals",
    )


def test_library_joins_daily_traces(tmp_path):
    _library_tree(tmp_path)
    library = _build(tmp_path)
    seen = library["2606.00001"]
    assert seen["announced"] == ["2026-06-01"]
    assert seen["recommended"] == ["2026-06-01"]
    assert seen["note"].endswith("2606.00001.md")
    assert seen["sources"][0].endswith("sources/2606.00001")
    assert seen["published_in"][0]["doi"] == "10.1103/a"
    assert library["2606.00002"]["cached"] == ["2026-06-02"]
    # Only Markdown headings count as recommendations, not body mentions.
    assert library["2606.00002"]["recommended"] == []
    assert library["2606.00003"]["recommended"] == ["2026-06-02"]

    assert daily_history(seen)["status"] == "recommended"
    assert daily_history(library["2606.00002"])["status"] == "seen_not_recommended"
    assert daily_history(None)["status"] == "unseen"


def test_recommended_ids_from_html_anchors(tmp_path):
    _write(tmp_path / "recommendations.html", 'id="paper-2611-34921" id="paper-2611-34921"')
    assert recommended_ids(tmp_path) == ["2611.34921"]


def test_abstract_from_inverted_index():
    index = {"Magic": [0], "spreads": [1], "diffusively.": [3], "slowly": [2]}
    assert abstract_from_inverted_index(index) == "Magic spreads slowly diffusively."
    assert abstract_from_inverted_index(None) is None


def test_fetch_journal_cli_writes_cache_with_daily_history(tmp_path, monkeypatch):
    _library_tree(tmp_path)
    config = tmp_path / "config.toml"
    config.write_text(f"""
[paths]
raw_arxiv_dir = "{tmp_path / 'raw'}"
raw_journals_dir = "{tmp_path / 'out'}"
reports_dir = "{tmp_path / 'reports'}"
notes_dir = "{tmp_path / 'notes'}"
library_path = "{tmp_path / 'index/papers.jsonl'}"

[journals.prl]
rss_url = "rss"
sections = ["Quantum Information, Science, and Technology"]
""")
    article = _article(doi="10.1103/q", section="Quantum Information, Science, and Technology")
    other = _article(doi="10.1103/c", section="Condensed Matter and Materials")
    monkeypatch.setattr(
        "arxiv_daily.cli.fetch_journal_week",
        lambda **_: ("rss", "rss", [article, other]),
    )

    def fake_match(target, **_):
        target.arxiv = {"arxiv_id": "2606.00001", "match": "doi"}

    monkeypatch.setattr("arxiv_daily.cli.match_arxiv", fake_match)
    monkeypatch.setattr("arxiv_daily.cli.fetch_openalex_abstract", None)
    assert main(["fetch-journal", "--week", "2026-W47", "--config", str(config)]) == 0

    payload = json.loads((tmp_path / "out/prl/2026-W47.json").read_text())
    assert payload["count"] == 1 and payload["published_count"] == 2
    assert payload["section_counts"]["Condensed Matter and Materials"] == 1
    assert payload["articles"][0]["daily"]["status"] == "recommended"
    assert (tmp_path / "index/papers.jsonl").exists()
    assert payload["articles"][0]["abstract"] is None

    # Without a preprint, the abstract comes from OpenAlex.
    def no_match(target, **_):
        target.arxiv = None

    monkeypatch.setattr("arxiv_daily.cli.match_arxiv", no_match)
    monkeypatch.setattr(
        "arxiv_daily.cli.fetch_openalex_abstract", lambda doi, **_: f"Abstract {doi}"
    )
    assert main(["fetch-journal", "--week", "2026-W47", "--refresh", "--config", str(config)]) == 0
    payload = json.loads((tmp_path / "out/prl/2026-W47.json").read_text())
    assert payload["articles"][0]["abstract"] == "Abstract 10.1103/q"

    # An existing week is not re-fetched without --refresh.
    monkeypatch.setattr("arxiv_daily.cli.fetch_journal_week", None)
    assert main(["fetch-journal", "--week", "2026-W47", "--config", str(config)]) == 0


def test_nature_cli_keeps_unsectioned_articles_and_enriches_abstracts(tmp_path, monkeypatch):
    _library_tree(tmp_path)
    config = tmp_path / "config.toml"
    config.write_text(f"""
[paths]
raw_arxiv_dir = "{tmp_path / 'raw'}"
raw_journals_dir = "{tmp_path / 'out'}"
reports_dir = "{tmp_path / 'reports'}"
notes_dir = "{tmp_path / 'notes'}"
library_path = "{tmp_path / 'index/papers.jsonl'}"
""")
    preprint = _article(doi="10.1038/matched", section=None, abstract="Crossref text")
    openalex = _article(doi="10.1038/indexed", section=None, abstract="Crossref text")
    publisher = _article(doi="10.1038/unindexed", section=None)
    monkeypatch.setattr(
        "arxiv_daily.cli.fetch_journal_week",
        lambda **_: ("crossref", "query", [preprint, openalex, publisher]),
    )

    def match(article, *, search_doi, **_):
        assert search_doi
        if article is preprint:
            article.arxiv = {"arxiv_id": "2606.00001", "summary": "arXiv", "match": "doi"}

    def openalex_abstract(doi, **_):
        return "OpenAlex text" if doi == openalex.doi else None

    def publisher_description(doi, **_):
        assert doi == publisher.doi
        return "Publisher text", None

    monkeypatch.setattr("arxiv_daily.cli.match_arxiv", match)
    monkeypatch.setattr("arxiv_daily.cli.fetch_openalex_abstract", openalex_abstract)
    monkeypatch.setattr("arxiv_daily.cli.fetch_nature_description", publisher_description)
    assert (
        main(
            [
                "fetch-journal",
                "--journal",
                "natmachintell",
                "--week",
                "2026-W47",
                "--config",
                str(config),
            ]
        )
        == 0
    )
    payload = json.loads((tmp_path / "out/natmachintell/2026-W47.json").read_text())
    assert payload["section_counts"] == {"Unsectioned": 3}
    assert payload["sections"] is None and payload["count"] == 3
    matched, indexed, unindexed = payload["articles"]
    assert matched["daily"]["status"] == "recommended"
    assert matched["abstract"] is None and matched["arxiv"]["summary"] == "arXiv"
    assert indexed["abstract"] == "OpenAlex text"
    assert unindexed["abstract"] == "Publisher text"
