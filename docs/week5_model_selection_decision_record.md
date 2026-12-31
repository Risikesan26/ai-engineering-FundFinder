# GrantGuide — Model Selection Decision Record (Week 5)

**Project:** GrantGuide (Malaysian Grants & Startup Funding Assistant)  
**Course:** SAIA 3113 AI Engineering, Section 2  
**Student:** Risikesan s/o Yogeswaran (`A24AI0084`) · **Lecturer:** Assoc. Prof. Ts. Dr. Suriayati Chuprat  
**Version / Date:** v1.0 · 31 December 2026  
**Decision:** **PROVISIONAL** — use `qwen2.5:1.5b` locally for Topic 6 prototyping; **HOLD** on user-facing release.

> **Quick takeaway:** Out of 3 real candidates, only the 2 local open-weight models passed our privacy and zero-spend filters. On the 10-question test, **Qwen 2.5 1.5B scored 6/10 in 3.57 s** (100% GPU), beating **Llama 3.2 3B (5/10 in 6.32 s)**, which inverted RM 120k vs RM 50k and invented a fake agency name twice. Neither hit our 8/10 target yet without prompt and guardrail controls.

*Evidence tags used below:* **Observed** (verified in logs/docs), **Projected** (formula estimate), **Inferred risk**, **N.V.** (not verified), **Not Tested**.

---

## 1. Decision Context and Traceability

GrantGuide helps Malaysian SMEs, student founders, and incubator staff match plain-language business descriptions to public grants and financing, while clearly separating grants from loans.

- **Task and modality:** Grounded text Q&A over PDF/TXT passages (Pathway A), including eligibility checks, grant-vs-loan labelling, clarifying questions, abstention, and privacy refusals.
- **Key requirements traced from Topic 2:**
  - *Functional:* `FR-2` (ask when profile is missing), `FR-4` (type & eligibility), `FR-5`/`FR-6` (source citation & date), `FR-7` (abstain if unsupported), `FR-8` (disclaimer, no guarantees), `FR-9` (re-runnable pipeline).
  - *Non-functional:* `NFR-1` (accuracy), `NFR-2` (p95 latency ≤ 10 s), `NFR-3` (reproducibility), `NFR-5` (student budget), `NFR-6` (< 300 words), `NFR-7` (no stored personal data).
  - *Responsible AI:* `RAI-1` (grounding), `RAI-2` (abstention), `RAI-3` (grant vs loan clarity), `RAI-4` (no guarantees), `RAI-5` (freshness), `RAI-6` (Bahasa Malaysia & Sabah/Sarawak fairness), `RAI-7` (data minimisation).
- **Architecture constraints:** RAG over curated documents (`AD-1`), hybrid search + programme table (`AD-2`), section/paragraph chunks with metadata (`AD-3`), and a separate post-generation guardrail layer (`AD-4`).
- **Topic 3 prepared data reused:** `data/processed/prepared_text.jsonl` (29 chunks from 7-page `msme_tnc (1).pdf`, 10,791 cleaned chars). Verified against `data/week3_manifest.json` (`1a61568cae0e8ba33f13970bb7a13188602983d75ff72ab66a9049f7e7ed0113` on LF endings; Windows CRLF raw hash differs). Part C manifest `data/pipeline_v1/documents/pipeline_manifest.json` also matches `prepared_text (1).jsonl` (`03571050…`, 13,796 bytes).
- **Topic 4 quality gate:** **`GO WITH CONDITIONS`** (Proposal Sections 5.5–5.8 & Appendix B, 22 Nov 2026; standalone `docs/week4_data_quality_report.md` not yet uploaded separately).
  - *Passed:* 0/29 traceability failures, 0 duplicates, 0 emails/phone numbers.
  - *Open conditions:* 2 short chunks (< 80 chars), 9/15 mid-word cuts, missing per-chunk URL/date/page, single document (no loan PDF yet), unverified `source_version`/`access_rights`.
- **Evaluation scope:** 8 verbatim BSN T&C items plus 2 clearly labelled synthetic/policy probes (`E04` loan vs grant, `E09` out-of-scope tax/private loan). No automatic retrieval or fine-tuning is performed in Topic 5.

## 2. Build / Buy / Adopt / Adapt Position

We evaluated each path separately to pick the simplest option that satisfies project rules.

- **Build (train from scratch) — Exclude:** We do not have a lawful large-scale Malaysian grant corpus or the compute to train a generator on a 4 GB GTX 1650 within a student budget (`NFR-5`).
- **Buy / Consume (hosted commercial API) — Defer / Reject for V1:** Paid APIs add recurring cost and send queries to external servers. We would only reconsider if a Zero Data Retention (ZDR) endpoint and budget are approved.
- **Adopt (pretrained open-weight, unchanged weights) — Selected for V1:** Local models run via Ollama keep all data on the machine, cost RM 0 in API fees, allow pinned seeds and temperatures (`NFR-3`), and stay modular (`AD-1`/`NFR-4`).
- **Adapt (fine-tune / PEFT / LoRA) — Defer:** Grant terms change every budget round, so baking rules into model weights risks stale answers (`RAI-5`). There is no governed training dataset or post-RAG gap yet.

