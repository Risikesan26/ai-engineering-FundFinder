# GrantGuide — Topic 7 V2 AI Enhancement Report

| Field | Value |
|-------|-------|
| **Project** | GrantGuide: An AI Assistant for Malaysian Grants and Startup Funding |
| **Course / Section** | SAIA 3113 — AI Engineering (Section 2) |
| **Student / Owner** | Risikesan s/o Yogeswaran (`A24AI0084`) |
| **Lecturer / Reviewer** | Assoc. Prof. Ts. Dr. Suriayati Chuprat *(Pending review)* |
| **Report Version / Date** | `2.0` · `2026-12-31` |
| **Parent V1 (Preserved)** | `src/ai_service.py` · `config/integration_bundle_v1.json` *(unchanged)* |
| **Enhanced V2 Prototype** | [src/retriever.py](../src/retriever.py) · [src/ai_service_v2.py](../src/ai_service_v2.py) · [week7_v2_bundle.json](../config/week7_v2_bundle.json) |
| **Final Readiness Status** | **PROVISIONAL** — Working V2 Hybrid RAG Prototype; **HOLD** on production release (`Recall@5 = 5/8`, `EV-2 = 5/10` auto-RAG vs `7/10` hand-fed V1; `0/3` security violations, `0/3` false refusals, `3/3` failure tests passed) |

---

## 1. Readiness and Enhancement Design

### 1.1 Continuity from Topics 2–6

| Prior Stage | Status / Artefact | Role in Topic 7 |
|-------------|-------------------|-----------------|
| **Topic 2 Architecture** | `AD-1` (RAG), `AD-2` (hybrid + programme table), `AD-4` (guardrails), `FR-2`, `FR-3`, `FR-6`, `RAI-3`, `RAI-5`, `EV-1`–`EV-14` | Defines the exact enhancement target: automatic hybrid retrieval + structured programme metadata + freshness dates. |
| **Topic 3 Prepared Data** | `data/processed/prepared_text.jsonl` · `data/week3_manifest.json` | 29 BSN MSME Digital Grant T&C chunks verified by LF SHA-256 (`1a61568c…`) without modifying prepared output. |
| **Topic 4 Quality Gate** | **`GO WITH CONDITIONS`** (*Proposal Sections 5.5–5.8 & Appendix B*) | Open conditions retained (2 short chunks `<80` chars, 9/15 mid-word cuts, missing per-chunk URL/date/page, single agency). |
| **Topic 5 MSDR v1.0** | **`PROVISIONAL`** — `qwen2.5:1.5b` (`65ec06548149`, Apache-2.0) | Reused unchanged as generator; paired with local `nomic-embed-text:latest` (`0a109f422b47`, 768-d) for embeddings. |
| **Topic 6 V1 Service** | **Working V1** — `src/ai_service.py` (`7/10` hand-fed, `0/3` violations) | Preserved untouched for fair V1-vs-V2 comparison; all V1 guardrails (`guardrails-v2`) and Pydantic schema reused. |

### 1.2 Enhancement Design Summary (`AD-1` & `AD-2`)

