import httpx
from bs4 import BeautifulSoup
from kryonix.providers.base import FetchedSource


class HttpSourceFetchProvider:
    """Live web content fetcher with HTML parsing and clean text extraction (Section 12)."""

    def __init__(self, timeout_seconds: float = 12.0, max_chars: int = 40000):
        self.timeout_seconds = timeout_seconds
        self.max_chars = max_chars
        self.call_count = 0
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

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

                html = resp.text
                soup = BeautifulSoup(html, "html.parser")

                for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside", "form"]):
                    tag.decompose()

                title = ""
                if soup.title and soup.title.string:
                    title = soup.title.string.strip()

                content_root = soup.find("article") or soup.find("main") or soup.find("body") or soup
                lines = [line.strip() for line in content_root.stripped_strings if len(line.strip()) > 15]
                text = "\n\n".join(lines)
                if not text:
                    text = " ".join(soup.stripped_strings)

                text = text[:self.max_chars]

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
