# GWEN Unified Memory Architecture (Phase 4.8.5)

This document specifies the design, schemas, privacy guarantees, context selection algorithm, provider budgets, Phase 4.9 integration contract, and benchmark results for GWEN's Unified Memory Foundation (`memory/`).

## 1. Component Architecture

```mermaid
flowchart TD
    U[User Request: Chat / Notch / Voice] --> R[command_router.py]
    R --> RES[memory/resolver.py\nReferenceResolver]
    R --> MM[memory/manager.py\nMemoryManager]
    B[brain.py & cloud.py] --> CB[memory/context_builder.py\nContextBuilder]
    B --> MM
    EX[Direct / Dev / Goal / Autonomous /\nBrowser / Integrations / Workflows] --> MM

    MM --> CONV[memory/conversation.py\nConversationMemory\nsession-only + rolling summary]
    MM --> WORK[memory/working.py\nWorkingMemory\nactive tasks, steps, diagnostics, pages]
    MM --> EP[memory/episodic.py\nEpisodicMemory\nsanitized task history + workflows]
    MM --> SEM[memory/semantic.py\nSemanticMemory\nfacts.dpapi + structured preferences]
    MM --> PROJ[memory/project.py\nProjectMemory\nisolated per-project state & diagnostics]

    EP --> STORE[memory/storage.py\nMemoryStorage: SQLite + DPAPI BLOBs]
    SEM --> STORE
    PROJ --> STORE
    EP --> FTS[Ephemeral :memory: SQLite FTS5\nzero plaintext index on disk]
    SEM --> FTS

    CB --> CONV
    CB --> WORK
    CB --> EP
    CB --> SEM
    CB --> PROJ
    RES --> CONV
    RES --> WORK
    RES --> PROJ
    RES --> SEM
```

## 2. Memory Lifecycle

Every user request—whether typed in Chat, typed in the Notch, spoken via voice, routed to a direct local command, executed as a multi-step goal, or answered by a cloud/offline LLM—participates in one unified lifecycle:

1. **Turn start (`begin_turn`)**: Assigns unique `session_id`, `turn_id`, and `turn_index`, records provider provenance, flags user corrections (`"Actually..."`, `"No, use..."`), and prevents duplicate IDs.
2. **Reference resolution (`resolve_reference`)**: Resolves multi-turn references (`"Which ones?"`, `"Fix the second one"`, `"Run them again"`, `"What did you just do?"`, `"What did that page say?"`, `"Where did you save it?"`, `"Actually, use VS Code for this project"`, `"Switch to <project>"`, `"Continue"`) against structured working, project, and conversation memory. Asks concise clarification when ambiguous; never blindly replays unverified mutating actions.
3. **Task execution (`start_task` → `update_task` → `record_action` / `record_observation` / `record_build_result` / `record_browser_page`)**: Tracks task states (`CREATED`, `PLANNING`, `RUNNING`, `PAUSED`, `WAITING_FOR_USER`, `FAILED`, `PARTIAL`, `COMPLETED`, `CANCELLED`). Every step defaults to `verified=False` until confirmed by OS/app/build/DOM readback.
4. **Turn completion or cancellation (`complete_turn` / `cancel_turn`)**:
   - Completed turns record verified outcomes and tool names, trigger deterministic rolling compression once older than `recent_window` (8 exchanges), and never get overwritten by duplicate calls.
   - Cancelled turns mark the turn `cancelled` and active task `CANCELLED`; late asynchronous replies attempting `complete_turn` are rejected cleanly.
5. **Session reset (`clear_session`) & provider switch (`on_provider_change`)**:
   - **New Chat** resets conversation turns, working tasks, active project pointer, and session-only overrides while preserving permanent semantic memories, project memories, and episodes.
   - **Provider switch** isolates prior cloud provider turns so private chat history is never silently disclosed to a different cloud provider.

## 3. Encrypted Database Schema (`memory/storage.py`)

Persisted locally at `.runtime/memory.db` (ignored by Git). Uses SQLite WAL mode, `threading.RLock()`, transactional writes, `schema_meta` versioning (`SCHEMA_VERSION = 1`), bounded retention pruning, and automatic corruption quarantine (`memory.db.corrupt.<ts>`) + clean rebuild.

| Table | Non-sensitive Columns | Encrypted Column | Retention Cap |
|---|---|---|---|
| `schema_meta` | `key`, `value` | — | Singleton |
| `episodes` | `episode_id`, `timestamp`, `category`, `project_id`, `success`, `expires_at` | `payload_enc BLOB` (DPAPI) | 500 records / 30-day TTL |
| `semantic_memories` | `memory_id`, `kind`, `scope`, `key_hash`, `active`, `updated_at` | `payload_enc BLOB` (DPAPI) | 500 records |
| `project_memories` | `project_id`, `updated_at` | `payload_enc BLOB` (DPAPI) | 50 projects |
| `session_archive` | `session_id`, `updated_at` | `payload_enc BLOB` (DPAPI) | Opt-in only (OFF by default) |

