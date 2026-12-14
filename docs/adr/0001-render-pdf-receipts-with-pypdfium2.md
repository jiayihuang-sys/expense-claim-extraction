### 0001 Render PDF receipts with pypdfium2; template lists in app/lists.py

#### Status
accepted 2026-12-14

#### Context
Airline, hotel and software receipts arrive as PDF. Gemini reads images, and the claim keeps one picture per receipt for the review table and the Receipt sheet. The claim form accepts only its template's dropdown values, which several tickets validate against.

#### Decision
- `app/pdf_pages.py` renders at most the first 3 pages at 144 dpi with pypdfium2 (pinned in `app/requirements.txt`) and Pillow.
- It stacks the pages into one PNG stored as `app/uploads/<receipt_id>.png`. The PDF is never written to disk.
- The model receives one PNG per page.
- PDF detection is by content (`%PDF-` in the first 1024 bytes), never by file name or content type.
- `app/lists.py` is the one source of the template's fixed lists and the template-read client and project names. `vision` and `main` import it.

#### Consequences
- A new binary wheel dependency; no system package is needed.
- Pages after the third are never read.
- Later tickets (RCP-3, RCP-5) import `lists`, not the template directly.
- A PDF that cannot be opened is refused with a 422 the user can act on.
