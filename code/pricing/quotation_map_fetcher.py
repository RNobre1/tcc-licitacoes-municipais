"""URL fetcher of the quotation map PDF: it serves the bundled font files and nothing else.

Kept out of quotation_map_pdf so that importing the views does not load WeasyPrint, and with it
Pango. WeasyPrint 70 calls the fetcher for every resource. It accepts only a URLFetcherResponse,
and with fail_on_errors=False a refused resource is skipped with a warning instead of stopping
the rendering.
"""

from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from weasyprint.urls import URLFetcher, URLFetcherResponse


class ExternalResourceRefused(Exception):
    """The PDF renderer asked for a resource outside the allowed static font files."""


class BundledFontFetcher(URLFetcher):
    """Serves the WOFF2 files of `font_dir`; every other URL is refused without a request."""

    def __init__(self, font_dir: Path) -> None:
        super().__init__(fail_on_errors=False)
        self.font_dir = Path(font_dir).resolve()

    def fetch(self, url, headers=None):
        parsed = urlparse(url)
        if parsed.scheme == "file":
            path = Path(url2pathname(parsed.path)).resolve()
            if path.suffix == ".woff2" and path.parent == self.font_dir and path.is_file():
                return URLFetcherResponse(
                    url, body=path.open("rb"), headers={"Content-Type": "font/woff2"}
                )
        raise ExternalResourceRefused(url)
