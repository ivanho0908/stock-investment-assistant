# Baseline Final Acceptance — Preparation Only

Date: 2026-11-15 (Asia/Shanghai)

**Status: awaiting locally configured API credentials and explicit owner approval for paid calls. No real GPT-4o connection, chat acceptance, or official Baseline result has been generated.**

## Verified offline

- Existing official OpenAI SDK Client, mode/paid gates, independent `/recommend`, conversational API, raw-response audit, usage and cost fields are present.
- Local audit history contains 15 Mock runs, 0 live runs, and US$0 verifiable local estimated API cost. This is not an account billing audit.
- Added a project US$5 cumulative guard: lock-protected prior-cost check, conservative pre-call input/output and retry reservation, and retained reserves for unknown outcomes. An unreadable or unresolved prior live record blocks further paid calls.
- Added elapsed response time and API response ID to saved records. The actual SDK constructor refuses stale pricing dates.
- Baseline Prompt is unchanged. Exact bytes and SHA-256 are saved in `experiments/baseline/baseline_prompt.txt` and `baseline_prompt_hash.txt`.
- Experiment conditions saved in `experiments/baseline/baseline_config.json`. It reuses A's original profiles and stock universe. No historical prices, SQLite records, retrieved documents or conversation history enter Baseline messages.
- One-shot acceptance stages are prepared in `backend/final_acceptance.py`. They never enable paid flags themselves and refuse to overwrite original artifacts or repeat an existing stage intent.

## Official results — not yet executed

| Profile | Real primary response | Stocks / allocation | Constraint / JSON quality |
|---|---|---|---|
| P1 | Not generated | Not available | Not assessable |
| P2 | Not generated | Not available | Not assessable |
| P3 | Not generated | Not available | Not assessable |

There are intentionally no `P1_raw.json`, `P2_raw.json` or `P3_raw.json` files. Synthetic test fixtures exist only in temporary pytest storage and are not official experimental results.

## Reviewed paid-call plan — approval pending

| Stage | Primary calls | Estimated input / output tokens | Expected USD | Conservative no-retry ceiling USD |
|---|---:|---:|---:|---:|
| Minimal connection | 1 | 128 / 16 | 0.00048 | 0.00320 |
| P1 four-turn interactive chat | 4 | 10,700 / 2,800 | 0.05475 | 0.32000 |
| Independent Baseline P1/P2/P3 | 3 | 1,200 / 3,000 | 0.03300 | 0.07536 |
| Total | 8 | 12,028 / 5,816 | 0.08823 | 0.39856 |

A planning reserve allowing two additional attempts for every request would total US$1.19568. Those retries are **not authorized or automatic**: the runner uses zero SDK retries and stops on request failure for review. Before every request the application checks the remaining cumulative US$5 budget, including prior local spend and unknown-outcome reservations. If the actual conservative input bound exceeds the reviewed cap, that call is not sent.

Rates checked 2026-11-15: input US$2.50 / cached input US$1.25 / output US$10 per million text tokens. Planning assumes no cache discount. Source: [official GPT-4o model pricing](https://developers.openai.com/api/docs/models/gpt-4o). The official model page marks GPT-4o Deprecated; requested model remains `gpt-4o`, with no substitution. Availability is unverified until the authorized connection test.

Local limits cannot replace OpenAI account-level spending controls or establish account invoices. Recheck rates if approval occurs on another date.

## Remaining acceptance steps

1. Owner safely configures a local API Key and explicitly approves the eight-call plan.
2. Minimal live connection acceptance; stop and preserve failure if unsuccessful.
3. Four prescribed P1 chat turns; retain original failures. Review context, 40% cash and risk-only portfolio preservation. Reload the same P1 browser session to inspect live rendering without extra paid prompts.
4. Generate P1/P2/P3 once each, with no chat history or retrieval. Preserve all raw text, parsed data and output issues, even if invalid.
5. Produce immutable raw files, metadata, CSV/run log and actual quality report, then rerun verification. Review unsupported business/forecast statements manually; automated allocation checks do not establish factual accuracy.

## Research limits and Week 10–11

Historical cutoff is 2024-12-31; holdout is 2025-01-01 through 2025-03-31. A's original files are unchanged. No holdout prices were read/downloaded for model input. This is retrospective testing; pretrained future knowledge and alias drift mean look-ahead bias is not fully excluded.

The data foundation and offline system are ready, but **Week 8–9 real-API final acceptance is not complete**. Before comparative Week 10–11 work, retain the actual Baseline responses, returned model IDs, Prompt hash and settings. Future Prompt Engineering, historical-only RAG, separately recorded validation and comparative evaluation must use separate workflow/version identities. No Enhanced outputs or holdout portfolio returns were generated here.
