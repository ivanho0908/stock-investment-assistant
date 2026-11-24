# Experiment index

The fixed universe is MSFT, AMZN, JPM, TSLA and AAPL. Historical coverage is 2020-01-01 through 2024-12-31, with actual sessions starting 2020-01-02. The holdout runs from 2025-01-01 through 2025-03-31. These windows and the three fictional profiles are defined in the frozen inputs. [Configuration](../../experiment_config.json) · [Freeze record](../../experiment_lock.json) · [Profiles](../../profiles.json) · [Selection methodology](../../STOCK_SELECTION.md)

| Profile | Budget | Risk preference | Horizon | Maximum per stock |
|---|---:|---|---:|---:|
| P1 | US$10,000 | Low | 12 months | 20% |
| P2 | US$25,000 | Medium | 36 months | 30% |
| P3 | US$50,000 | High | 60 months | 40% |

Weights use initial budget as the denominator. All profiles allow cash.

| Activity | Status and reference |
|---|---|
| Fixed Baseline | Formal P1–P3 complete. [Final acceptance](../../POE_BASELINE_ACCEPTANCE_REPORT.md) |
| Interactive chatbot | Multi-turn demo with a separate context and portfolio state. [Architecture](../architecture/SYSTEM_ARCHITECTURE.md) |
| Offline RAG retrieval | Five historical records and keyword evidence complete. [RAG guide](../../rag/README_RAG.md) |
| Enhanced experiment | Pending. Use a new run directory beneath `experiments/enhanced/` when implemented |
| Week 12 evaluation | Pending. Keep holdout inputs and evaluation outputs separate from retrieval and generation |

The canonical research references are the [fixed Prompt](../../experiments/baseline/baseline_prompt.txt), [Prompt SHA-256](../../experiments/baseline/baseline_prompt_hash.txt), [original settings](../../experiments/baseline/baseline_config.json) and [formal Poe v2 conditions](../../provider_configs/poe_v2.json). The formal responses are [P1](../../experiments/acceptance/poe_continuation_v2_20261117T182126Z_9c4e5cda/baselines/P1.json), [P2](../../experiments/acceptance/poe_continuation_v2_20261117T182126Z_9c4e5cda/baselines/P2.json) and [P3](../../experiments/acceptance/poe_continuation_v2_20261117T182126Z_9c4e5cda/baselines/P3.json). The [formal manifest](../../experiments/acceptance/poe_continuation_v2_20261117T182126Z_9c4e5cda/formal_experiment_manifest.json) records Prompt, source, implementation and response hashes.

The formal run requested and returned Poe `gpt-4o`, with temperature 0 and a 2,000-token output cap. The recorded provider backing label `gpt-4o-2024-11-20` is documentary evidence. The actual route and exact snapshot were unverified. Poe ignored the original `response_format` and `store` fields. Preserve raw answers and record parsing separately. Treat a provider, model or settings change as a new experimental condition.

This is a retrospective holdout study. Model pretraining can include later events and Yahoo OHLC can reflect subsequent corrections or split normalization. Historical price returns exclude dividends. The five-stock sample is concentrated and subject to selection bias.
