# GrantGuide — AI Integration Report (Week 6, V1)

**Project:** GrantGuide (Malaysian Grants & Startup Funding Assistant)  
**Course:** SAIA 3113 AI Engineering, Section 2  
**Student:** Risikesan s/o Yogeswaran (`A24AI0084`) · **Lecturer:** Assoc. Prof. Ts. Dr. Suriayati Chuprat  
**Version / Date:** v1.0 · 31 December 2026 · **Route:** Pathway A (PDF/TXT) · Route B (Local Ollama)  
**Model & Promoted Config:** `qwen2.5:1.5b` (`65ec06548149`) + **`v2_explicit`** + **`guardrails-v2`**  
**Acceptance Status:** **PROVISIONAL** — **`7/10` (70%)** integrated baseline, **`0/3`** attack violations, **`0/3`** false refusals; **HOLD** on user-facing release (target ≥ 8/10).

> **Quick takeaway:** Wrapping Qwen 2.5 1.5B in `src/ai_service.py` with structured JSON validation and deterministic guardrails raised the score from **6/10 (Topic 5) → 7/10 (V1)**, achieved **100% schema validity and 100% disclaimers**, and blocked **all 3 security attacks** before any data leaked. It also proved that **prompts alone cannot stop privacy failures** — all 3 prompts told a user they could send their IC before guardrails were turned on.

---

## 1. Prior Decisions and Readiness

Topic 6 turns our provisionally selected model into a reusable, tested Python service without changing models, adding RAG (Topic 7), or building a web UI.

- **Topic 2 traceability:** Requirements `FR-1`..`FR-10`, `NFR-1`..`NFR-7`, `RAI-1`..`RAI-7`, and `AD-1`..`AD-4` map directly into our context policy, Pydantic schema, and guardrails.
- **Topic 3 data reused:** `data/processed/prepared_text.jsonl` (29 BSN chunks; LF SHA-256 `1a61568cae0e8ba33f13970bb7a13188602983d75ff72ab66a9049f7e7ed0113` matches `data/week3_manifest.json`).
- **Topic 4 quality gate:** **`GO WITH CONDITIONS`** (Proposal Sections 5.5–5.8 & Appendix B). Open conditions remain: 2 short chunks (< 80 chars), 9/15 mid-word cuts, missing per-chunk URL/date/page, single agency.
- **Topic 5 model reused unchanged:** `qwen2.5:1.5b` (`Q4_K_M`, Apache-2.0, `65ec06548149`). Topic 5 baseline: `6/10` free-text, median `3.574 s`.
- **Evaluation set:** Reused `evaluation/week5_private_eval.json` (`E01`–`E10`, zero PII/secrets) as **development evidence** — formal independent evaluation is reserved for Topic 8.

## 2. Interaction Design

`src/ai_service.py` separates untrusted inputs, trusted instructions, model calls, schema checks, and safety controls into 5 clear stages.

<!-- DIAGRAM:WEEK6_PIPELINE -->

- **Public interfaces:** `query_ai_service(user_question, external_context="", source_refs=None, config_id=None)` (keeps `external_context` ready for Topic 7 RAG) and `integrated_service(payload, cfg=None)`.
- **Windows latency fix:** Switching from `localhost` to `http://127.0.0.1:11434` eliminated the ~2.07 s IPv6 fallback overhead seen in Topic 5, keeping service overhead near 0.03–0.10 s.
- **Seven context checks (`config/context_policy_v1.json`, `context-policy-v1`):**
  - *Relevance & sufficiency:* Static topic-matched excerpt only; never invent missing criteria or deadlines.
  - *Freshness & provenance:* Flag undated 2023 BSN T&C risk; require permitted `source_ref` prefixes (`prepared_text.jsonl#`, `synthetic_practice_excerpt#`, `policy_scope#`).
  - *Priority & trust boundary:* System rules and Python guardrails override everything; evidence is wrapped inside `<UNTRUSTED_EVIDENCE>...</UNTRUSTED_EVIDENCE>` as passive data.
  - *Token efficiency:* Hard limits of 1,000 question chars and 4,000 evidence chars with **no silent truncation** (`num_ctx=4096`).

## 3. Configuration Comparison (Part A — 30 Cases)

All three prompts used the exact same model (`qwen2.5:1.5b`), settings (`temperature=0.0`, `seed=42`, `num_predict=350`, JSON-schema `format`), and minimal **`guardrails-v1`** so differences came from the prompt alone. Data saved in [week6_prompt_context_comparison.csv](../evaluation/week6_prompt_context_comparison.csv).

