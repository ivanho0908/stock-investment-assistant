# Read-Only Poe Points Query Preparation — 2026-11-18

This stage was preparation and free offline testing only. No credential-bearing request, inference, Baseline or alternate provider was used. Original conditions and USD-ledger hashes remained unchanged.

## Local state

The .env existed with correct ownership/0600 permissions. POE_API_KEY had no nonempty configured value in the project file or current process; Key validity was untested. No COMP4431 credential/environment file was read or copied. Reports/logs contain no Key value, fragment, hash or length.

Enter the independent POE_API_KEY in a local editor while keeping Poe Mock, ALLOW_PAID_API_CALLS=false and ALLOW_POE_USAGE_API_CALLS=false. This tool does not alter those flags or initialize the model Client.

## Official endpoint and prepared tool

The [Poe Usage API documentation](https://creator.poe.com/docs/resources/usage-api) specifies:

- Fixed GET https://api.poe.com/usage/current_balance.
- Authorization Bearer header; no Key in URL or command line.
- Integer current_point_balance covering plan and add-on Points.
- Success confirms readable Usage API balance/authentication at that time, not GPT-4o permission or successful inference.

backend/poe_balance.py defaults to offline preparation. A separately approved query permits one fixed GET with HTTPX default transport retries0, connect5/other20 seconds, verified TLS and redirectsfalse; no SDK/model endpoint. Permanent intent prevents replay after success or failure. Only timestamp/status/balance/latency or safe exception-type chains are saved, not complete account responses, headers or exception text.

Run: experiments/acceptance/poe_balance_preparation_20261118/. No balance intent/result existed at this historical stage. This pending command was not executed:

```bash
.venv/bin/python -m backend.poe_balance query --run-dir experiments/acceptance/poe_balance_preparation_20261118 --approved-read-only
```

The command only reads balance. Its flag is not authorization itself; explicit owner approval is still required before execution.

## Balance, pricing and next steps

Available Points were **unknown/not queried**. Model spendUS$0/Points0. Old OpenAI US$0.00156 remained unknown liability, not a charge; project capUS$5/local remainderUS$4.99844.

After balance confirmation, the official bot/catalog and current rate card would be checked. Earlier pricing=null did not establish free access. Minimum-model Points remained unknown; no OpenAI dollar rate or assumed Points/USD ratio was used.

Proposed independent model acceptance was **unapproved/unexecuted**: Poe gpt-4o, one user JSON probe, conservative input368/outputcap64, temperature0, retries0, no fallback and one retained raw answer. Reliable Points/USD ceilings and account/input-output scope were prerequisites for an exact reservation/request-count proposal. JSON mode/store limitations remained recorded.

Model approval had to be separate from balance approval. Any post-generation history GET also needed inclusion in the later plan. No automatic four-turn chat, P1/P2/P3 or RAG was permitted.

## Free tests

258 Python tests and8 subtests passed, including14 new fixtures: no approval/no network, missing/insecure credential rejection, fixed single GET, parsing, redaction, replay protection and immediate stop on redirects/401/403/429/500/timeout/malformed data. All credentials/network were synthetic. Five existing dependency warnings.

Added only backend/poe_balance.py, tests/test_poe_balance.py, this preparation run and DEVELOPMENT_LOG.md entries. Original model Client, budget rules and experiment settings were unchanged.