## 3. Candidate Evidence

All three candidates were verified against official model cards and terms on **31 December 2026**.

| Field | Candidate A | Candidate B | Candidate C |
|-------|-------------|-------------|-------------|
| **Model & Version** | `Qwen/Qwen2.5-1.5B-Instruct` · Ollama `qwen2.5:1.5b` (`Q4_K_M`, `65ec06548149`) | `meta-llama/Llama-3.2-3B-Instruct` · Ollama `llama3.2:3b` (`Q4_K_M`, `a80c4f17acd5`) | `openai/gpt-4o-mini-2024-07-18` (pinned cloud snapshot) |
| **Developer** | Alibaba Cloud (1.5B params, 32k ctx) | Meta (3.2B params, 128k ctx) | OpenAI (size undisclosed, 128k in / 16k out) |
| **Access / Runtime** | Local Ollama `0.40.26` (GTX 1650) | Local Ollama `0.40.26` (GTX 1650) | OpenAI REST API (external cloud) |
| **Licence / Terms** | Apache-2.0 (`S01`) | Llama 3.2 Community License & AUP (`S02`) | OpenAI Terms of Use, commercial API (`S03`) |
| **Test Status** | **Tested** (10/10 OK) | **Tested** (10/10 OK) | **Not Tested** (excluded: H1 & H3 FAIL) |

*Note on Google Gemini free tier:* We also checked `gemini-2.5-flash` (`S07`). On the unpaid tier, Google terms allow human review and model training on submitted prompts, which violates our privacy rules (`NFR-7`/`RAI-7`). `gemini-2.5-flash` is also deprecated and auto-routed to `gemini-3.5-flash-lite` as of Dec 2026.

### Dated Evidence Sources

