---
type: memory
topic: pdf-receipts
updated: 2026-12-14
sources: [RCPJ-1]
---
# PDF receipts

- Never trust pypdfium2 error codes after a failed PdfDocument load; FPDF_GetLastError keeps the previous failure, so test each error path after a broken PDF. Learned in RCPJ-1.