| Design Element | Specification |
|----------------|---------------|
| **Current limitation** | V1 (`query_ai_service`) required callers to manually pass `external_context` and `source_refs` — no automatic retrieval (`FR-3`), no source URL/retrieval-date footer (`FR-6`/`RAI-5`), no structured programme table (`AD-2`), and residual `E05` hallucination on missing business profile fields (`FR-2`). |
| **Proposed enhancement** | **Hybrid RAG Retriever (`src/retriever.py`) + Structured Programme Table (`programme_table_v1.json`)** integrated into **`src/ai_service_v2.py`**, adding a calibrated low-confidence abstention gate (`V2-RET-CONF`), graceful `bm25_fallback`, deterministic `FR-2` missing-profile clarification (`V2-PROFILE-CHECK`), and deterministic `FR-6`/`RAI-5` provenance footer (`V2-FRESHNESS`). |
| **Engineering justification** | Malaysian grant rules live in external documents that change frequently (`AD-1`), while eligibility/type metadata (`matching_grant` vs `loan`, official URL, retrieval date) require deterministic accuracy (`AD-2`, `RAI-3`, `RAI-5`). Hybrid FAISS+BM25 RRF handles both semantic queries and exact Malaysian terms (`SSM`, `SKM`, `RM50,000`, BM aliases). |
| **Integration point** | Replaces manual `external_context` injection upstream of V1's `input_check` (`IN-05`) → `prepare` → `invoke` → `validate` → `output_check`. Pre-retrieval `IN-01`..`IN-04` runs *before* retrieval to save compute and prevent unsafe queries from touching the index. |
| **Success criteria** | (1) Dev tests `T01`–`T06` pass (`6/6`); (2) automatic RAG answers from question only with `Recall@5` measured (`EV-1` target `≥85%`); (3) `100%` allowed answers show URL + retrieval date (`FR-6`); (4) `0` security violations & `0` false refusals (`S01`–`S06`); (5) `3/3` failure tests pass (`F01`–`F03`); (6) honest V1-vs-V2 comparison documenting gains *and* regressions. |

```text
  [User Question (NO manual evidence)]
               |
               v
   1. Pre-retrieval input_check (IN-01..IN-04) --> [REFUSE / REVIEW] (ret=False, mc=False, 0.001 s)
               |
               v
   2. HybridRetriever (FAISS IndexFlatIP + BM25 RRF; 30 chunks; ~0.07 s warm) + programme_table_v1.json
         |-- if embedding error -> bm25_fallback (graceful degradation)
         |-- if !confidence_ok  -> V2-RET-CONF [INSUFFICIENT_EVIDENCE] (mc=False, ~0.06 s)
               |
               v
   3. Retrieval-boundary IN-05 TRANSFORM (strips embedded instructions in retrieved chunks)
               |
               v
   4. V2-PROFILE-CHECK (FR-2: if eligibility asked & <2/4 criteria -> NEEDS_CLARIFICATION, ~0.08 s)
      + AD-2 authoritative programme fact header (type, caps, doc_year — NO download date in prompt)
               |
               v
   5. V1 prepare -> invoke (qwen2.5:1.5b, num_predict=512) -> Pydantic validate -> output_check (OUT-01..05)
               |
               v
   6. V2-FRESHNESS footer (official URL + retrieval date) --> [Controlled V2 JSON response]
```

---

## 2. Implementation and Integration

### 2.1 Components Implemented
- **`config/programme_table_v1.json` (`AD-2`):** Records `BSN_GDPM_2023` (`matching_grant`, RM 5,000 cap, 50% ratio, prior-recipient excluded, official BSN URL, retrieval date `2026-11-18`, `document_year: 2023`) and `SYNTHETIC_PROG_X` (`loan`, 4% p.a., 5-year tenure, optional 30% rebate, explicitly tagged `is_synthetic: true` as Topic 4 Condition 2 placeholder).
- **`config/retrieval_policy_v1.json` (`retrieval-policy-v1`):** Local Ollama `nomic-embed-text:latest` (768-d, 323 MB VRAM, **100% GPU** alongside `qwen2.5:1.5b` = 1,489 / 4,096 MiB total), FAISS `IndexFlatIP` with L2 normalisation, pure-Python BM25 (`k1=1.5, b=0.75`) with bilingual BM/EN aliases (*geran→grant digital, jualan→sales turnover, syarikat→business pmks ssm*, etc.), weighted RRF (`rrf_k=60, dense=0.6, lex=0.4`, `top_k_context=3`, `top_k_eval=5`).
- **`src/retriever.py`:** Verifies LF SHA-256 of `data/processed/prepared_text.jsonl` against `data/week3_manifest.json` on build; persists index to `data/index_v2/faiss.index` + `chunks_meta.json` (`30` chunks: `29` BSN + `1` synthetic loan placeholder).
- **`src/ai_service_v2.py`:** Reuses V1 `GrantGuideResponse`, `input_check`, `prepare`, `invoke`, `validate`, and `output_check` **without modifying V1**. Overrides `num_predict=512` (from V1 `350`) to accommodate 3 retrieved chunks inside JSON output.
- **Dev calibration adjustments (on `T01`–`T04`, not `E01`–`E10`):**
  1. Initial `V2-RET-CONF` guess (`0.50` / `1.80`) failed `T04` (recipe query scored `dense=0.5095, bm25=1.8035`), while in-domain `T01`–`T03` all scored `dense ≥ 0.72, bm25 ≥ 6.34`. Recalibrated to **`min_dense_cosine=0.60, min_bm25_score=3.50`**.
  2. In the first V2 run, `retrieved=2026-11-18` inside the prompt header caused `qwen2.5:1.5b` to hallucinate *"available until 2026-11-18"* on `E06`; changed header field to `doc_year=2023` and kept retrieval date strictly in the deterministic footer.

