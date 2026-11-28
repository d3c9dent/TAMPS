"""Bounded arXiv search and original-source evidence for a literature-authorized cycle."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

IDENTIFIER = re.compile(r"(?:\d{4}\.\d{4,5}|math(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?")
PUBLIC_TERMS = frozenset("""
algebra algebraic analysis asymptotic bilinear boundary cancellation combinatorics compactness
concentration conservation convex convexity coupling decomposition density differential diffusion
discrete distribution duality dynamics elliptic energy entropy equation estimate extremal field
finite fourier fractional functional game geometric geometry graph group harmonic heat
homological hyperbolic identity inequality integral interpolation invariant kernel lattice limit
linear logarithmic manifold markov martingale measure modular monotonicity nonlinear number
operator optimal optimization parabolic partition perturbation polynomial potential probability
projection quadratic random recurrence regularity representation series singular sobolev space
spectral stochastic sum summation symmetry telescoping topology transform transport uniform
variational variation vector wave weak weighted
""".split())


class ArticleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.ignored = 0
        self.in_article = False
        self.title = False
        self.title_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.in_article = True
        if tag == "title":
            self.title = True
        if tag in ("script", "style"):
            self.ignored += 1
        if tag == "math" and self.in_article and not self.ignored:
            alt = dict(attrs).get("alttext")
            if alt:
                self.parts.append(alt)

    def handle_endtag(self, tag):
        if tag == "article":
            self.in_article = False
        if tag == "title":
            self.title = False
        if tag in ("script", "style"):
            self.ignored = max(0, self.ignored - 1)

    def handle_data(self, data):
        if self.in_article and not self.ignored:
            self.parts.append(data)
        if self.title:
            self.title_parts.append(data)


class ArxivRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {"arxiv.org", "export.arxiv.org"}:
            raise ValueError("arXiv requested a redirect outside its HTTPS origins")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, limit: int) -> bytes:
    request = Request(url, headers={"User-Agent": "TAMPS/0.1.0 mathematical-literature-client"})
    with build_opener(ArxivRedirect()).open(request, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("source exceeds the configured reader bound")
    return data


def lookup(public_keywords: list[str], arxiv_ids: list[str]) -> dict:
    """Send bounded public vocabulary or identifiers, never the manuscript or raw model query."""
    words = sorted(set(re.findall(r"[a-z]+", " ".join(public_keywords).lower())) & PUBLIC_TERMS)[:5]
    ids = list(dict.fromkeys(item for item in arxiv_ids if IDENTIFIER.fullmatch(item)))[:3]
    query = " AND ".join("all:" + word for word in words) or "cat:math.*"
    evidence: dict = {"query": query, "identifiers": ids.copy(), "sources": [], "issues": [], "unavailable": False}
    if not ids:
        url = "https://export.arxiv.org/api/query?" + urlencode({"search_query": query, "max_results": 3})
        try:
            feed = _get(url, 250_000)
            if b"<!ENTITY" in feed or b"<!DOCTYPE" in feed:
                raise ValueError("unexpected XML declarations")
            for item in ET.fromstring(feed).findall("{http://www.w3.org/2005/Atom}entry"):
                link = item.findtext("{http://www.w3.org/2005/Atom}id", "")
                identifier = link.partition("/abs/")[2]
                if IDENTIFIER.fullmatch(identifier):
                    ids.append(identifier)
        except (HTTPError, URLError, OSError, ValueError, ET.ParseError) as exc:
            evidence["issues"].append(str(exc))
            evidence["unavailable"] = True
    for identifier in ids[:3]:
        url = "https://arxiv.org/html/" + identifier
        try:
            page = _get(url, 3_000_000)
            parser = ArticleText()
            parser.feed(page.decode("utf-8"))
            body = " ".join(" ".join(parser.parts).split())
            if not body:
                raise ValueError("article HTML body unavailable")
            evidence["sources"].append({"id": identifier, "url": url, "title": " ".join(parser.title_parts).strip(),
                                        "sha256": hashlib.sha256(page).hexdigest(),
                                        "text": body[:65_000], "truncated": len(body) > 65_000})
        except (HTTPError, URLError, OSError, ValueError) as exc:
            evidence["issues"].append(f"{identifier}: {exc}")
            if not isinstance(exc, HTTPError) or exc.code >= 500 or exc.code == 429:
                evidence["unavailable"] = True
    return evidence


def grounded_checks(retrieved: dict, assessment: dict) -> dict:
    """A claimed theorem needs an identifiable passage in a retrieved original source."""
    sources = {item["id"]: item for item in retrieved["sources"]}
    result: dict = {"verified": [], "unresolved": retrieved["issues"] + assessment["unresolved"]}
    for check in assessment["verified"]:
        source = sources.get(check["source_id"])
        quote = " ".join(check["statement_quote"].split())
        if (source and quote and quote in source["text"] and
                all(str(value).strip() for value in check.values())):
            result["verified"].append({**check, "title": source["title"], "url": source["url"],
                                       "sha256": source["sha256"]})
        else:
            result["unresolved"].append(f"Original-source grounding failed for {check['source_id']}.")
    return result