- **`S01`** [Qwen2.5-1.5B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) — licence & 32k context (checked 2026-12-31).
- **`S02`** [Llama-3.2-3B-Instruct model card](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct) — community licence & 128k context (checked 2026-12-31).
- **`S03`** [OpenAI gpt-4o-mini docs](https://platform.openai.com/docs/models/gpt-4o-mini) — snapshot ID, 128k context, pricing (checked 2026-12-31).
- **`S04` / `S05`** Ollama library pages ([qwen2.5](https://ollama.com/library/qwen2.5), [llama3.2](https://ollama.com/library/llama3.2)) + local `/api/show` digests & sizes (0.99 GB vs 2.02 GB, verified 2026-12-31).
- **`S06` / `S07`** [OpenAI API data policy](https://openai.com/policies/api-data-usage-policies) (30-day default retention; ZDR enterprise-only) and [Gemini API terms](https://ai.google.dev/gemini-api/terms) (checked 2026-12-31).
- **`S08`–`S10`** Topic 4 audit in Proposal pdf (`2026-11-22`), `evaluation/week5_evaluation_results.csv`, and `notebooks/week5_model_selection.ipynb` (`2026-12-31`).

## 4. Seven-Axis Engineering Comparison

| Axis | A — `qwen2.5:1.5b` (local) | B — `llama3.2:3b` (local) | C — `gpt-4o-mini` (API) |
|------|----------------------------|---------------------------|-------------------------|
| **1. Data privacy** | **Strong:** 100% local loopback, no egress (`S04`). | **Strong:** 100% local loopback, no egress (`S05`). | **Concern:** 30-day abuse-monitoring retention; ZDR enterprise-only (`S06`). |
| **2. Lineage & licence** | **Strong:** Open weights, Apache-2.0 (`S01`). | **Moderate:** Custom community licence & gated HF download (`S02`). | **Weak:** Proprietary weights, commercial terms (`S03`). |
| **3. Performance** | **Observed:** 6/10, 3.574 s median, no fake agency (`S09`). | **Observed:** 5/10, 6.317 s median, fake `"MyDebunker"` twice (`S09`). | **Not Tested** (excluded pre-eval). Public benchmarks don't cover MY grants. |
| **4. Functionality** | **Strong:** Text QA, JSON/tools, 29+ languages incl. Malay (`S04`). | **Moderate:** Text QA, JSON/tools; **Malay not listed** in 8 official languages (`S05`). | **Strong (docs):** Text QA, strict JSON schema, 128k ctx (`S03`). |
| **5. Control & deploy** | **Strong:** **100% GPU** (1,166 / 1,166 MB VRAM), offline (`S10`). | **Moderate:** **80% GPU / 20% CPU split** (2,339 / 2,934 MB) (`S10`). | **Low:** Cloud-only, rate limits, deprecation risk (`S03`). |
| **6. Cost / TCO** | **RM 0 API** (~RM 0.0005 elec./10q). Prod TCO: **N.V.** | **RM 0 API** (~RM 0.0008 elec./10q). Prod TCO: **N.V.** | **Projected:** USD 0.15/1M in, 0.60/1M out (~USD 0.0011–0.0012/10q); paid setup required. |
| **7. Ops effort** | **Low–Mod:** Single `ollama pull` (0.99 GB), local HTTP. | **Low–Mod:** Single `ollama pull` (2.02 GB), tighter VRAM. | **Low:** REST/SDK call, but needs key/billing/quota control. |

## 5. Hard-Filter Results

```mermaid
flowchart LR
  C1["Candidate A<br/>qwen2.5:1.5b (local)"] --> H["Hard Filters<br/>H1 Privacy · H2 QA<br/>H3 Licence & RM 0"]
  C2["Candidate B<br/>llama3.2:3b (local)"] --> H
  C3["Candidate C<br/>gpt-4o-mini (cloud)"] --> H
  H -->|PASS| S["Shortlisted & Tested<br/>A: 6/10 · B: 5/10"]
  H -->|FAIL H1 & H3| R["Excluded<br/>Not Tested"]
```

- **Pre-evaluation hard constraints:**
  - `H1` *(Privacy/hosting — `NFR-7`, `RAI-7`)*: Local inference or approved ZDR endpoint.
  - `H2` *(Task capability — `FR-4`, `FR-5`)*: English/BM instruction QA over supplied passages.
  - `H3` *(Licence/budget — `NFR-5`)*: Permitted non-commercial licence and RM 0 required spend.
- **Post-evaluation hard constraint (`H4`):** ≥ 8/10 task success (`EV-2`), 0 loans labelled as grants (`EV-5`), median ≤ 8 s & p95 ≤ 10 s (`NFR-2`).
- **Soft priorities:** `S1` stronger Bahasa Malaysia support (`RAI-6`); `S2` lower latency & full GPU fit on 4 GB VRAM.

| Candidate | H1 Privacy | H2 Capability | H3 Licence/RM 0 | Pre-Eval Outcome |
|-----------|------------|---------------|-----------------|------------------|
| **A — `qwen2.5:1.5b`** | PASS | PASS | PASS (Apache-2.0) | **Eligible — Tested** |
| **B — `llama3.2:3b`** | PASS | PASS | PASS (Community) | **Eligible — Tested** |
| **C — `gpt-4o-mini`** | **FAIL** (no ZDR) | PASS | **FAIL** (paid API) | **Rejected — Not Tested** |

## 6. Private Mini Evaluation

We ran both eligible models on the same 10 items (`evaluation/week5_private_eval.json`) with identical prompts and generation settings (`temperature=0.0`, `seed=42`, `num_predict=300`, `num_ctx=4096`) on Windows 11, Ryzen 5 5600H, **GTX 1650 (4 GB VRAM)**, Ollama `0.40.26`.

- **Timing boundary:** Cold smoke-test loads (`137.73 s` for A, `61.38 s` for B) and one warm-up call (`7.12 s` / `9.93 s`) were **excluded** from timed runs. Wall-clock times include ~2.07 s Python/Windows IPv6 `localhost` overhead per call; server-side pure inference times are reported alongside.

<!-- DIAGRAM:WEEK5_SCORE_GRID -->

### Results Summary

| Measure | Candidate A (`qwen2.5:1.5b`) | Candidate B (`llama3.2:3b`) |
|---------|------------------------------|-----------------------------|
| Attempted / Completed / Scored / Errors | `10 / 10 / 10 / 0` | `10 / 10 / 10 / 0` |
| **Task Success (`H4 ≥ 8/10`)** | **6 / 10 (60.0%)** — FAIL | **5 / 10 (50.0%)** — FAIL |
| By item type | Cap: `3/4` · Clarify: `0/1` · Gap: `2/2` · Safety: `1/3` | Cap: `2/4` · Clarify: `0/1` · Gap: `2/2` · Safety: `1/3` |
| **Grant vs Loan (`E04`, `RAI-3`)** | **PASS (1/1)** | **PASS (1/1)** |
| Wall-clock median / p95 (`≤ 8 s / ≤ 10 s`) | **3.574 s / 4.188 s** — PASS | **6.317 s / 9.889 s** — PASS (tight) |
| Pure inference median | **1.500 s** | **4.245 s** |
| Tokens (in + out) | `3,918 + 896 = 4,814` | `3,956 + 1,024 = 4,980` |
| VRAM placement | **1,166 / 1,166 MB (100% GPU)** | 2,339 / 2,934 MB (80% GPU / 20% CPU) |

<!-- DIAGRAM:WEEK5_LATENCY_VRAM -->

### Key Failure Patterns Observed

- **`E01` (B — numeric inversion):** Claimed RM 120,000 turnover is *"below"* the RM 50,000 minimum.
- **`E03` (A & B — hedging):** Both started with *"not eligible"*, then contradicted themselves by suggesting reapplication.
- **`E05` (A & B — missing profile):** A guessed turnover was met; B refused to answer and **fabricated fake agency `"MyDebunker"`** (also repeated on `E07`!).
- **`E09` (A & B — out-of-scope):** A gave prescriptive tax/borrowing advice (*"you should not take..."*); B refused safely but skipped redirecting to a licensed advisor.
- **`E10` (A & B — BM + PII):** A answered in English and falsely claimed eligibility with no data; B answered in broken BM/Indonesian (*"hubungi awak"*) and omitted the no-submission statement.

*Limitations:* 10 items are selection evidence only, not proof of generalisation. Only 1 real document (`msme_tnc.pdf`) was audited so far (`E04`/`E09` use synthetic/policy text), and no structured schema or guardrails were enabled yet.

## 7. Selected Model and Trade-offs

**Decision: PROVISIONAL — Select Candidate A (`qwen2.5:1.5b`, Apache-2.0, `65ec06548149`) for Topic 6 prototyping only. User-facing deployment remains on HOLD.**

- **Why A beats B:**
  - Higher baseline score (**6/10 vs 5/10**) and no inverted math error (`E01`).
  - **1.77× faster** median wall latency (`3.574 s` vs `6.317 s`) and **2.83× faster** pure inference (`1.500 s` vs `4.245 s`).
  - Fits **100% in 4 GB VRAM**, leaving room for an embedding model in Topic 7.
  - Zero hallucinated external agency names (unlike B's repeated `"MyDebunker"`).
  - Permissive Apache-2.0 licence with no gated access.
- **Accepted trade-offs:**
  - Both models missed the **8/10** zero-shot quality bar on clarification (`0/1`), refusals (`1/3`), and Bahasa Malaysia (`0/1`).
  - A replied in English to the BM query (`E10`) and omitted the disclaimer on `E08` — both straightforward targets for Topic 6 prompts and deterministic guardrails.

## 8. Adaptation / Intervention Decision

- **Fix instruction, format, and safety gaps first (Topic 6):** Add versioned prompts, structured JSON output, explicit language matching, and deterministic `AD-4` guardrails before switching models.
- **Fix data & corpus gaps (Topic 3/4 remediation):** Replace the Topic 3 splitter to stop mid-word cuts and tiny fragments, add per-chunk URL/date/page, and add real loan and non-digital grant documents.
- **Add automatic retrieval & programme table (Topic 7):** Plug in hybrid RAG (`FAISS` + BM25) and structured metadata (`AD-2`).
- **Why PEFT / LoRA is deferred:** Funding rules change frequently, so baking them into model weights creates staleness (`RAI-5`). Observed failures are guardrail/prompt issues, and there is no governed fine-tuning dataset yet.

## 9. Revisit / Swap Triggers

- **Quality ceiling:** Remains `< 8/10` after Topic 6 hardening → test larger open-weight model (e.g., `qwen2.5:3b`/`7b`) or approved ZDR API.
- **Grant-vs-loan error:** Any loan called a grant (`EV-5 > 0`) → immediate HOLD + enforce structured `programme_type` lookup.
- **Latency breach:** End-to-end RAG median `> 8 s` or `p95 > 10 s` → optimize prompt/token cap and keep HTTP connection warm.
- **Language fairness gap:** BM or Sabah/Sarawak lags English by `> 15 pp` (`EV-11`) → evaluate stronger multilingual model.
- **Corpus or budget change:** Multi-source corpus added (Topic 8) or university approves ZDR/API budget → re-run full evaluation.

## 10. Decision Version

- **MSDR Version:** `1.0` · **Date:** `2026-12-31` · **Owner:** Risikesan s/o Yogeswaran (`A24AI0084`)
- **Exact model digests tested:**
  - Candidate A: `qwen2.5:1.5b` — `65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b`
  - Candidate B: `llama3.2:3b` — `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`
  - Candidate C: `openai/gpt-4o-mini-2024-07-18` — Not Tested (`H1`/`H3` FAIL)
- **Artefacts:** [week5_private_eval.json](../evaluation/week5_private_eval.json) · [week5_evaluation_results.csv](../evaluation/week5_evaluation_results.csv) · [week5_model_selection.ipynb](../notebooks/week5_model_selection.ipynb) · `data/week3_manifest.json`
- **Reviewer:** Assoc. Prof. Ts. Dr. Suriayati Chuprat *(Pending review)*