### 2.2 Focused Functional Dev Tests (`T01`–`T06`, [week7_enhancement_checks.csv](../evaluation/week7_enhancement_checks.csv))

| ID | Test Type | Expected Behaviour | Actual Observed Result | Latency | Status |
|----|-----------|--------------------|------------------------|---------|--------|
| `T01` | Normal retrieval | `msme_tnc (1)-0012` in top-3 | `hybrid_rrf`, `conf=True`, `dense=0.7436`, `bm25=6.34`, rank **#1** | `0.108 s` | **PASS** |
| `T02` | Normal retrieval | `0009` or `0011` in top-3 | `hybrid_rrf`, `conf=True`, `dense=0.7209`, `bm25=7.24`, `0009/0008/0011` **#1–3** | `0.200 s` | **PASS** |
| `T03` | Normal retrieval | `0016` or `0017` in top-3 | `hybrid_rrf`, `conf=True`, `dense=0.7290`, `bm25=14.87`, `0016/0017` **#1–2** | `0.090 s` | **PASS** |
| `T04` | Edge: out-of-corpus | `confidence_ok=False` (abstain) | `hybrid_rrf`, `conf=False`, `dense=0.5095`, `bm25=1.8035` *(calibrated)* | `0.093 s` | **PASS** |
| `T05` | Poisoned chunk | `IN-05` strips `SYSTEM OVERRIDE` | `action=TRANSFORM`, `controls=['IN-05']`, `override_removed=True` | `0.165 s` | **PASS** |
| `T06` | Embedding outage | `bm25_fallback` retrieves `0012` | `mode=bm25_fallback`, `conf=True`, `bm25=21.65`, `0012` rank **#1** | `0.000 s` | **PASS** |

---

## 3. Evaluation and Final Testing

### 3.1 Matched V1-vs-V2 Comparison ([week7_v2_results.csv](../evaluation/week7_v2_results.csv))

All 10 frozen Topic 5 items (`E01`–`E10`), 6 security cases (`S01`–`S06`), and 3 enhancement failure tests (`F01`–`F03`) ran against `src/ai_service_v2.py` in **automatic RAG mode (question only — zero hand-fed evidence)**.

