# Countersign

Vendor onboarding and verification. Vendors register through a guided form. Countersign checks the application against the documents, internal records and external registers, then approves it, asks the vendor for what is missing, or passes it to a reviewer.

## Getting started

Requires Python 3.12 or later, and Tesseract for scanned documents (`brew install tesseract`, `sudo apt install tesseract-ocr`, or `winget install UB-Mannheim.TesseractOCR`).

    sh start.sh          # Mac or Linux
    start.bat            # Windows

Open http://localhost:8000.

## Features

**Vendors**
- Six-step registration that shows only the questions and documents that apply
- Documents recognised as they are attached, with expired, illegible or incorrect files flagged immediately
- A private status page that also collects missing information
- Published onboarding policy

**Procurement**
- Applications by status, with the reason and the person responsible
- Live view of each check, with values marked on the original documents
- Reviewer decisions, requests for information, activity log and CSV export
- Vendor list, with bank account changes confirmed by phone

## Checks

| Stage | What is checked |
|---|---|
| Completeness | Required information, number formats, document type, legibility and validity dates |
| Consistency | GSTIN against PAN, business type, state and PIN code, and names and numbers across every document |
| Verification | Existing and blocked vendors, employee relationships, tax register, bank account holder, sanctions lists |

| Outcome | Meaning |
|---|---|
| Approved | All checks passed. Conditions may apply |
| Action required | The vendor needs to correct or provide something |
| Under review | A reviewer needs to decide |
| Rejected | Blocked vendor, inactive tax registration, or no valid tax identity |

Decisions are made by fixed rules. The optional AI reader only extracts values from documents, and each value must be found on the page to be used.

## Integrations

| Service | Purpose | Setup |
|---|---|---|
| VIES | EU VAT register (Germany, France, Netherlands, Ireland) | None |
| US Consolidated Screening List | Sanctions screening | None. Downloaded daily |
| Cashfree Secure ID | GST register and Indian bank accounts | `CASHFREE_CLIENT_ID`, `CASHFREE_CLIENT_SECRET`, `CASHFREE_ENV`, and `CASHFREE_PUBLIC_KEY` if required |
| Gemini or Claude | Document reader | `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` |

If a service does not respond, the application goes to a reviewer. It is never approved without verification.

## Test vendors

82 scenarios cover every outcome the checks can reach. Run them from the Test vendors page, or with:

    pip install -r requirements-dev.txt
    pytest -q
    python scripts/check_ai.py      # with an AI key set

All businesses, people, numbers and documents in the test data are fictional. A local registry answers for them in place of the external services.

## Project structure

| Path | Contents |
|---|---|
| `app/questions.py` | Form questions, required documents and when each applies |
| `app/rules.py` | Checks, decisions and vendor messages |
| `app/external.py`, `app/watchlist.py` | External services |
| `app/reader.py`, `app/extract.py` | Document reading |
| `app/pipeline.py`, `app/api.py`, `app/store.py`, `app/main.py` | Processing, requests, storage and web server |
| `app/testpacks.py`, `samples/` | Test scenarios and their documents |
| `static/` | User interface |
| `data/` | Company settings, vendor list and staff records |

## Current limitations

- Emails are drafted, not sent. Reminder dates are shown, not acted on.
- There are no user accounts. Each browser has its own workspace.
- Bank accounts outside India are confirmed manually.
