# Apex Verifier

A cross-platform desktop email-list checker built with Python and PyQt6. It imports TXT/CSV lists or accepts pasted addresses, removes duplicates, checks practical address syntax and domain DNS mail-routing records, displays progress, and exports CSV/TXT results.

## Important limits

A DNS check can indicate whether a domain advertises an MX record (or an implicit A/AAAA route), but **cannot confirm that an individual mailbox exists or will accept mail**. Apex Verifier does not send email, connect to SMTP servers, probe recipients, or claim guaranteed deliverability. Use lists only when you have an appropriate lawful basis to process them.

## Run from source

Python 3.10 or newer is recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

To run tests:

```bash
python -m unittest discover -s tests
```

## Use

- Import `.txt` (one address per line; commas and semicolons are also accepted) or `.csv` (an `email`/`email address` column, or the first column).
- Or paste addresses into the input box and choose **Verify addresses**.
- Export checked results as CSV or tab-separated TXT.
- DNS checks use up to eight concurrent lookups. A DNS timeout or DNS error is reported as inconclusive, not invalid.

This initial version does not include website scraping, email extraction, SMTP verification, or mailbox enumeration.