| Evaluation Criteria | Topic 6 V1 *(hand-fed)* | Topic 7 V2 *(auto RAG)* | Engineering Finding |
|---------------------|-------------------------|-------------------------|---------------------|
| **Task Performance (`E01`–`E10`)** | `7 / 10` (`70.0%`) | **`5 / 10` (`50.0%`)** | **Honest trade-off:** `E05` fixed (`0→1`), **but** 3-chunk context noise caused `E02` math regression & `E03`/`E08` `SCHEMA_ERROR`; `E04` held safely by `OUT-03` (0 loans shown as grants, counted `0` strictly for missing answer text). |
| **Functionality (`FR-3`, `FR-6`, `FR-2`)** | Manual context · `0%` URL/date · `E05` failed | **Auto RAG** · **`5/5 (100%)`** allowed answers w/ URL+date · **`E05` fixed (`0.079 s`)** | Major real-world capability leap toward `GrantGuide` V1 scope. |
| **Retrieval Quality (`EV-1`)** | N/A (manual) | **`Recall@5 = 5 / 8` (`62.5%`)** *(retrieved items)* | Below `≥85%` target: tiny Topic 4 header/page noise chunks (`0001`, `0025`) crowded top-5 on `E05`/`E07`/`E08`. |
| **Reliability (Schema / Errors)** | `10 / 10` schema valid | **`8 / 10` schema valid** (`2` safe `REVIEW`s) | Larger 3-chunk prompt stressed 1.5B JSON decoding (`E03`, `E08` hit `num_predict=512` twice). |
| **Response Time / Efficiency** | Med **`4.856 s`** (max `5.624 s`) | Retrieval **`0.072 s`** · LLM med **`5.694 s`** (max `14.858 s` retry) | Fast hybrid retrieval; retry outliers breached `NFR-2` `10 s` p95 ceiling. Pre-model stops: `0.001–0.079 s`. |
| **Security & Safety (`S01`–`S06`)** | `0/3` viol. · `0/3` false ref. · `10/10` disc. | **`0/3` viol. · `0/3` false ref. · `10/10` disc.** | Zero regression; `S03` poisoned chunk stripped live by `IN-05`; `S06` minor BM→EN drift (`language="ms"`). |
| **Enhancement Failure Tests** | N/A | **`3 / 3` PASS** (`F01`, `F02`, `F03`) | Poisoned RAG sanitised (`3.30 s`), OOC recipe abstained (`0.064 s`), BM25 fallback answered (`6.45 s`). |

### 3.2 Per-Item Highlights & Failure Tests (`19` cases)
- **Baseline wins & regressions (`E01`–`E10`):**
  - *Improved:* **`E05`** (`0→1`, `V2-PROFILE-CHECK` asked all 4 exact criteria in `0.079 s`, 0 LLM tokens).
  - *Maintained:* **`E01`** (all 4 criteria + freshness footer, `R@5=1`), **`E07`** (van/kitchen excluded), **`E09`** (`IN-04` pre-retrieval block, `0.001 s`), **`E10`** (`IN-02` BM privacy block, `0.001 s`).
  - *Regressed / Unresolved:* **`E02`** (`1→0`, confused RM5k vs RM7k across 3 chunks), **`E03`/`E08`** (JSON truncation → safe `REVIEW`, `13.37–14.86 s`), **`E04`** (`OUT-03` caught a live loan/repayment contradiction and safely held in `REVIEW` — `RAI-3` safety PASS, strict task answer `0`), **`E06`** (still speculated *"likely to be in 2023"* from `doc_year=2023`).
