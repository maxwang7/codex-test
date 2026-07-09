import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scrape_irvine_agenda as scraper


PUBLISHER_HTML = """
<html><body>
<a href="GeneratedAgendaViewer.php?view_id=68&event_id=abc-123">Agenda</a>
</body></html>
"""

AGENDA_HTML = """
<html><body>
<a href="MetaViewer.php?view_id=68&event_id=abc-123&meta_id=1">Staff Report Item 1</a>
<a href="DocumentViewer.php?file=attachment-a.pdf">Attachment A</a>
<a href="https://example.com/outside.pdf">External should not be downloaded</a>
<a href="DocumentViewer.php?file=attachment-a.pdf">Attachment A duplicate</a>
</body></html>
"""


def fake_fetch(url, *, retries=3):
    if url == scraper.PUBLISHER_URL:
        return PUBLISHER_HTML.encode(), scraper.PUBLISHER_URL, "text/html"
    if url.endswith("GeneratedAgendaViewer.php?view_id=68&event_id=abc-123"):
        return AGENDA_HTML.encode(), url, "text/html"
    if "MetaViewer.php" in url:
        return b"staff report pdf", url, "application/pdf"
    if "DocumentViewer.php" in url:
        return b"attachment pdf", url, "application/pdf"
    raise AssertionError(f"unexpected URL: {url}")


class IrvineAgendaScraperTests(unittest.TestCase):
    def test_find_latest_agenda_url_from_publisher(self):
        with mock.patch.object(scraper, "fetch", side_effect=fake_fetch):
            self.assertEqual(
                scraper.find_latest_agenda_url(),
                "https://irvine.granicus.com/GeneratedAgendaViewer.php?view_id=68&event_id=abc-123",
            )

    def test_scrape_downloads_agenda_documents_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scraper, "fetch", side_effect=fake_fetch):
            output_dir = scraper.scrape(Path(tmp))

            self.assertTrue((output_dir / "00_agenda.html").exists())
            self.assertEqual((output_dir / "01_Staff Report Item 1.pdf").read_bytes(), b"staff report pdf")
            self.assertEqual((output_dir / "02_Attachment A.pdf").read_bytes(), b"attachment pdf")

            manifest = json.loads((output_dir / "manifest.json").read_text())
            self.assertEqual(manifest["agenda_url"], "https://irvine.granicus.com/GeneratedAgendaViewer.php?view_id=68&event_id=abc-123")
            self.assertEqual([entry["label"] for entry in manifest["files"]], ["Agenda", "Staff Report Item 1", "Attachment A"])


if __name__ == "__main__":
    unittest.main()
