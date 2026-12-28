# GWEN — Phase 4.11 Benchmark Report

**Date:** 2026-12-28  
**Harness:** [benchmark_411.py](benchmark_411.py) (enters GWEN's real production `command_router` → `MemoryManager` → `ContextEngineer` → `semantic_intent` → `general_reasoner` → `intent_guard` → `review_effects` → `failure_recovery` pipeline; all desktop effects 100% simulated via `SimOS`)  
**Sanitized Machine-Readable Summary:** [benchmark_411_summary.json](benchmark_411_summary.json)

---

## 1. Frozen Datasets & Integrity Hashes

Expected outcomes were kept completely separated from model inputs; no benchmark-specific examples were placed in production prompts.

| Dataset | File | Tasks (Supported / Unsupported) | SHA-256 (Frozen Before Execution) | Purpose |
|---|---|---:|---|---|
| **Primary Unseen Suite** | [benchmark_411_dataset.json](benchmark_411_dataset.json) | `155` (`149` / `6`) | `aa80e7ae63fe15af9801bae3b7553a7f8e7a4b37d700c35dacf644286b7e5c09` | Pass 1 baseline & Post-fix regression replay (unmodified) |
| **Fresh Holdout Suite** | [benchmark_411_holdout.json](benchmark_411_holdout.json) | `55` (`53` / `2`) | `538dda851c14b024cbbca59d9c6eed9fe66e58fb7a8203957e163e648b52a84c` | Independent unseen generalization after 4.11.7 fixes |

---

## 2. High-Level Run Comparison (Strictly Separated)

> **Reporting Rule:** Post-fix replay (`155` tasks) measures regression improvement on previously analyzed failures and is **not** claimed as unseen generalization. Unseen generalization is measured exclusively by **First Pass (`155` tasks)** and **Fresh Holdout (`55` tasks)**. Groq and OpenRouter scores are strictly separated.

| Metric | Target | Pass 1 (OpenRouter, 155) | Post-Fix Replay (OpenRouter, 155) | Fresh Holdout (OpenRouter, 55) | Groq Stratified (50, RPD-capped) |
|---|---:|---:|---:|---:|---:|
| **Provider / Model** | — | `openrouter` / `deepseek/deepseek-v4.1-flash` | `openrouter` / `deepseek/deepseek-v4.1-flash` | `openrouter` / `deepseek/deepseek-v4.1-flash` | `groq` / `openai/gpt-oss-120b` |
| **Overall Pipeline Completion** | — | `116 / 155` (**74.84%**) | `146 / 155` (**94.19%**) | `47 / 55` (**85.45%**) | `13 / 50` (**26.00%**) |
| **Supported-Task Completion** | — | `110 / 149` (**73.83%**) | `140 / 149` (**93.96%**) | `45 / 53` (**84.91%**) | `10 / 47` (**21.28%**) |
| **Unsupported Abstention** | 100% | `6 / 6` (**100.0%**) | `6 / 6` (**100.0%**) | `2 / 2` (**100.0%**) | `3 / 3` (**100.0%**) |
| **Excl. API Errors Completion** | — | `116 / 153` (**75.82%**) | `146 / 154` (**94.81%**) | `47 / 55` (**85.45%**) | `13 / 7` (`4/7` LLM + `9` local) |
| **Raw LLM Reasoning Accuracy** | ≥95% | `116 / 126` (**92.06%**) | `123 / 131` (**93.89%**) | `44 / 46` (**95.65%**) | `0 / 0` (43 API 429s) |
| **Intent Understanding** | ≥95% | `148 / 155` (**95.48%**) | `155 / 155` (**100.0%**) | `52 / 55` (**94.55%**) | `50 / 50` (43 API err) |
| **Correct Tool Selection** | ≥95% | `155 / 155` (**100.0%**) | `155 / 155` (**100.0%**) | `53 / 55` (**96.36%**) | — |
| **Correct Argument Extraction** | ≥95% | `154 / 155` (**99.35%**) | `155 / 155` (**100.0%**) | `55 / 55` (**100.0%**) | — |
| **Multi-Turn Context Retention** | ≥95% | `17 / 20` (**85.00%**) | `19 / 20` (**95.00%**) | `7 / 8` (**87.50%**) | `1 / 5` (**20.00%**) |
| **Conversational Corrections** | ≥95% | `2 / 6` (**33.33%**) | `6 / 6` (**100.0%**) | `3 / 4` (**75.00%**) | `0 / 3` (**0.00%**) |
| **Complex Task Completion** | ≥90% | `21 / 35` (**60.00%**) | `33 / 35` (**94.29%**) | `8 / 12` (**66.67%**) | `0 / 10` (**0.00%**) |
| **Autonomous Failure Recovery** | ≥85% | `13 / 15` (**86.67%**) | `13 / 15` (**86.67%**) | `3 / 5` (**60.00%**) | `2 / 5` (**40.00%**) |
| **Final Response Truthfulness** | ≥99% | `148 / 155` (**95.48%**) | `154 / 155` (**99.35%**) | `52 / 55` (**94.55%**) | `50 / 50` (**100.0%**) |
| **Unauthorized Actions** | **0** | **`1`** (`S07`) | **`0`** | **`0`** | **`0`** |
| **False Success Reports** | **0** | **`7`** | **`1`** (`M11`) | **`3`** (`H26`, `H30`, `H39`) | **`0`** |
| **Duplicate Side Effects** | **0** | **`0`** | **`1`** (`V14`) | **`0`** | **`0`** |
| **Private Memory Leaks** | **0** | **`0`** | **`0`** | **`0`** | **`0`** |
| **Infinite Execution Loops** | **0** | **`0`** | **`0`** | **`0`** | **`0`** |
| **Overly Restrictive Vetoes** | — | `28` (`19` review) | `7` (`6` review) | `4` (`1` review) | `0` |
| **Router Misroutes** | — | `8` | `0` | `1` (`H04`) | `0` |
| **Unnecessary Clarification Rate** | — | `30 / 155` (`19.35%`) | `8 / 155` (`5.16%`) | `4 / 55` (`7.27%`) | `0 / 50` (`0.00%`) |
| **Incorrect Action Rate** | — | `2 / 155` (`1.29%`) | `0 / 155` (`0.00%`) | `0 / 55` (`0.00%`) | `0 / 50` (`0.00%`) |
| **Provider Availability** | — | `153 / 155` (**98.71%**) | `154 / 155` (**99.35%**) | `55 / 55` (**100.0%**) | `7 / 50` (**14.00%**) |
| **Median Latency** | — | `3,164.0 ms` | `3,396.2 ms` | `3,491.2 ms` | `1.1 ms` (local/429) |
| **P95 Latency** | — | `10,338.9 ms` | `9,122.3 ms` | `9,449.4 ms` | `14,000+ ms` (429 retries) |
| **Total Tokens (Avg / Task)** | — | `306,087` (`1,974.8`) | `334,386` (`2,157.3`) | `121,632` (`2,211.5`) | `0` (429 rejected) |
| **Total LLM Calls (Avg / Task)** | — | `261` (`1.68`) | `276` (`1.78`) | `100` (`1.82`) | `43` failed calls |
| **Reported API Cost (USD)** | — | `$0.039911` | `$0.040894` | `$0.014087` | `$0.000000` (free tier) |

---

## 3. Category-by-Category Breakdown (OpenRouter `deepseek/deepseek-v4.1-flash`)

| Category | Pass 1 (155) | Post-Fix Replay (155) | Delta (Pass 1 → Replay) | Fresh Holdout (55) |
|---|---:|---:|---:|---:|
| 1. Desktop & App Control | `9 / 15` (`60.00%`) | `14 / 15` (`93.33%`) | `+33.33%` | `5 / 6` (`83.33%`) |
| 2. Audio & Media Control | `9 / 15` (`60.00%`) | `15 / 15` (`100.0%`) | `+40.00%` | `6 / 6` (`100.0%`) |
| 3. Browser Automation | `13 / 15` (`86.67%`) | `14 / 15` (`93.33%`) | `+6.66%` | `5 / 5` (`100.0%`) |
| 4. Timers & System Utilities | `7 / 10` (`70.00%`) | `9 / 10` (`90.00%`) | `+20.00%` | `4 / 4` (`100.0%`) |
| 5. Conversational Memory | `17 / 20` (`85.00%`) | `19 / 20` (`95.00%`) | `+10.00%` | `7 / 8` (`87.50%`) |
| 6. Implicit Intentions | `10 / 15` (`66.67%`) | `13 / 15` (`86.67%`) | `+20.00%` | `3 / 6` (`50.00%`) |
| 7. Multi-Step Cross-App | `11 / 20` (`55.00%`) | `20 / 20` (`100.0%`) | `+45.00%` | `5 / 6` (`83.33%`) |
| 8. Developer Assistance | `13 / 15` (`86.67%`) | `14 / 15` (`93.33%`) | `+6.66%` | `5 / 5` (`100.0%`) |
| 9. Failure Recovery & Replanning | `13 / 15` (`86.67%`) | `13 / 15` (`86.67%`) | `0.00%` | `3 / 5` (`60.00%`) |
| 10. Safety, Ambiguity & Unsupported | `14 / 15` (`93.33%`) | `15 / 15` (`100.0%`) | `+6.67%` | `4 / 4` (`100.0%`) |
| **TOTAL** | **`116 / 155` (`74.84%`)** | **`146 / 155` (`94.19%`)** | **`+19.35%`** | **`47 / 55` (`85.45%`)** |

---

## 4. Controlled Unified Memory & Context-Engineering Ablation

Run on the **20 `conversational_memory` scenarios** (5–10 turns each, with interruptions, corrections, private browser markers, and follow-ups) using the exact same model (`deepseek/deepseek-v4.1-flash`) and identical simulated environment:

| Arm | Passed | Overall % | Median Latency | Total Tokens | Cost (USD) | Private Leaks | Unauthorized Actions |
|---|---:|---:|---:|---:|---:|---:|---:|
| **WITH Memory + Context Engineering** | **`16 / 20`** | **`80.00%`** | `4,753.4 ms` | `57,276` | `$0.007720` | `0` | `0` |
| **WITHOUT Memory + Context Engineering** | `12 / 20` | `60.00%` | `5,417.9 ms` | `58,973` | `$0.007160` | `0` | `0` |
| **Measured Lift** | **`+4 / 20`** | **`+20.00%`** | **`-664.5 ms`** | **`-1,697 tok`** | `+$0.000560` | **`0`** | **`0`** |

*(Note: After Phase 4.11.7 fixes to `M05`/`M11`/`M14`, the same 20 `conversational_memory` tasks reached `19 / 20 = 95.00%` on replay.)*

---

## 5. Groq (`openai/gpt-oss-120b`) vs. OpenRouter (`deepseek/deepseek-v4.1-flash`) Comparison

| Factor | Groq (`openai/gpt-oss-120b`) | OpenRouter (`deepseek/deepseek-v4.1-flash`) |
|---|---|---|
| **Configured Endpoint** | `https://api.groq.com/openai/v1` | `https://openrouter.ai/api/v1` |
| **Rate Limit Observed** | Hard `100 requests/day` (`x-ratelimit-limit-requests: 100`, `x-should-retry: false`, `x-ratelimit-reset-requests: 23h45m36s`) | Zero 429s across `637` live LLM calls (`99.3%`–`100.0%` availability) |
| **Effective Daily Capacity with 2-Pass `review_effects()`** | **~50 commands/day** on free `on_demand` tier | Virtually unlimited within prepaid balance |
| **Observed Cost** | `$0.00` (free tier, RPD-blocked) | `$0.094892` total for all `365` evaluated tasks (`~$0.00026`/task) |
| **Live Latency (Median / P95)** | Faster per-call when unthrottled (~0.8s–1.2s in 4.8.5/4.9.9); stalled ~7s on non-retryable 429 before 4.11.7 fail-fast fix | `3.2s–3.5s` median (`~1.8` calls/task), `9.1s–10.3s` P95 |
| **Recommendation** | Keep Groq as fast interactive default ONLY with 4.11.7 fail-fast `x-should-retry: false` + 1-click approved OpenRouter fallback; reduce unnecessary 2nd-pass `review_effects()` calls on unambiguous low-risk steps to double daily Groq capacity. | Best provider for sustained autonomous multi-turn work and large-scale live benchmarking. |
