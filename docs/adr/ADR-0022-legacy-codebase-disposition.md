# ADR-0022: Disposition of the legacy codebase

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **New repository.** The new product starts in a new repository with the approved stack. The legacy `HR-PLatform` repository is **frozen**: security fixes only (Gate 1 recommendation).
- **Legacy as specification:**
  - The business-rule catalogue (L-, D-, A-, P-, E- rules) and the legacy tests become acceptance tests in the new repository, re-implemented against the new API.
  - Reusable assets are ported: templates, the Arabic dictionary, document-classification keywords and parser heuristics (REUSABLE_COMPONENTS_ANALYSIS).
- **Legacy as data source:** an importer reads the legacy SQLite **read-only** (FR-MIG-01), designed at Gate 5.
- **No shared runtime** between the legacy and the new product.

## Consequences

There is a clean architecture from day one. Rule knowledge is preserved through tests, not code reuse.
