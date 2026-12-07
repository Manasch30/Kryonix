import io
import re
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup, Tag
from pypdf import PdfReader
from kryonix.providers.base import FetchedSource

_STATS_NOISE_TAGS = ("script", "style", "nav", "footer", "noscript", "aside", "form", "annotation", "annotation-xml")


def _is_equation_or_layout_table(table: Tag) -> bool:
    """Skip LaTeX/arXiv equation-numbering tables and empty presentation tables."""
    classes = " ".join(table.get("class") or []).lower()
    role = str(table.get("role") or "").lower()
    if "ltx_equation" in classes or "ltx_eqn" in classes or role == "presentation":
        return True
    rows = table.find_all("tr")
    if not rows:
        return True
    # Single-row table ending in an equation label like (1) or (2.3)
    if len(rows) == 1:
        cells = [c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])]
        non_empty = [c for c in cells if c]
        if len(non_empty) <= 2 and any(re.fullmatch(r"\(\d+(?:\.\d+)?\)", c) for c in non_empty):
            return True
    return False


def _serialize_html_table(table: Tag) -> str:
    """Convert an HTML data table into compact Markdown pipe rows preserving all cell values."""
    caption_tag = table.find("caption")
    caption = " ".join(caption_tag.get_text(" ", strip=True).split()) if caption_tag else ""
    row_lines: list[str] = []
    for tr in table.find_all("tr"):
        cells = [
            " ".join(c.get_text(" ", strip=True).replace("\u2061", "").replace("\u200b", "").split()).replace("|", "/")
            for c in tr.find_all(["th", "td"])
        ]
        if any(cells):
            row_lines.append("| " + " | ".join(cells) + " |")
    if not row_lines:
        return ""
    header = f"[TABLE] {caption}".strip() if caption else "[TABLE]"
    return f"{header}\n" + "\n".join(row_lines)


def _extract_html_text(soup: BeautifulSoup, max_chars: int) -> tuple[str, str]:
    """Extract clean article text while preserving short section headings, inline math, and tables."""
    for tag in soup(list(_STATS_NOISE_TAGS)):
        tag.decompose()
    # Decompose top-level site headers outside main/article while keeping paper title headers inside article
    for hdr in soup.find_all("header"):
        if not hdr.find_parent(["article", "main"]):
            hdr.decompose()

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    content_root = soup.find("article") or soup.find("main") or soup.find("body") or soup

    # Replace data tables in-place with structured [TABLE] pipe blocks
    for table in list(content_root.find_all("table")):
        if _is_equation_or_layout_table(table):
            table.decompose()
            continue
        table_text = _serialize_html_table(table)
        placeholder = soup.new_tag("p", attrs={"data-kryonix-table": "1"})
        placeholder.string = table_text
        table.replace_with(placeholder)

    blocks: list[str] = []
    seen_recent: set[str] = set()
    block_tags = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "figcaption", "dt", "dd")
    for el in content_root.find_all(block_tags):
        # Skip outer container tags whose nested children are already collected
        if el.name == "li" and el.find("p"):
            continue
        if el.get("data-kryonix-table") == "1":
            txt = el.get_text("\n", strip=True)
            if txt and txt not in seen_recent:
                blocks.append(txt)
                seen_recent.add(txt)
            continue

        txt = " ".join(el.get_text(" ", strip=True).replace("\u2061", "").replace("\u200b", "").split())
        if not txt:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            if len(txt) >= 2 and len(txt) <= 180:
                heading_line = f"## {txt}"
                if heading_line not in seen_recent:
                    blocks.append(heading_line)
                    seen_recent.add(heading_line)
        elif len(txt) > 15:
            if txt not in seen_recent:
                blocks.append(txt)
                seen_recent.add(txt)

    text = "\n\n".join(blocks)
    if len(text) < 200:
        fallback_lines = [line.strip() for line in content_root.stripped_strings if len(line.strip()) > 15]
        text = "\n\n".join(fallback_lines) or " ".join(content_root.stripped_strings)

    return (title, text[:max_chars])


class HttpSourceFetchProvider:
    """Live web and PDF content fetcher with clean table, heading, and PDF extraction (Section 12)."""

    def __init__(self, timeout_seconds: float = 15.0, max_chars: int = 100000):
        self.timeout_seconds = timeout_seconds
        self.max_chars = max_chars
        self.call_count = 0
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/pdf,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _extract_pdf_text(self, raw_bytes: bytes, fallback_title: str) -> tuple[str, str]:
        """Extract clean readable text and metadata title from raw PDF bytes."""
        reader = PdfReader(io.BytesIO(raw_bytes))
        meta_title = ""
        if reader.metadata and getattr(reader.metadata, "title", None):
            meta_title = str(reader.metadata.title).strip()

        chunks: list[str] = []
        total_len = 0
        for page in reader.pages:
            try:
                page_text = page.extract_text() or ""
            except Exception:
                continue
            # Unwrap line-break hyphens and collapse noisy single newlines while keeping paragraphs
            cleaned = re.sub(r"-\n([a-z])", r"\1", page_text)
            cleaned = re.sub(r"[ \t]+", " ", cleaned)
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
            if cleaned:
                chunks.append(cleaned)
                total_len += len(cleaned)
            if total_len >= self.max_chars:
                break

        return (meta_title or fallback_title), "\n\n".join(chunks)[: self.max_chars]

    @staticmethod
    def _is_pdf_response(url: str, resp: httpx.Response) -> bool:
        ctype = (resp.headers.get("content-type") or "").lower()
        path = (urlparse(str(resp.url)).path or urlparse(url).path or "").lower()
        return (
            "application/pdf" in ctype
            or path.endswith(".pdf")
            or path.endswith("/pdf")
            or resp.content[:5] == b"%PDF-"
        )

    async def fetch(self, url: str, *, timeout_seconds: int | None = None) -> FetchedSource:
        self.call_count += 1
        timeout = float(timeout_seconds or self.timeout_seconds)
        try:
            async with httpx.AsyncClient(headers=self.headers, follow_redirects=True, timeout=timeout) as client:
                resp = await client.get(url)
                if resp.status_code >= 400:
                    return FetchedSource(
                        url=url,
                        canonical_url=str(resp.url),
                        title=url,
                        text="",
                        status_code=resp.status_code,
                        error=f"HTTP {resp.status_code}",
                    )

                if self._is_pdf_response(url, resp):
                    title, text = self._extract_pdf_text(resp.content, fallback_title=url)
                    return FetchedSource(
                        url=url,
                        canonical_url=str(resp.url),
                        title=title,
                        text=text,
                        status_code=resp.status_code,
                    )

                soup = BeautifulSoup(resp.text, "html.parser")
                title, text = _extract_html_text(soup, self.max_chars)

                return FetchedSource(
                    url=url,
                    canonical_url=str(resp.url),
                    title=title or url,
                    text=text,
                    status_code=resp.status_code,
                )
        except Exception as e:
            return FetchedSource(
                url=url,
                canonical_url=url,
                title=url,
                text="",
                status_code=500,
                error=str(e),
            )
