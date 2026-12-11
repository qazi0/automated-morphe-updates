"""Normal HTTP download flow only. Challenges and ambiguous variants stop the build."""

from html.parser import HTMLParser
from pathlib import Path
import urllib.error
import urllib.parse

from common import download, request, require


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs = dict(attrs)
            if attrs.get("href"):
                self.links.append(attrs)


def acquire(resolver, destination):
    url = resolver
    for step in range(5):
        try:
            with request(url, accept="text/html,application/octet-stream") as response:
                final = response.url
                host = urllib.parse.urlparse(final).hostname or ""
                require(host == "www.apkmirror.com" or host == "apkmirror.com" or
                        host.endswith(".r2.cloudflarestorage.com"),
                        "Resolver moved to an unreviewed provider; review before download")
                head = response.read(4)
                if head.startswith(b"PK"):
                    destination = Path(destination)
                    partial = destination.with_suffix(".partial")
                    try:
                        with partial.open("wb") as out:
                            out.write(head)
                            total = 4
                            while chunk := response.read(1024 * 1024):
                                total += len(chunk)
                                require(total < 600 * 1024 * 1024, "Base download too large")
                                out.write(chunk)
                        partial.replace(destination)
                    finally:
                        partial.unlink(missing_ok=True)
                    # Omit query strings, including expiring CDN credentials, from provenance.
                    return urllib.parse.urlunparse(urllib.parse.urlparse(final)._replace(query="", fragment=""))
                body = head + response.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Original APK provider returned HTTP {exc.code}. "
                               "No challenge bypass attempted; retain the working release.") from None
        html = body.decode("utf-8", errors="replace")
        require(not any(x in html.lower() for x in ("just a moment", "cf-chl-", "captcha")),
                "Original APK provider requires interactive access. No bypass attempted.")
        links = Links()
        links.feed(html)
        buttons = [a["href"] for a in links.links if
                   "downloadButton" in a.get("class", "").split() or "download.php?" in a["href"]]
        buttons = list(dict.fromkeys(buttons))
        require(len(buttons) == 1, "No unambiguous direct APK link. Variant selection requires review.")
        url = urllib.parse.urljoin(final, buttons[0])
        parsed = urllib.parse.urlparse(url)
        require(parsed.scheme == "https" and parsed.hostname in {"apkmirror.com", "www.apkmirror.com"},
                "Unexpected provider download link")
    raise RuntimeError("Original APK download exceeded five normal navigation steps")
