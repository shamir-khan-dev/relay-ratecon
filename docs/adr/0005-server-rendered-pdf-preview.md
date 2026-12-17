# ADR 0005 — Server-rendered PDF preview image

- Status: accepted
- Date: 2026-12-17

## Context

The review workbench embeds the source PDF next to the extracted fields. The first implementation used an `<iframe>` pointing at `GET /api/documents/{id}/file`. In the embedded Chromium preview, the PDF viewer area rendered as a large dark blank panel, which breaks the core "source and fields side by side" story. PDF plugin behavior also varies across browsers and embedded webviews.

## Decision

- Add `GET /api/documents/{id}/preview.png`, authenticated and workspace-scoped like the file endpoint.
- Render the first page with PyMuPDF at 1.6× scale and cache the PNG next to the stored PDF as `<filename>.preview.png`.
- Serve the PNG with private cache headers; regenerate when the PDF is newer than the cache.
- Keep the original `GET /api/documents/{id}/file` endpoint and the "Open PDF" link for full-document access.
- Use `next/image` with fixed 979×1267 intrinsic dimensions, `priority`, and `unoptimized` so the preview does not add an image-optimizer dependency.
- If preview rendering fails, return a clear 404; the rest of the review page still works and the original PDF remains available.

## Consequences

- The source document renders consistently in the workbench without a browser PDF plugin.
- Only the first page is shown inline; multi-page rate confirmations need paging or a page picker later.
- PyMuPDF adds a wheel dependency but no external service, and rendering is fast for one-page PDFs.
- Scanned PDFs still fail earlier at text extraction because OCR is not enabled.
