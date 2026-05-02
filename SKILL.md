---
name: sap-abap-keyword-docs
description: >-
  Answer ABAP (Cloud Keyword Documentation) questions from the local mirrored SAP Help
  corpus — reduce hallucinated syntax. Use for ABAP CDS, RAP, statements, glossary.
---

# SAP ABAP Keyword Documentation — grounded answers

## Corpus layout (after running `scripts/fetch_sap_abap_docs.py`)

- `output/documents.jsonl` — one JSON object per topic (`object`, `url`, `markdown`, `text`)
- `output/markdown/*.md` — per-page Markdown
- `output/toc.json` — navigation tree

Scope: **ABAP Keyword Documentation — Cloud** (`help.sap.com/.../en-US/`), not all of SAP.

If `output/` is missing: clone did not include generated files — run the fetch script (see `README.md`).

## Required workflow before technical answers

1. **Search the corpus first:**

   ```bash
   python scripts/query_abap_corpus.py "KEYWORD OR PHRASE"
   python scripts/query_abap_corpus.py --object ABAPSELECT_SINGLE
   ```

   Run from repository root (`sap-abap-keyword-docs/`), or pass `--documents-jsonl /path/to/output/documents.jsonl`.

2. Base answers on snippets from returned rows or the referenced `.md` files — do not invent statement syntax not supported by those excerpts.

3. **Cite** `object`, relative `markdown/…path`, and/or the SAP Help `url`.

4. If nothing matches: say the mirror has no hit; optional general-knowledge answer must be labeled **not verified against mirror**.

## Optional semantic search

Build embeddings from `output/documents.jsonl` with any chunk + embedding pipeline you use (e.g. `sentence-transformers`), then query top‑k chunks before answering.

## Install as Cursor / Claude skill

- **Cursor (project):** symlink or copy this folder to `.cursor/skills/sap-abap-keyword-docs/`.
- **Universal agents folder:** copy this folder to `%USERPROFILE%\.agents\skills\sap-abap-keyword-docs\`.

---

_Content mirrored from SAP Help is © SAP SE; use per SAP terms; this repo hosts tooling + optional mirror for local/RAG use._
