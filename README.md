# Countersign

Checks a new vendor before they can be paid. The form is a claim. The documents are the evidence. Countersign compares the two, asks the outside world, and answers approved, pending or rejected, with the reason visible.

**AI reads the documents. Fixed rules decide.**

## Run it

Needs Python 3.12 or later. For scans and photos it also needs Tesseract (`brew install tesseract`, `sudo apt install tesseract-ocr`, or `winget install UB-Mannheim.TesseractOCR`).

    sh start.sh          # Mac or Linux
    start.bat            # Windows

Then open http://localhost:8000. No keys are needed.

| Optional setting | What it adds |
|---|---|
| `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` | An AI reader for unfamiliar layouts. If it fails, the built-in pattern reader takes over |
| `CASHFREE_CLIENT_ID`, `CASHFREE_CLIENT_SECRET` | Real lookups of Indian GSTINs and bank accounts. `CASHFREE_ENV` is `sandbox` or `production`. Set `CASHFREE_PUBLIC_KEY` if the provider rejects the server's address |
| `STAGE_PAUSE_MS` | Viewing pause before each stage, 500 by default. Timings on screen leave it out |

To put it online, `render.yaml` and the `Dockerfile` are ready for Render.

## Two sides

- **Vendor.** An invitation link opens a six-step form that asks only what applies to them. Afterwards the same person has a status page, which also collects anything missing. It never shows an internal reason.
- **Procurement.** An inbox, the live check of each vendor, the vendor list, bank account changes and the connections.

An invitation works on any device and lands in the inbox of whoever sent it.

## Three checks, cheapest first

1. **Completeness.** Every answer that applies, in the right format. Every document the right type, and in date.
2. **Consistency.** The form, the documents and the numbers describe one business.
3. **Credibility.** Blocked vendors, duplicates and our own staff first. Then the tax register, the bank and the sanctions lists, once the papers are in order.

| Result | When |
|---|---|
| Approved | Everything agrees and the outside sources confirm it. Some carry a condition |
| Pending, vendor | An honest vendor can fix it. They are asked for only that. After three attempts, a person calls |
| Pending, us | It could be fraud, or needs judgement. The vendor hears "under review", not why |
| Rejected | Linked to a blocked vendor, tax registration not active, or no valid tax identity at all |

## Design choices

- **The PAN is the fallback.** A wrong GSTIN with a good PAN keeps the submission open. Neither one valid, typed or on paper, is a rejection, and they may apply again.
- **Owners never count against a vendor.** A declared family link is approved with a condition. A link our records show but the vendor denied goes to a person, because the answer was false.
- **No answer is not a yes.** An outage or a missing key never approves anyone.
- **A changed bank account always needs a call** to the number already on file.
- **A sanctions match is not proof.** It goes to a person with the entry's birth date and nationality to compare.

## Outside sources

| Source | Status |
|---|---|
| EU VAT register (VIES) | Live, no key. Germany, France, Netherlands, Ireland |
| US Consolidated Screening List | Live, no key. Downloaded daily |
| Cashfree Secure ID | Written and tested against its documented replies. Needs a key |
| Demo registry, demo sanctions entry, demo staff list | For the made-up test vendors only. Every result names its source |

## Where things are

| File | Job |
|---|---|
| `app/questions.py` | Every question and document, and when it applies. Change what is asked here |
| `app/rules.py` | Every check and the decision. No model calls |
| `app/external.py`, `app/watchlist.py` | Outside sources |
| `app/reader.py`, `app/extract.py` | Reading documents |
| `app/pipeline.py`, `app/api.py`, `app/store.py`, `app/main.py` | Order of stages, requests, storage, web server |
| `static/` | Both sides of the interface. No build step |
| `data/` | Policy, starting vendors, staff, demo registry |

Tests: `pip install -r requirements-dev.txt && pytest -q`. With an AI key set, `python scripts/check_ai.py` runs every test vendor through the real reader.

## Limits

- It does not judge whether paper looks forged. It asks the source, and treats editing traces as a hint only.
- A thief with an account in exactly the same name would pass the bank check.
- Bank accounts outside India cannot be confirmed automatically, so those vendors always need a person.
- Without an AI key, a layout with unfamiliar labels may not be read, and goes to a person or back to the vendor.
- Email is drafted, not sent. Reminder dates are shown, not acted on.
- There are no logins. Each browser gets a private workspace. On a host without a disk, data is lost on redeploy.
- Every business, person, number and document in the tests is made up.
