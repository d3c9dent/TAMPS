"""Offline publisher/registry transport and mathematical source-boundary checks."""

import json
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from tamps import literature as lit


DOI = "10.1007/s00000-000-0000-0"
SOURCE_ID = "doi:" + DOI
HYP = "If every summand is zero, the finite sum is zero."
PAGE = f"""
<html><head><meta name="citation_doi" content="{DOI}">
<meta name="citation_title" content="An offline test article"></head>
<section data-title="Abstract"><div class="c-article-section__content" id="Abs1-content">
Strict positivity is impossible.</div></section>
<div class="c-article-section__content" id="Sec1-content"><h3>Theorem 1</h3>
<div>{HYP}</div><h3>Lemma 2</h3>Every positive summand contributes to the sum.</div>
<div class="c-article-section__content" id="Bib1-content">A theorem in a cited book</div></html>
"""
BOOK = {"DOI": "10.5555/1000", "type": "book", "title": ["A mathematical book"]}
ARTICLE = {"DOI": DOI, "type": "journal-article", "title": ["An offline test article"],
           "URL": "https://unregistered.example/a"}


def fetch(monkeypatch, records, html=PAGE):
    calls = []

    def get(url, limit):
        calls.append(url)
        if "export.arxiv.org/api/" in url:
            return b"<feed/>"
        if "api.crossref.org/works" in url:
            return json.dumps({"message": {"items": records}}).encode()
        assert url == "https://link.springer.com/article/" + DOI
        return html.encode()

    monkeypatch.setattr(lit, "_get", get)
    return calls


def review(source=SOURCE_ID, quote=HYP, locator="Theorem 1"):
    return {"verified": [{"source_id": source, "statement_quote": quote,
                          "theorem_number": locator, "applicability": "Exact finite sum"}], "unresolved": []}


def test_registry_and_full_text_with_public_only_query(monkeypatch):
    requests = fetch(monkeypatch, [BOOK, ARTICLE])
    found = lit.lookup(["privateprojectname convexity inequality"], [])
    assert len(requests) == 3
    assert [urlsplit(u).hostname for u in requests] == ["export.arxiv.org", "api.crossref.org", "link.springer.com"]
    assert parse_qs(urlsplit(requests[1]).query)["query.bibliographic"] == ["convexity inequality"]
    assert all("privateprojectname" not in u for u in requests)
    assert len(found["discovery_only"]) == 2 and len(found["sources"]) == 1
    text = found["sources"][0]["text"]
    assert HYP in text and "Strict positivity" not in text and "cited book" not in text
    assert lit.grounded_checks(found, review())["verified"][0]["url"] == requests[2]
    for invalid in [review("doi:10.5555/1000"), review(quote="Strict positivity is impossible."),
                    review(locator="Theorem 10"), review(quote="Every positive summand contributes to the sum.")]:
        assert not lit.grounded_checks(found, invalid)["verified"]


def test_registry_metadata_and_landing_pages_cannot_support_proof(monkeypatch):
    for html in [PAGE.replace('id="Sec1-content"', 'id="Abs1-content"'), PAGE.replace(DOI, DOI + "-other")]:
        fetch(monkeypatch, [ARTICLE], html)
        found = lit.lookup(["series"], [])
        assert found["discovery_only"] and not found["sources"]
        assert not lit.grounded_checks(found, review())["verified"]


@pytest.mark.parametrize("url", [
    "https://unregistered.example/article/" + DOI,
    "http://link.springer.com/article/" + DOI,
    "https://user@link.springer.com/article/" + DOI,
    "https://link.springer.com:443/article/" + DOI,
    "https://link.springer.com/article/10.8888/other",
    "https://api.crossref.org/unrecognized-endpoint",
])
def test_only_fixed_authoritative_routes(url):
    with pytest.raises(ValueError):
        lit._route(url)


def test_redirect_stays_with_provider():
    with pytest.raises(ValueError, match="cross-provider"):
        lit.ResearchRedirect("https://api.crossref.org/works").redirect_request(
            Request("https://api.crossref.org/works"), None, 302, "", {},
            "https://link.springer.com/article/" + DOI
        )


def test_no_second_search_without_public_terms(monkeypatch):
    calls = fetch(monkeypatch, [])
    found = lit.lookup(["privateprojectname"], [])
    assert not found["sources"]
    assert len(calls) == 1

def test_anonymous_publisher_hop_is_bound_to_original_document():
    paper = "https://link.springer.com/article/" + DOI
    redirect = lit.ResearchRedirect(paper)
    valid = "https://idp.springer.com/authorize?redirect_uri=" + paper
    assert redirect.redirect_request(Request(paper), None, 302, "", {}, valid).full_url == valid
    for bad in [valid + "-other", valid.replace("/authorize?", "/other?"), valid.replace("https://idp", "http://idp")]:
        with pytest.raises(ValueError):
            redirect.redirect_request(Request(paper), None, 302, "", {}, bad)
