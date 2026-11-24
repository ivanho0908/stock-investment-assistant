# English Documentation Localization

The owner requested English throughout the project's working documents. Nine Markdown files were translated in place: README_B, DEVELOPMENT_LOG, Poe integration/final reports, three historical acceptance reports, and the RAG verification report. The root/final-run Poe reports remain identical copies.

## Preserved history

`original_documents.zip` preserves every original document byte, including its original language. It is an audit archive, not an active working document. `manifest.json` records the archive hash and both original/English hashes for each document. Original historical hash reports are retained unchanged; they were not edited to pretend that translation preserved document bytes.

Only Markdown entries in that explicit manifest may use document-localization integrity checking. The verifier must validate all three pieces: expected historical hash, archived original bytes and current English hash. Scientific/configuration/code/data artifacts cannot use this exception. Raw model responses, formal Baseline JSON, frozen Prompt/SHA, stock data, profiles and cost/usage ledgers remain byte-identical.

`integrity_adapter_before.zip` and `source_adapter_manifest.json` preserve the previous RAG verifier/test versions and identify the small changes needed to recognize translated documents. The original RAG delivery_manifest remains a historical snapshot; the localization manifest separately identifies these intentional verifier changes. No original test was removed. Four new tests verify translations, retained originals, scientific-file protection, equivalent Unicode fixture behavior and absence of Chinese literals in working text.

The original Unicode token-budget fixture now uses Unicode escape sequences for its two Chinese characters. Its runtime string and test coverage are unchanged; it has not become an ASCII-only test.

## Scope exclusions and safety

Real `.env` files, dependencies, interpreter/cache directories and binary media were not translated or inspected for credentials. No API Key was read/copied/printed, no authenticated request was sent, and no model or paid resource was used. Compressed historical-original archives intentionally retain the original language.

The offline verification command is:

```bash
.venv/bin/python -m rag.verify_delivery --run-tests --report-dir reports/english_localization_20261118/rag_verification
```

See `reports/english_localization_20261118/` for actual regression results and the localization report. Counts in dated historical reports describe their original stage; they are not silently replaced with today's totals.
