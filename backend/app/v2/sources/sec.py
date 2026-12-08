"""SEC EDGAR access: throttled, allowlisted, no redirects; plus offline parsers for tickers, filings and 10-K sections."""
import re
import time
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bs4 import BeautifulSoup

from backend.app.v2.sources import SourceError

PAGE_NAME = r"CIK\d{10}-submissions-\d{3}\.json"  # older pages listed in submissions["filings"]["files"]
ALLOWED = (
    r"https://www\.sec\.gov/files/company_tickers\.json",
    r"https://data\.sec\.gov/submissions/CIK\d{10}\.json",
    rf"https://data\.sec\.gov/submissions/{PAGE_NAME}",
    r"https://data\.sec\.gov/api/xbrl/companyfacts/CIK\d{10}\.json",
    r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d+/[A-Za-z0-9._-]+\.htm",
)
MAX_BYTES = 20 * 1024 * 1024
MAX_SECTION_WORDS = 30000
MAX_SUBMISSION_PAGES = 15  # ~one month of filings per page; a 10-K filed months back can sit ~10 pages deep
MIN_SECTION_WORDS = 200
HEADING_RE = {
    "1": r"^item\s*1\s*[.:\-—]",
    "1a": r"^item\s*1a\s*[.:\-—]",
    "1b": r"^item\s*1b\s*[.:\-—]",
    "2": r"^item\s*2\s*[.:\-—]",
    "7": r"^item\s*7\s*[.:\-—]",
    "7a": r"^item\s*7a\s*[.:\-—]",
    "8": r"^item\s*8\s*[.:\-—]",
}
# For each section: its start heading and the headings that end it.
SECTION_SPANS = {
    "item1": ("1", ("1a", "1b", "2")),
    "item1a": ("1a", ("1b", "2")),
    "item7": ("7", ("7a", "8")),
}


class NoRedirect(HTTPRedirectHandler):
    """Refuse redirects so a response can only come from the allowlisted URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SecFetcher:
    """Sequential use only. At least 1.0 s between requests; no retries; no redirects."""

    def __init__(self, user_agent, *, opener=None, sleep=time.sleep, clock=time.monotonic, timeout=30):
        if not user_agent or not user_agent.strip():
            raise SourceError("config_error", "SEC_USER_AGENT is not set")
        self.user_agent = user_agent.strip()
        self.opener = opener or build_opener(NoRedirect()).open
        self.sleep = sleep
        self.clock = clock
        self.timeout = timeout
        self.last = None

    def fetch(self, url):
        if not any(re.fullmatch(pattern, url) for pattern in ALLOWED):
            raise SourceError("forbidden_url", "URL is not on the SEC allowlist")
        if self.last is not None:
            wait = 1.0 - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
        self.last = self.clock()
        request = Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity"})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                body = response.read(MAX_BYTES + 1)
        except HTTPError as exc:
            raise SourceError("http_error", f"SEC returned HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise SourceError("network_error", "SEC request failed") from None
        if len(body) > MAX_BYTES:
            raise SourceError("too_large", "SEC response exceeds the 20 MB limit")
        return body


def cik_for(tickers, symbol):
    """Map a ticker to a 10-digit CIK using the SEC company_tickers.json shape."""
    for row in tickers.values():
        if row.get("ticker") == symbol:
            return f"{int(row['cik_str']):010d}"
    raise SourceError("unknown_symbol", f"{symbol} is not in the SEC ticker file")


def latest_10k_from_arrays(arrays, cik, cutoff_date):
    """Return the most recent 10-K filed on or before cutoff_date (YYYY-MM-DD) from parallel filing arrays.

    `arrays` is either submissions["filings"]["recent"] or the top level of an older submissions page.
    Returns None when no 10-K is on or before the cutoff.
    """
    cutoff = date.fromisoformat(cutoff_date)
    best = None
    for index, form in enumerate(arrays["form"]):
        filed = arrays["filingDate"][index]
        if form != "10-K" or date.fromisoformat(filed) > cutoff:
            continue
        if best is None or filed > arrays["filingDate"][best]:
            best = index
    if best is None:
        return None
    accession = arrays["accessionNumber"][best]
    document = arrays["primaryDocument"][best]
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.htm", document):
        raise SourceError("failed_validation", "Unexpected 10-K document name")
    return {
        "accession": accession,
        "filed": arrays["filingDate"][best],
        "report_date": arrays["reportDate"][best],
        "document": document,
        "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{document}",
    }


def latest_10k(submissions, cik, cutoff_date):
    """Return the most recent 10-K filed on or before cutoff_date (YYYY-MM-DD) in the recent filings."""
    filing = latest_10k_from_arrays(submissions["filings"]["recent"], cik, cutoff_date)
    if filing is None:
        raise SourceError("no_filing", f"No 10-K for CIK {cik} on or before {cutoff_date}")
    return filing


def older_pages(submissions, cutoff_date, max_pages=MAX_SUBMISSION_PAGES):
    """URLs of older submissions pages that can hold filings on or before cutoff_date, newest first.

    A page qualifies when its filingFrom is on or before the cutoff. Pages are ordered by filingTo, newest first.
    """
    cutoff = date.fromisoformat(cutoff_date)
    candidates = []
    for item in submissions["filings"].get("files", []):
        name = item.get("name", "")
        if not re.fullmatch(PAGE_NAME, name):
            continue
        try:
            if date.fromisoformat(item["filingFrom"]) > cutoff:
                continue
            filed_to = date.fromisoformat(item["filingTo"])
        except (KeyError, TypeError, ValueError):
            continue
        candidates.append((filed_to, name))
    candidates.sort(reverse=True)
    return [f"https://data.sec.gov/submissions/{name}" for _, name in candidates[:max_pages]]


def _lines(html):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    lines = []
    for raw in soup.get_text("\n").split("\n"):
        line = " ".join(raw.split())
        if line:
            lines.append(line)
    return lines


def extract_sections(html):
    """Split a 10-K into item1, item1a and item7 text. Falls back to one 'full' section when no headings match."""
    lines = _lines(html)
    found = {}
    for key, pattern in HEADING_RE.items():
        found[key] = [i for i, line in enumerate(lines) if re.search(pattern, line, re.IGNORECASE)]
    sections = []
    for name, (start_key, end_keys) in SECTION_SPANS.items():
        ends = sorted(i for key in end_keys for i in found[key])
        best = None
        for start in found[start_key]:
            end = next((e for e in ends if e > start), len(lines))
            if best is None or end - start > best[1] - best[0]:
                best = (start, end)
        if best is None:
            continue
        words = "\n".join(lines[best[0]:best[1]]).split()
        if len(words) < MIN_SECTION_WORDS:
            continue
        if len(words) > MAX_SECTION_WORDS:
            words = words[:MAX_SECTION_WORDS]
        sections.append({"section": name, "text": " ".join(words)})
    if not sections:
        words = " ".join(lines).split()[:MAX_SECTION_WORDS]
        return [{"section": "full", "text": " ".join(words)}]
    return sections
