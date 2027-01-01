# Countersign

Vendor onboarding and verification. Vendors register through a guided form. Countersign checks the application against the documents, internal records and external registers, then approves it, asks the vendor for what is missing, or passes it to a reviewer.

## Getting started

Requires Python 3.12 or later, and Tesseract for scanned documents (`brew install tesseract`, `sudo apt install tesseract-ocr`, or `winget install UB-Mannheim.TesseractOCR`).

    sh start.sh          # Mac or Linux
    start.bat            # Windows

| Address | For |
|---|---|
| http://localhost:8000 | Vendors: register, follow an application, change a bank account |
| http://localhost:8000/team | The team: applications, vendors, analytics, process, rules, FAQs, test vendors, integrations |

The two are separate pages with separate code. Vendors can only call `/api/portal`, which never returns a reason, a check or another vendor's details. The team uses `/api/team`.

**Team access.** One click opens the dashboard, which suits a demonstration: every browser has its own workspace and all data is fictional. To require a sign-in, set `TEAM_PASSWORD` on the server. The same page then asks for a name and password, and the name is recorded beside each decision.

## Features

**Vendor portal**
- Six-step registration that shows only the questions and documents that apply
- Bank chosen from a list of 124 Indian banks. The IFSC must belong to that bank and to an existing branch. Cooperative and local banks can be entered by name and branch
- Documents recognised as they are attached, with expired, illegible or incorrect files flagged immediately. One file can hold several documents
- A private status page that also collects missing information. A lost link can be recovered with the reference and email address
- Bank account changes through a private link
- Published onboarding policy

**Team dashboard**
- Applications by status, with the reason and the person responsible
- Live view of each check, with values marked on the original documents
- Unusual documents can be entered by hand and differences accepted with a reason. All checks then run again
- Process map, analytics, rules and FAQs. The rules and FAQs link to the test vendors that show them, and a test fails if they disagree
- What the vendor currently sees, beside what we know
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

Decisions are made by fixed rules. Only an exact name is accepted automatically: a difference of one letter goes back to the vendor to correct, and to a reviewer if it remains.

The built-in reader handles usual certificate, PAN card, cheque, statement and bank letter layouts, including tilted, sideways and upside-down photographs. When a page is unclear and an AI key is set, the AI reader extracts the values. Each value must be found on the page to be used.

## Integrations

| Service | Purpose | Setup |
|---|---|---|
| VIES | EU VAT register (Germany, France, Netherlands, Ireland) | None |
| US Consolidated Screening List | Sanctions screening | None. Downloaded daily |
| Indian bank branches | 176,918 branches from RBI lists, packaged by [Razorpay](https://github.com/razorpay/ifsc) (MIT) | None |
| Cashfree Secure ID | GST register and Indian bank accounts | `CASHFREE_CLIENT_ID`, `CASHFREE_CLIENT_SECRET`, `CASHFREE_ENV`, and `CASHFREE_PUBLIC_KEY` if required |
| Gemini or Claude | Document reader | `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` |

If a service does not respond, it is tried up to three times, and then the application goes to a reviewer. It is never approved without verification.

## Storage

Records and uploaded files are kept in SQLite under `var/`. For hosting, set `DATABASE_URL` to a Postgres database. Free servers erase their disk when they sleep, so this is needed there to keep anything. Checks interrupted by a restart start again by themselves.

## Test vendors

100 test vendors cover every outcome the checks can reach. Run them from the Test vendors page, or with:

    pip install -r requirements-dev.txt
    pytest -q
    python scripts/check_ai.py      # with an AI key set
    python scripts/make_seed.py     # after changing a rule: refreshes the opening history

All businesses, people, numbers and documents in the test data are fictional. A local registry answers for them in place of the external services.

## Project structure

| Path | Contents |
|---|---|
| `app/access.py` | Team sign-in |
| `app/handbook.py`, `app/analytics.py` | Process, rules and FAQs, and the figures |
| `app/questions.py` | Form questions, required documents and when each applies |
| `app/rules.py` | Checks, decisions and vendor messages |
| `app/banks.py`, `app/external.py`, `app/watchlist.py` | Bank branches and external services |
| `app/reader.py`, `app/extract.py` | Document reading |
| `app/pipeline.py`, `app/api.py`, `app/store.py`, `app/main.py` | Processing, requests, storage and web server |
| `app/testpacks.py`, `samples/` | Test scenarios and their documents |
| `static/portal.js`, `static/team.js`, `static/shared.js` | Vendor portal, team dashboard, and what both need |
| `data/` | Company settings, vendor list and staff records |

## Current limitations

- Emails are drafted, not sent. Reminder dates are shown, not acted on.
- Team access is open by default, and `TEAM_PASSWORD` adds one shared password. For real use, replace `app/access.py` with the company's single sign-on and give Procurement and Compliance different rights.
- Each browser has its own workspace, so visitors never see each other's data.
- Bank accounts outside India are confirmed manually.
- Without Cashfree, the GST registration and bank account holder of a new Indian vendor are confirmed by a reviewer.