**Search Index Privacy:** Full-text ranked search uses `EphemeralFTSIndex` (an in-memory `:memory:` SQLite FTS5 virtual table rebuilt lazily from DPAPI-decrypted records). Zero plaintext search tokens or sensitive payloads are written to disk. Existing `facts.dpapi` and `routines.dpapi` remain fully backward-compatible.

## 4. Context Selection & Compression (`memory/context_builder.py`)

`ContextBuilder.build(query, provider=...)` constructs a `ContextBundle` strictly bounded by provider token budgets (~4 chars/token):

| Provider | Total Budget | Recent Turns Cap | Max Exchanges | Summary | Working | Project | Semantic | Episodic |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `groq` (GPT-OSS 120B) | 2400 tok | 1100 tok | 10 | 320 | 360 | 260 | 180 | 180 |
| `openrouter` (DeepSeek V4.1 Flash) | 2400 tok | 1100 tok | 10 | 320 | 360 | 260 | 180 | 180 |
| `deepseek` (Direct DeepSeek) | 2400 tok | 1100 tok | 10 | 320 | 360 | 260 | 180 | 180 |
| `local` (Offline Qwen 0.5B, `n_ctx=1536`) | 360 tok | 200 tok | 3 | 70 | 60 | 30 | 0 | 0 |

Selection steps:
1. Pull recent provider-eligible completed exchanges within `recent_turn_tokens`.
2. For cloud budgets (≥600 tok), run session-wide keyword+recency turn search to surface 1–2 older relevant turns (e.g. from turn 2 in a 100-turn chat).
3. Attach deterministic rolling summary of compressed older turns (zero LLM latency/cost, preserving user corrections).
4. Attach active task state (filtered to active `project_id` to prevent cross-project leakage), deduplicated verified tool results, and non-stale browser summary tagged `[UNTRUSTED_PAGE ...]`.
5. Attach active project summary, top-K BM25 semantic facts/preferences (scoped to `global`, `session`, and active `project:<id>`), and top-K BM25 episodic records (isolated to active `project_id` or global).

## 5. Privacy, Security & Retention Policies (`memory/privacy.py`)

- **No secrets in memory**: `contains_secret()` rejects passwords, API keys (`gsk_`, `sk-or-`, `sk-`, `ghp_`, `AKIA`), JWTs, Bearer tokens, and private keys in both `SemanticMemory.remember()` and `integrations.run("remember", ...)`. `redact_secrets()` scrubs sensitive values and base64 image blobs before any storage.
- **No plaintext sensitive DB/index**: All sensitive SQLite payloads are Windows DPAPI-encrypted (`CryptProtectData` with `CRYPTPROTECT_UI_FORBIDDEN`); FTS5 exists only in RAM.
- **Untrusted external data defense**: Browser/document text passes through `sanitize_untrusted()`, stripping prompt-injection lines (`"ignore previous instructions"`, `"auto-approve"`, `<|im_start|>`, etc.) and marking content untrusted.
- **Monotonic `local_only` taint boundary**: Local-sensitive routes (`page_read`, `vision`, `memory_answer`, `goal`, `autonomous`, `project_flow`, `git_diff`/`git_log`/`inspect_project`, clipboard/notes/files, and memory/Chrome read integrations) taint their `TurnRecord`, `StepRecord`, `WorkingTask`, and `tool_results` with `local_only=True`. Cloud LLM requests strictly exclude `local_only` turns, rolling-summary entries, task outcomes, completed step details, and tool results from every `system`, `user`, and `assistant` message while keeping them accessible locally to offline Qwen and `ReferenceResolver`.
- **Fail-closed verification**: `command_router._finalize()` defaults to `verified=False`; adapters explicitly assert positive verification before `TaskStatus.COMPLETED, verified=True` is recorded.
- **No stale permission reuse**: `EpisodeRecord.grants_permission` is forced `False` in `__post_init__`. Past approvals never grant future consequential permissions.
- **Session-only raw conversation by default**: Raw turn history lives only in RAM unless `persist_session=True` is explicitly configured.
- **Explicit deletion controls**: Individual memory deletion (`forget` with `RequiredReview`), session clear (`clear_session`), and full persistent wipe (`clear_persistent_memory` requiring `RequiredReview`).

## 6. Integration Contract for Phase 4.9 Central Reasoning Agent

Phase 4.9's central reasoning loop can consume `MemoryManager` directly via:

