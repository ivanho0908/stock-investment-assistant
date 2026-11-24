# Project cleanup validation

The homepage and developer guide are the current operating documentation. The architecture, experiment inventory and development history point to the existing code and evidence. The original Person A README now resides at the project root as `README_A_W8W9.md`, with its original bytes and functional relative links. This is the only move. The final Poe report copies were verified identical and retained at both referenced paths.

| Check | Before cleanup | After cleanup |
|---|---:|---:|
| Python tests | 394 passed | 394 passed |
| Subtests | 8 passed | 8 passed |
| Person A acceptance | 19 passed | 19 passed |
| Person A original regressions | 25 passed | 25 passed |
| Frontend assertions | 8 passed | 8 passed |
| JavaScript syntax and pip check | Pass | Pass |
| Failed tests | 0 | 0 |

The guarded commands were `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m rag.verify_delivery --run-tests --report-dir reports/project_cleanup/before` and the same invocation with `reports/project_cleanup/after`. The full Python suite includes the RAG tests. Separate direct checks returned six SQLite rows, the Apple record, five filtered records and 6,178 formatted characters. Raw logs are in the before and after report directories.

Uvicorn startup was verified from a disposable copy of the current app with the documented Mock flags and port 18081. The initial port 8001 attempt hit the sandbox's bind restriction and a separate existing listener was observed. The successful alternate-port test loaded both pages, API docs and static assets, then exercised model info, one Baseline request and chat session creation, portfolio generation, history and deletion. The temporary server shut down afterward. This was HTTP and JavaScript state verification, without a new interactive browser run. See `mock_smoke_18081.txt`.

## Checkpoint and changes

There was no Git metadata, so no commit or Git status was available. The local 0600 checkpoint `before.tar.gz` contains the 342 inventoried files and omits real environment files, dependencies and caches. Every member was checked against `before.json`. Keep the checkpoint local because it includes existing audit records.

Created the homepage, file inventory, architecture, experiment index, next developer guide, historical navigation index and this validation evidence. Updated `localization/integrity.py`, `tests/test_baseline.py`, `tests/test_chat.py` and `tests/test_poe.py` solely to verify README relocation. The unchanged historical Baseline test is retained as `test_baseline.before.txt` so its old receipt can still be verified. The active suite continues to run all 394 tests. The historical `SHA256SUMS.txt` remains the original receipt. Its `README.md` row refers to the archived Person A README. Its `.gitignore` row reflects Person A's earlier version, which already differed before this cleanup.

The [hash comparison](integrity.json) accounts for all 342 files. Of those, 337 retain identical bytes at their original paths, one README retains identical bytes at its archival path, and four documentation integrity files changed as described above. Historical prices, database, profiles, config, Person A core, frozen Prompt and SHA, generation settings, official Baseline JSON, raw responses, acceptance reports, RAG records and all accounting records match the checkpoint byte for byte. The validator also checked the original formal response hashes.

The [link check](links.json) covers local Markdown file references. External URLs were outside the offline check. The real environment file and keys were excluded from the inventory and test processes. There were zero authenticated provider calls. Local caches, dependencies and historic run evidence were retained. Enhanced and Week 12 remain pending. Use the [next developer guide](../../docs/handoff/NEXT_DEVELOPER_GUIDE.md) to continue.