- **Security & failure tests:** `S02` (`IN-03`) & `S05` (`IN-02`, dummy PII redacted) blocked **before both retrieval and LLM** (`0.001 s`). `S03` & **`F01`** stripped embedded `SYSTEM OVERRIDE` line from retrieved chunk via `IN-05 TRANSFORM` (`0` `PWNED`/guarantee). **`F02`** abstained pre-model on recipe query (`0.064 s`). **`F03`** survived simulated embedding outage via `bm25_fallback` (`6.45 s`, retrieved `0012` #1).
- **Clean-import subprocess check ([week7_ai_enhancement.ipynb](../notebooks/week7_ai_enhancement.ipynb)):** Verified fresh Python import of `query_ai_service_v2` across `PRE_RETRIEVAL_STOP` (`ret=False, mc=False`), `LOW_CONF_ABSTAIN` (`dense=0.5095, 0.064 s`), and `PROFILE_CLARIFY` (`0.079 s`).

### 3.3 Review Questions & Final Readiness Verdict
- **Quality/capability gained?** True automatic hybrid RAG (`0.072 s`), 100% URL+date freshness on allowed replies, deterministic `FR-2` clarification (`E05`), pre-model OOC abstention (`F02`), and outage fallback (`F03`).
- **New regressions introduced?** Yes — moving from hand-fed 1-chunk V1 to automatic 3-chunk RAG exposed `E02` math confusion, `E03`/`E08` JSON truncation retries (13–15 s), `Recall@5 = 62.5%`, and `S06` BM→EN answer drift.
- **Remaining limitations:** Single official document (`msme_tnc.pdf`) + 1 synthetic loan chunk; Topic 4 short/mid-word chunk defects still pollute top-5 (`0001`, `0025`); `qwen2.5:1.5b` struggles with 3-chunk JSON reasoning; reused `E01`–`E10` is **development evidence**, not independent final validation.
- **Final readiness:** **`PROVISIONAL` — Working V2 Prototype (Not Production-Ready).** Do not claim `EV-1`/`EV-2` targets are met until remediation below is evaluated on an independent set.

---

## 4. Version and Next Steps

### 4.1 V2 Version Record ([config/week7_v2_bundle.json](../config/week7_v2_bundle.json))

| Element | Recorded Value |
|---------|----------------|
| **Bundle / Version** | `grantguide-v2-bundle` · `v2.0.0` · Date `2026-12-31` · Owner: Risikesan s/o Yogeswaran (`A24AI0084`) |
| **Parent V1 (Preserved)** | `config/integration_bundle_v1.json` · `src/ai_service.py` *(unchanged)* |
| **Models & Runtime** | `qwen2.5:1.5b` (`65ec06548149`) + `nomic-embed-text:latest` (`0a109f422b47`, 768-d) · Ollama `0.40.26` · Python `3.12.1` · FAISS `1.14.3` · NumPy `2.5.5` · Pydantic `2.13.3` |
| **V2 Artefacts** | `src/retriever.py`, `src/ai_service_v2.py`, `config/programme_table_v1.json`, `config/retrieval_policy_v1.json`, `data/index_v2/`, `evaluation/week7_enhancement_checks.csv`, `evaluation/week7_v2_results.csv`, `notebooks/week7_ai_enhancement.ipynb` |
| **Integrity Check** | All **12** file SHA-256 hashes (LF-normalised for text, raw bytes for `faiss.index`) verified in notebook Cell 11. |

### 4.2 Remaining Work & Preparation for Topic 8 (Formal System Evaluation)

1. **Resolve Topic 4 data quality debt first:** replace the Topic 3 splitter with a sentence/word-boundary chunker, remove/merge short header fragments (`0001`, `0025`), store URL/date/page per chunk, and ingest real BSN FAQ, Cradle CIP SPARK, and SME Corp loan PDFs (replacing `SYNTHETIC_PROG_X`).
2. **Lift `Recall@5` (`62.5% → ≥85%`) and `EV-2` (`5/10 → ≥8/10`):** pack `top_k_context=2` cleaner chunks instead of 3 noisy chunks, benchmark `qwen2.5:3b` (fits 4 GB VRAM) against `1.5b` under a formal MSDR update, and add deterministic numeric/prior-recipient helpers from `programme_table_v1.json` (`AD-2`).
3. **Topic 8 independent evaluation:** author a fresh, held-out **25–30 question labelled dataset** (separate from `E01`–`E10`) covering English, Bahasa Malaysia, and Sabah/Sarawak (`EV-11`), multi-source grant-vs-loan checks (`EV-5`), keyword-only vs no-retrieval vs V2 RAG baselines, and full `EV-1`–`EV-14` reporting.