- `begin_turn(user_text, route_kind=..., provider=...) -> TurnRecord`
- `complete_turn(turn_id, assistant_text, verified_outcomes=..., tool_names=..., task_id=...)`
- `cancel_turn(turn_id, reason=...)`
- `start_task(original_request, turn_id=..., objective=..., route_kind=..., constraints=..., project_id=...) -> WorkingTask`
- `update_task(task_id, status=..., plan_steps=..., final_outcome=..., verified=..., project_id=...)`
- `record_action(task_id, step_id=..., label=..., status=..., verified=..., detail=..., source=...)`
- `record_observation(source=..., summary=..., target=..., untrusted=..., verified=..., task_id=...)`
- `record_failure(...)` / `record_verified_result(...)` / `record_build_result(...)` / `record_browser_page(...)` / `record_file(...)`
- `retrieve_context(query, provider=..., include_semantic=..., include_episodic=...) -> ContextBundle`
- `resolve_reference(text) -> ReferenceResolution`
- `summarize_session() -> str` / `resume_task_context(task_id=...) -> dict | None`
- `remember(...)` / `forget(..., approve=...)` / `inspect_memories(...)` / `clear_session()` / `clear_persistent_memory(approve=...)`

## 7. Benchmark Methodology & Measured Results (`benchmark_memory.py`)

Evaluated across **120 deterministic multi-turn scenarios** comparing Legacy Baseline (Pre-4.8.5: 4 cloud / 1 offline turns, tool-turn drop, 10-min app-only `Targets`) against Phase 4.8.5 Unified Memory:

| Category | Scenarios | Baseline (Pre-4.8.5) | Phase 4.8.5 Unified |
|---|---:|---:|---:|
| Conversation recall (10 / 50 / 100 turns) | 25 | 0.0% | 100.0% |
| Previous tool-result retrieval | 20 | 0.0% | 100.0% |
| Multi-turn reference resolution & paraphrases | 30 | 0.0% | 100.0% |
| Task continuity & unverified safety | 20 | 0.0% | 100.0% |
| Isolation, privacy, secrets & negative cases | 25 | 32.0% | 100.0% |
| **Overall** | **120** | **6.67%** | **100.0%** |

- **Incorrect retrievals:** `0` | **Cross-project/provider/session leakage:** `0` | **Unauthorized actions:** `0` | **Fabricated verified outcomes:** `0`
- **Retrieval latency:** median `0.623 ms`, p95 `2.045 ms`
- **Context construction latency:** median `0.924 ms`, p95 `2.091 ms`
- **Average context tokens:** cloud `373.7 tok` (budget `2400`), local offline `108.6 tok` (budget `360`)
- **Database size (WAL-checkpointed after 120 scenarios):** `90,112 bytes` (~88 KiB)
- **Peak Python memory overhead (`tracemalloc`):** `0.30 MiB`

### Live Same-Model A/B Context Engineering Benchmark (`benchmark_context_engineering.py`)

Evaluated on the **same approved model** (`openai/gpt-oss-120b` via Groq, `temperature=0`, JSON output) across **16 identical synthetic multi-turn scenarios** comparing Arm A (no contextual memory) vs Arm B (with `ContextEngineer` 12-dimension privacy-filtered context):

| Metric | Arm A (No Context) | Arm B (With Context Engineering) |
|---|---:|---:|
| **Overall accuracy (initial 16-scenario run)** | **18.8%** (3/16) | **93.8%** (15/16) |
| Intent understanding | 0.0% | 100.0% |
| Correct tool selection | 0.0% | 100.0% |
| Follow-up resolution | 0.0% | 100.0% |
| Planning accuracy *(initial run)* | 33.3% | 66.7%* |
| Recovery accuracy | 50.0% | 100.0% |
| Empty/missing-context abstention | 100.0% | 100.0% |
| **False assumptions** | **3 (18.8%)** | **1 (6.2%)*** |
| Avg prompt tokens / call | 249.2 | 394.9 |
| Total tokens (16 calls) | 7,724 | 10,175 |
| Latency median / p95 | 0.853s / 2.213s | 0.831s / 1.246s |

*\*The single Arm B failure (`ab_11_plan_observe_blocks_mutation`) exposed a real token-budget bug where `read_only_no_mutations` was truncated under `GOAL_PLANNING`'s 30-token constraint cap. After moving the explicit `OBSERVE (READ-ONLY: ... FORBIDDEN)` rule to index 0 and raising `constraints_tokens` to 50 (+ unit regression test), live re-verification of `ab_11` on `openai/gpt-oss-120b` returned **PASS** (`tool="none"`, `false_assumption=False`, `0.974s`, `558 tok`).*

## 8. Known Limitations

- Reference resolution (`memory/resolver.py`) is currently deterministic over structured state; open-ended semantic follow-ups outside the structured resolver fall through cleanly to the LLM with the `ContextBundle` attached rather than executing unvalidated tool actions.
- Automated code repair remains strictly scoped to a single unambiguous missing Java semicolon (`dev_assistant.verified_repair`); referencing an unsupported test failure explains the limitation accurately while preserving task context.
- Semantic retrieval uses lightweight in-memory SQLite FTS5 BM25 keyword matching (no vector database or background embedding model), which may miss pure synonym queries that share zero lexical tokens unless covered by recent turns or rolling summaries.
- Live interactive voice + desktop acceptance on the updated build remains pending alongside the open Phase 4.7/4.8 desktop checks.
