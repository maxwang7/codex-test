#!/usr/bin/env python3
"""Download the latest City of Irvine City Council agenda packet documents.

The scraper finds the newest City Council agenda from Irvine's Granicus agenda
publisher, then downloads the agenda HTML plus every linked staff report and
attachment into one output directory.
"""
from __future__ import annotations

import argparse
import html.parser
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

PUBLISHER_URL = "https://irvine.granicus.com/ViewPublisher.php?view_id=68"
USER_AGENT = "Mozilla/5.0 (compatible; irvine-agenda-scraper/1.0)"
DOCUMENT_RE = re.compile(r"(?:MetaViewer|DocumentViewer|AgendaViewer|GeneratedAgendaViewer)\.php", re.I)


@dataclass(frozen=True)
class Link:
    text: str
    href: str


class LinkParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self._href_stack: list[str | None] = []
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            self._href_stack.append(dict(attrs).get("href"))
            self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._href_stack:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._href_stack:
            href = self._href_stack.pop()
            text = " ".join("".join(self._current_text).split())
            if href:
                self.links.append(Link(text=text, href=href))
            self._current_text = []


def fetch(url: str, *, retries: int = 3) -> tuple[bytes, str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read(), response.geturl(), response.headers.get_content_type()
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"failed to fetch {url}: {last_error}")


def parse_links(html: str, base_url: str) -> list[Link]:
    parser = LinkParser()
    parser.feed(html)
    return [Link(link.text, urllib.parse.urljoin(base_url, link.href)) for link in parser.links]


def find_latest_agenda_url(publisher_url: str = PUBLISHER_URL) -> str:
    body, final_url, _ = fetch(publisher_url)
    html = body.decode("utf-8", "replace")
    links = parse_links(html, final_url)

    agenda_links = [
        link.href for link in links
        if (("AgendaViewer.php" in link.href or "GeneratedAgendaViewer.php" in link.href)
                and ("view_id=68" in link.href or "event_id=" in link.href))
    ]
    if not agenda_links:
        # Granicus sometimes keeps URLs in scripts instead of anchors.
        agenda_links = [urllib.parse.urljoin(final_url, match) for match in re.findall(r"(?:Generated)?AgendaViewer\.php\?[^'\"<> ]+", html)]
    if not agenda_links:
        raise RuntimeError("Could not find any City Council agenda links on the Granicus publisher page")
    return agenda_links[0]


def safe_name(text: str, fallback: str, max_len: int = 120) -> str:
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", text).strip(" ._-") or fallback
    return name[:max_len].rstrip(" ._-") or fallback


def extension_for(content_type: str, url: str) -> str:
    path_ext = Path(urllib.parse.urlparse(url).path).suffix
    if path_ext and path_ext.lower() not in {".php", ".aspx"}:
        return path_ext
    return {
        "application/pdf": ".pdf",
        "text/html": ".html",
        "application/vnd.ms-powerpoint": ".ppt",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
        "application/msword": ".doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    }.get(content_type, ".bin")


def discover_document_links(agenda_html: str, agenda_url: str) -> list[Link]:
    links = parse_links(agenda_html, agenda_url)
    docs: list[Link] = []
    seen: set[str] = set()
    for link in links:
        parsed = urllib.parse.urlparse(link.href)
        if parsed.netloc and not parsed.netloc.endswith("granicus.com"):
            continue
        if not DOCUMENT_RE.search(parsed.path):
            continue
        if "GeneratedAgendaViewer.php" in parsed.path and link.href == agenda_url:
            continue
        if link.href in seen:
            continue
        seen.add(link.href)
        docs.append(link)
    return docs


def scrape(output_root: Path, agenda_url: str | None = None) -> Path:
    agenda_url = agenda_url or find_latest_agenda_url()
    agenda_bytes, final_agenda_url, content_type = fetch(agenda_url)
    agenda_html = agenda_bytes.decode("utf-8", "replace")

    event_id = urllib.parse.parse_qs(urllib.parse.urlparse(final_agenda_url).query).get("event_id", ["latest"])[0]
    output_dir = output_root / safe_name(f"irvine-city-council-{event_id}", "irvine-city-council-latest")
    output_dir.mkdir(parents=True, exist_ok=True)

    agenda_path = output_dir / f"00_agenda{extension_for(content_type, final_agenda_url)}"
    agenda_path.write_bytes(agenda_bytes)

    manifest = {
        "agenda_url": final_agenda_url,
        "downloaded_at_unix": int(time.time()),
        "files": [{"label": "Agenda", "url": final_agenda_url, "path": agenda_path.name}],
    }

    for idx, link in enumerate(discover_document_links(agenda_html, final_agenda_url), start=1):
        data, final_url, doc_type = fetch(link.href)
        ext = extension_for(doc_type, final_url)
        filename = f"{idx:02d}_{safe_name(link.text, 'document')}{ext}"
        path = output_dir / filename
        suffix = 1
        while path.exists():
            path = output_dir / f"{idx:02d}_{safe_name(link.text, 'document')}_{suffix}{ext}"
            suffix += 1
        path.write_bytes(data)
        manifest["files"].append({"label": link.text, "url": final_url, "path": path.name, "content_type": doc_type})

    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download the latest Irvine City Council agenda staff reports and attachments.")
    parser.add_argument("-o", "--output", default="downloads", type=Path, help="directory under which the meeting folder is created")
    parser.add_argument("--agenda-url", help="specific Granicus agenda URL to scrape instead of auto-detecting the latest")
    args = parser.parse_args(argv)
    output_dir = scrape(args.output, args.agenda_url)
    print(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