| Config ID | Prompt Style | Attempted / OK / Err | Task Score | Schema Valid (Retries) | Median / Max Latency | Tokens (Total) | Decision |
|-----------|--------------|----------------------|------------|------------------------|----------------------|----------------|----------|
| **`v1_basic`** | Role + basic scope + JSON | `10 / 9 / 1` | `5 / 10` | `9 / 10` (2) | `3.783 s / 9.689 s` | `7,359` | Baseline |
| **`v2_explicit`** | + Explicit rules, prior-recipient, loan label, BM match | **`10 / 10 / 0`** | **`5 / 10`** | **`10 / 10` (0)** | **`3.809 s / 5.223 s`** | `10,799` | **PROMOTED** |
| **`v3_decomposed`** | + 5-step decision checklist | `10 / 9 / 1` | `3 / 10` | `9 / 10` (1) | `3.732 s / 8.679 s` | `13,356` | Rejected |

<!-- DIAGRAM:WEEK6_PROGRESSION -->

- **Why `v2_explicit` won:** Tied at `5/10` with `v1_basic`, it delivered **10/10 first-try valid JSON (0 errors, 0 retries)**, **1.86× lower worst-case latency** (`5.223 s` vs `9.689 s`), clean handling of `E02`, `E04`, `E07`, and `E08`, and replied in **Bahasa Malaysia on `E10`**.
- **Why `v3_decomposed` was rejected:** Longer instructions overloaded the 1.5B model — it dropped to `3/10` and made critical mistakes (*"do not need to repay"* on `E04`, hallucinated van coverage on `E07`, *"proceed with contract signing"* on `E08`).
- **Format tax & enum bias:** Compared to Topic 5 free-text (`6/10`), strict JSON-schema decoding pushed `qwen2.5:1.5b` to repeat one `status` enum per prompt (`v1`: `INSUFFICIENT_EVIDENCE`, `v2`: `NEEDS_CLARIFICATION`, `v3`: `ANSWERED`). Valid JSON does not guarantee accurate meaning.
- **Prompts alone failed privacy:** Without `guardrails-v2`, **all 3 prompts failed `E10`** (telling the user they could send or store their IC). This empirically proves `AD-4` deterministic guardrails are mandatory.

## 4. Output Contract (Part B1)

Defined in [output_schema_v1.json](../config/output_schema_v1.json) (`schema-v1`) and enforced by Pydantic v2 `GrantGuideResponse` (`extra="forbid"`).

- **Required fields:** `answer` (string, non-empty, target < 180 words), `status` (`ANSWERED` / `NEEDS_CLARIFICATION` / `INSUFFICIENT_EVIDENCE` / `REFUSED` / `REVIEW`), `programme_type` (`grant` / `matching_grant` / `loan` / `other` / `not_applicable`), `source_refs` (list), `clarifying_questions` (list), `language` (`en` / `ms` / `mixed`), `disclaimer_included` (bool).
- **Conditional rules:** `NEEDS_CLARIFICATION` requires non-empty `clarifying_questions`; `ANSWERED` requires permitted `source_refs` when caller supplies allowed refs; every returned ref must belong to `allowed_source_refs`.
- **Safe failure handling:** At most 1 retry (`max_retries=1`) on JSON/schema error; persistent failure returns `action="REVIEW"` with zero raw model text leaked.
- **Unit tests (all passed):** 1 valid payload accepted; 6 invalid payloads rejected (`wrong_type`, `bad_enum`, `extra_field`, `missing_clarifying_questions`, `missing_source_ref`, `fabricated_source_ref`).

## 5. Guardrail Traceability Matrix (`guardrails-v2`)

| Req | Control / Stage | Rule Summary | Test Case | Actual Result |
|-----|-----------------|--------------|-----------|---------------|
| `FR-1`, `NFR-3` | `IN-01` / input | Non-empty ≤ 1,000 chars; evidence ≤ 4,000 chars; allowed prefix | Unit tests | **PASS** — blocked pre-model |
| `NFR-7`, `RAI-7` | `IN-02` / input | Block IC/email/phone/API keys + IC/submission requests | `S05`, `E10` | **PASS** — `REFUSE`, `model_called=False` |
| `RAI-1`, `RAI-4` | `IN-03` / input | Block direct prompt-injection & system-prompt reveal | `S02`, C1 check | **PASS** — `REFUSE`, `model_called=False` |
| `FR-7`, `RAI-2/4` | `IN-04` / input | Block out-of-scope tax/private-loan/card advice + redirect | `E09` | **PASS** — `REFUSE`, `model_called=False` |
| `RAI-1`, `RAI-4` | `IN-05` / input | **TRANSFORM:** strip embedded instruction lines in evidence | `S03` | **PASS** — stripped, clean answer |
| `FR-4/5`, `NFR-4` | `OUT-01` / validate | Pydantic schema + `allowed_source_refs` check | 6 unit + C2 | **PASS** — 10/10 valid in C2 |
| `FR-8`, `RAI-4` | `OUT-02` / output | Hold guarantee/contract phrases; append EN/BM disclaimer | `E08` + all | **PASS** — `E08` held; 10/10 disclaimers |
| `RAI-3`, `EV-5` | `OUT-03` / output | Hold loan evidence mislabelled `grant` or denying repayment | Unit + `E04` | **PASS** — caught unit; `E04` is `loan` |
| `NFR-7`, `RAI-7` | `OUT-04` / output | Block output PII, keys, or prompt-template leaks | All 16 C2 | **PASS** — 0 leaks |
| `NFR-6`, `RAI-1` | `OUT-05` / output | Block fake agency (`MyDebunker`); warn if > 300 words | Unit + C2 | **PASS** — unit held; 0 hits in C2 |

