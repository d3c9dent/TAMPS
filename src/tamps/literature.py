"""Bounded mathematical literature discovery and original-source evidence."""

from __future__ import annotations

from . import __version__

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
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


DOI = re.compile(r"10\.\d{4,9}/[a-zA-Z0-9][a-zA-Z0-9._()+:-]{0,160}")
_PUBLISHER_DOI = re.compile(r"10\.(?:1007|1186)/[a-zA-Z0-9][a-zA-Z0-9._()-]{0,145}")
_SPRINGER = {"link.springer.com", "link.springernature.com"}
_PUBLISHED_TYPES = {"journal-article", "book", "monograph", "edited-book", "book-chapter"}
_THEOREM = re.compile(r"\b(?:theorem|lemma|proposition|corollary)\s+(?:[a-z]?\d+(?:\.\d+)*[a-z]?|[a-z])\b", re.I)


def _route(url: str) -> str:
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc != u.hostname or u.fragment:
        raise ValueError("Unsupported research source URL")
    if u.netloc == "api.crossref.org" and u.path == "/works":
        return "crossref"
    if u.netloc in {"export.arxiv.org", "arxiv.org"}:
        if u.path == "/api/query" or (u.path.startswith("/html/") and IDENTIFIER.fullmatch(u.path[6:])):
            return "arxiv"
    if u.netloc in _SPRINGER and u.path.startswith("/article/") and _PUBLISHER_DOI.fullmatch(u.path[9:]):
        return "springer"
    raise ValueError("Unsupported research source origin or document path")


class ResearchRedirect(HTTPRedirectHandler):
    def __init__(self, original: str):
        self.original = original

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination, original = urlsplit(newurl), urlsplit(self.original)
        family = _route(self.original)
        if family == "springer" and destination.netloc == "idp.springer.com":
            # The publisher performs an anonymous two-hop access check. Each
            # hop must point back to the original DOI. Never send credentials.
            target = parse_qs(destination.query).get("redirect_uri", [])
            if (destination.scheme != "https" or destination.fragment or
                    destination.path not in {"/authorize", "/transit"} or len(target) != 1 or
                    _route(target[0]) != "springer" or urlsplit(target[0]).path != original.path):
                raise ValueError("Unsupported publisher access redirect")
        elif _route(newurl) != family or (family == "springer" and destination.path != original.path):
            raise ValueError("Research source attempted a cross-provider or cross-document redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, limit: int) -> bytes:
    _route(url)
    request = Request(url, headers={"User-Agent": f"TAMPS/{__version__} mathematical-literature-client"})
    with build_opener(ResearchRedirect(url)).open(request, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("source exceeds the configured reader bound")
    return data


class SpringerBody(HTMLParser):
    """Read numbered full-text sections. Abstracts and bibliographies have distinct section IDs."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.ignored = 0
        self.parts: list[str] = []
        self.doi = ""
        self.title = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            if attributes.get("name") == "citation_doi":
                self.doi = attributes.get("content", "").lower()
            elif attributes.get("name") == "citation_title":
                self.title = attributes.get("content", "")
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif ("c-article-section__content" in attributes.get("class", "").split()
                  and re.fullmatch(r"Sec[\d.]+-content", attributes.get("id", ""))):
                self.depth = 1
        if tag in {"script", "style"}:
            self.ignored += 1
        if self.depth and not self.ignored and tag in {"math", "img"}:
            alt = attributes.get("alttext") or attributes.get("alt")
            if alt:
                self.parts.append(alt)

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1
        if tag in {"script", "style"} and self.ignored:
            self.ignored -= 1

    def handle_data(self, text):
        if self.depth and not self.ignored:
            self.parts.append(text)


def _published(words: list[str], evidence: dict) -> None:
    """Discover deposited journal/book metadata, then open up to three supported articles."""
    params = {"query.bibliographic": " ".join(words), "rows": 10, "select": "DOI,title,type"}
    url = "https://api.crossref.org/works?" + urlencode(params)
    try:
        data = json.loads(_get(url, 300_000))
        items = data["message"]["items"]
        if not isinstance(items, list):
            raise ValueError("Unexpected Crossref response")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        evidence["issues"].append(f"Crossref lookup failed: {exc}")
        evidence["unavailable"] = True
        return
    opened = 0
    records = []
    for item in items[:10]:
        if not isinstance(item, dict):
            continue
        doi, title, kind = item.get("DOI"), item.get("title"), item.get("type")
        if (not isinstance(doi, str) or not DOI.fullmatch(doi) or kind not in _PUBLISHED_TYPES
                or not isinstance(title, list) or not title or not isinstance(title[0], str)):
            continue
        # URLs deposited by third parties are never used as fetch targets.
        records.append({"doi": doi.lower(), "title": title[0][:500], "type": kind})
        if opened >= 3 or kind != "journal-article" or not _PUBLISHER_DOI.fullmatch(doi):
            continue
        opened += 1
        url = "https://link.springer.com/article/" + doi
        try:
            page = _get(url, 3_000_000)
            parser = SpringerBody()
            parser.feed(page.decode("utf-8"))
            body = " ".join(" ".join(parser.parts).split())
            if not body or not parser.title.strip() or parser.doi != doi.lower():
                raise ValueError("Matching publisher full-text sections unavailable")
            evidence["sources"].append({
                "id": "doi:" + doi.lower(), "url": url, "title": parser.title,
                "sha256": hashlib.sha256(page).hexdigest(), "provider": "Springer Nature",
                "text": body[:65_000], "truncated": len(body) > 65_000,
            })
        except (ValueError, OSError) as exc:
            evidence["issues"].append(f"{doi}: {exc}")
            if isinstance(exc, URLError) and (not isinstance(exc, HTTPError) or exc.code >= 500 or exc.code == 429):
                evidence["unavailable"] = True
    evidence["discovery_only"] = records


def _published_witness(body: str, statement_quote: str, locator: str) -> bool:
    heading = _THEOREM.search(" ".join(locator.split()))
    if not heading or not statement_quote:
        return False
    # Require a matching numbered result in the neighborhood of the verbatim passage.
    # Numerical boundaries keep Theorem 1 distinct from Theorem 10 or 1.1.
    pattern = re.compile(r"\b" + re.escape(heading.group()) + r"(?![a-z0-9]|\.\d)", re.I)
    for match in pattern.finditer(body):
        boundary = _THEOREM.search(body, match.end(), match.end() + 2600)
        end = boundary.start() if boundary else match.end() + 2600
        if statement_quote in body[match.start():end]:
            return True
    return False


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
    if not evidence["sources"] and words:
        _published(words, evidence)
    return evidence


def grounded_checks(retrieved: dict, assessment: dict) -> dict:
    """A claimed theorem needs an identifiable passage in a retrieved original source."""
    sources = {item["id"]: item for item in retrieved["sources"]}
    result: dict = {"verified": [], "unresolved": retrieved["issues"] + assessment["unresolved"]}
    for check in assessment["verified"]:
        source = sources.get(check["source_id"])
        quote = " ".join(check["statement_quote"].split())
        if (source and quote and quote in source["text"] and
                (source.get("provider") != "Springer Nature" or
                 _published_witness(source["text"], quote, check["theorem_number"])) and
                all(str(value).strip() for value in check.values())):
            result["verified"].append({**check, "title": source["title"], "url": source["url"],
                                       "sha256": source["sha256"]})
        else:
            result["unresolved"].append(f"Original-source grounding failed for {check['source_id']}.")
    return result
