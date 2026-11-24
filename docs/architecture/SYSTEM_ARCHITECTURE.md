# System architecture

## Application

```mermaid
flowchart LR
    Browser["frontend/index.html or baseline.html"] --> API["backend/main.py"]
    API --> Inputs["experiment_config.json and profiles.json"]
    API --> Baseline["POST /recommend"]
    API --> Chat["backend/chat_routes.py"]
    Baseline --> Factory["backend/provider_client.py"]
    Chat --> Factory
    Factory --> Mock["Local Mock transport"]
    Factory --> Live["OpenAI / OpenRouter / Poe v2"]
    Live --> Ledger["Local USD and provider accounting"]
    Chat --> Sessions["logs/conversations/"]
    Historical["CSV and SQLite"] --> Offline["rag/ offline tooling"]
```

FastAPI serves both HTML pages and the API on the same origin. It registers chat routes before mounting static files. The existing recommendation and chat services use the profile and ticker definitions. Historical retrieval currently runs through a separate Python interface.

## Fixed Baseline

```mermaid
flowchart TD
    Request["POST /recommend with a profile or conditions"] --> Resolve["backend/baseline.py resolves frozen inputs"]
    Resolve --> Prompt["Fixed Prompt plus conditions"]
    Prompt --> Provider["Provider factory and one completion"]
    Provider --> Validate["Baseline parser or PoeBaseline in poe_services.py"]
    Validate --> Output["Raw answer, issues and parsed allocation"]
    Provider --> Audit["Run audit"]
```

Poe's parser can unwrap a single JSON fence and records the raw-format violation separately. The controlled request contains two messages and carries no conversation history.

## Conversational chatbot

```mermaid
flowchart TD
    UI["frontend/app.js"] --> Route["POST /api/sessions and POST /api/chat"]
    Route --> Store["conversations.py and provider_sessions.py"]
    Store --> Service["ChatService or PoeChatService"]
    Service --> Context["Profile, current portfolio and recent turns"]
    Context --> Completion["Selected provider or Mock"]
    Completion --> Validate["Parse and validate the proposed portfolio"]
    Validate --> Save["Persist response and accepted state"]
    Save --> Preview["Portfolio preview and session history"]
```

A valid new portfolio updates the preview. Explanations and invalid allocations retain the last accepted portfolio. Session identity binds provider, model and mode.

## Person A offline RAG

```mermaid
flowchart LR
    CSV["Frozen historical_prices.csv"] --> Build["rag/prepare_records.py"]
    Build --> Stats["rag/historical_stats.py"]
    Stats --> Records["stock_records.json and manifest"]
    Records --> Retrieval["rag/retriever.py"]
    Query["Keyword query or explicit ticker filter"] --> Retrieval
    Retrieval --> Evidence["rag/evidence_formatter.py"]
```

The generator uses the frozen CSV. The original A acceptance checks CSV/SQLite agreement. Retrieval verifies the generated artifact and source provenance. Evidence includes source, cutoff and descriptive historical statistics.

## Enhanced GPT-4o — NOT IMPLEMENTED

```mermaid
flowchart LR
    Input["Planned Enhanced request"] --> Retrieval["Existing RAG interface"]
    Retrieval --> Prompt["Planned versioned Enhanced Prompt"]
    Prompt --> Model["Planned execution using Poe GPT-4o"]
    Model --> Validation["Planned validation and self-loop"]
    Validation --> Results["Planned separate Enhanced artifacts and preview"]
```

Add the new service, request validation, route and UI entry point as separate modules when implementing Enhanced. Reuse public retrieval and provider interfaces where appropriate. Preserve the existing Baseline Prompt, generation settings, validation semantics and recorded responses. Use a separate result directory and log every raw attempt if correction is introduced. See the [developer guide](../handoff/NEXT_DEVELOPER_GUIDE.md) and [experiment index](../experiments/EXPERIMENT_INDEX.md).
