# Irvine City Council agenda scraper

This repository contains a Python scraper for the City of Irvine City Council agenda archive. It locates the latest City Council agenda in Irvine's Granicus publisher and downloads the agenda, staff reports, and associated attachments into a single meeting directory.

## Usage

```bash
python3 scrape_irvine_agenda.py --output downloads
```

The command prints the created directory, for example `downloads/irvine-city-council-<event_id>`. The directory contains:

- `00_agenda.html` or `00_agenda.pdf` for the meeting agenda.
- One file per linked staff report or attachment.
- `manifest.json` with source URLs, labels, content types, and local filenames.

To scrape a specific agenda instead of auto-detecting the latest meeting, pass a Granicus agenda URL:

```bash
python3 scrape_irvine_agenda.py --agenda-url 'https://irvine.granicus.com/GeneratedAgendaViewer.php?event_id=...' --output downloads
```

The scraper uses only the Python standard library.

## Testing

Run the automated tests with:

```bash
python3 -m unittest discover -v
```

The tests mock Irvine/Granicus responses and verify that the scraper:

- selects the latest agenda link from the publisher page;
- downloads the agenda, a staff report, and an attachment into one meeting directory;
- deduplicates duplicate document links; and
- writes a manifest containing the downloaded files and source URLs.

A live scrape may fail in locked-down CI or agent sandboxes with `CONNECT tunnel failed: 403 Forbidden`. That error comes from the environment's outbound HTTP(S) proxy refusing to open a tunnel to `irvine.granicus.com` before the scraper reaches the city/Granicus server. Run the CLI from a normal network without that proxy, or set the environment's proxy allowlist to permit `irvine.granicus.com`, to perform an end-to-end live verification.
