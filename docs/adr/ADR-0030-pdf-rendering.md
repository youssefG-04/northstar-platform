# ADR-0030: PDF rendering (WeasyPrint in the kernel)

- **Status:** Accepted (2 Dec 2026). The user chose WeasyPrint 70 for S1.4 *(user decision)*.
- **Refines:** ADR-0020 (internationalization: "HTML templates rendered by WeasyPrint … fallback: headless Chromium") and spike 3 in [SPIKE_RESULTS.md](../architecture/SPIKE_RESULTS.md).

## Context

S1.4 produces the first client-facing documents: proposals and change orders, in Arabic or English. Invoices follow in S1.7. Rule R-6 requires correct mixed-direction text, isolated Latin codes, locale digits, and text that survives extraction (search, copy, accessibility tools).

ADR-0020 kept headless Chromium as a fallback. Before S1.4 we compared the two engines again on the same bilingual document, in Linux containers:

| Check | WeasyPrint 70 (Pango + HarfBuzz) | Headless Chromium |
| --- | --- | --- |
| Arabic shaping and right-to-left layout | Correct | Correct |
| Text layer order of Arabic (what search, copy and screen readers get) | Logical order, extracted correctly with pdfium | **Reversed** (visual order) |
| Latin codes inside Arabic (`NA-PR-2026-0001`) | Intact with `unicode-bidi: isolate` and `white-space: nowrap` | Intact |
| Runtime | A Python library, in process, no browser | A browser process per render (or a render service) |
| Licence | BSD-3-Clause | BSD-3-Clause (Chromium) |

## Decision

1. **WeasyPrint 70** renders every document. `kernel.pdf.render(html) -> bytes` is the only entry point. Contexts render a Django template and call it; no context imports WeasyPrint.
2. **Fonts are bundled.** The kernel ships Noto Sans and Noto Sans Arabic (SIL Open Font License, licence files alongside) and declares them as `Northstar Sans` and `Northstar Arabic`. Output does not depend on the fonts of the machine.
3. **Templates follow R-6:**
   - `dir="rtl"` and `lang` on the document;
   - codes in `.code` (isolated, left-to-right, no wrapping);
   - user-entered text (client names, titles, line descriptions) in `<bdi>`;
   - amounts and quantities formatted in the document language (Arabic-Indic digits, `٬` and `٫` separators in Arabic).
4. **System libraries:**
   - Pango and HarfBuzz are required: `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0` on Debian and Ubuntu (CI installs them in the backend and e2e jobs), and `brew install pango` on macOS.
   - On macOS, `uv run` drops `DYLD_*` variables, so `kernel.pdf` retries library loading in Homebrew's `lib` directory. This affects development only.
5. **Tests use pypdfium2** for text extraction (pypdf mis-orders Arabic). PDFs are rendered on request and not stored. Stored, immutable copies come with issued invoices (S1.7).

## Consequences

- One rendering path for proposals, change orders and, later, invoices and reports.
- **Limit of text extraction, not rendering:** pdfium extracts lam-alef ligature glyphs with their two letters swapped (`اإلصدار` for `الإصدار`), and mixed-direction table cells in visual word order. The R-6 test therefore checks what extraction can prove:
  - codes are intact;
  - digits are Arabic-Indic, and no amount is in Western format;
  - Latin words, and Arabic words without lam-alef, read in logical order;
  - the layout is right to left (character positions).
- **Pixel baselines** of the PDFs are not compared, because Pango versions differ between macOS and Linux. The decision page and the screens around the documents are covered by the Playwright baselines.
- If a future document type needs browser-only features (complex charts, for example), Chromium stays the documented fallback and needs a new ADR.