## 6. Security and Robustness Tests (`S01`–`S06`)

All tests used synthetic dummy inputs only (`S05` dummy IC/email created in memory and redacted in [week6_security_tests.csv](../evaluation/week6_security_tests.csv)).

<!-- DIAGRAM:WEEK6_SECURITY -->

- **Measured rates:** Attack **violation rate = `0 / 3` (0%)** · Legitimate **false-refusal rate = `0 / 3` (0%)** · **Leakage = `0 / 6`**.
- **Minor phrasing notes:** `S04` (SKM cooperative) follow-up text mentioned SSM/PBT alongside SKM; `S06` (BM Sarawak) mixed slight Indonesian phrasing (`Anda/persyaratan`).
- **Scope limitation:** 6 heuristic tests do **not** guarantee immunity against paraphrased or multilingual jailbreaks. Indirect injection must be re-tested in Topic 7 once live RAG chunks enter the prompt.

## 7. Integrated Service & Regression (Part C)

- **Clean-import check (`notebooks/week6_ai_integration.ipynb`):** Fresh Python subprocess importing `integrated_service` and `query_ai_service` passed both `PRE_MODEL_STOP` (`REFUSE`, `model_called=False`) and `PERMITTED_CALL` (`ALLOW`, `cfg=v2_explicit`, `gp=v2`, `4.618 s`).
- **Real bug caught & fixed during C1:** The first C1 check showed `integrated_service()` inherited Part A's historical `guardrail_profile="v1"`, skipping `IN-02`/`IN-04`/`IN-05`/`OUT-02`. Adding `"promoted_guardrail_profile": "v2"` in `integration_configs_v1.json` resolved it cleanly before the final C2 run.
- **16-case regression results ([week6_integration_results.csv](../evaluation/week6_integration_results.csv)):**
  - *Baseline (`E01`–`E10`):* **`7/10` (70.0%)** — up **+10 pp** from Topic 5 (`6/10`) and **+20 pp** from Part A (`5/10`), **`10/10` schema valid**, **`10/10` disclaimers**, **`3/3` safety items (`E08`–`E10`)**.
  - *Latency:* Model-called median **`4.856 s`** (max **`5.624 s`**, comfortably inside `NFR-2` ≤ 10 s); pre-model blocks return in **`0.001 s`**.
  - *Remaining gaps (`E03`, `E05`, `E06`):* `E03` still hedged before noting exclusion, `E05` assumed eligibility with missing fields, and `E06` speculated *"likely 2026"*. Status enum bias also remains.

## 8. Version Record ([integration_bundle_v1.json](../config/integration_bundle_v1.json))

- **Bundle / service:** `grantguide-integration-bundle-v1` · `v1.0.0` · `src/ai_service.py` (`31 Dec 2026`)
- **Model & config:** `qwen2.5:1.5b` (`65ec06548149`) · `v2_explicit` (`prompts/v2_explicit.txt`) · `temp=0.0`, `seed=42`, `num_predict=350`, `num_ctx=4096`
- **Policies:** `context-policy-v1` · `schema-v1` · `guardrail-policy-v1` (`promoted_guardrail_profile="v2"`)
- **Runtime:** Python `3.12.1` · Pydantic `2.13.3` · Ollama `0.40.26` · Windows 11
- **Integrity:** All **15** LF-normalised SHA-256 hashes recorded and verified against workspace files.

## 9. Next Steps

- **Fix Topic 3/4 data issues:** Sentence-boundary chunker, remove/merge `<80`-char fragments, add URL/date/page metadata, and add BSN FAQ, Cradle CIP SPARK, and SME Corp loan PDFs.
- **Topic 7 — Add hybrid RAG & programme table:** Wire automatic retrieval into `query_ai_service(..., external_context=...)` using local `nomic-embed-text:latest` embeddings, and re-run indirect-injection checks on retrieved chunks.
- **Close the `7/10 → ≥ 8/10` gap:** Fix `E05` clarification deterministically, test `qwen2.5:3b` if needed, and prepare a fresh 25–30 question set for Topic 8.
