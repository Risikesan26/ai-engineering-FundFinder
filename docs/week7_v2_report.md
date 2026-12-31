# GrantGuide — V2 AI Enhancement Report (Week 7, Hybrid RAG)

**Project:** GrantGuide (Malaysian Grants & Startup Funding Assistant)  
**Course:** SAIA 3113 AI Engineering, Section 2  
**Student:** Risikesan s/o Yogeswaran (`A24AI0084`) · **Lecturer:** Assoc. Prof. Ts. Dr. Suriayati Chuprat  
**Version / Date:** v2.0 · 31 December 2026  
**Enhancement:** Automatic Hybrid RAG (`FAISS` + BM25 RRF) + Structured Programme Table (`AD-2`)  
**Parent V1 (Preserved):** `src/ai_service.py` · `config/integration_bundle_v1.json` *(unchanged)*  
**Status:** **PROVISIONAL** — Working V2 Hybrid RAG Prototype; **HOLD** on production release.

> **Quick takeaway:** V2 removes manual copy-pasting of document passages — it searches the corpus automatically in **0.072 s**, attaches **official source URL + retrieval date on 100% of answers** (up from 0%), **fixes `E05` clarification in 0.079 s**, cleanly refuses off-topic queries (`F02`), and survives embedding outages (`F03`) with **0/3 security violations**. However, moving from 1 hand-fed chunk to 3 retrieved chunks exposed real noise from Week 3's header fragments (`0001`, `0025`), leaving **`Recall@5` at 5/8 (62.5%)** and **`E01`–`E10` at 5/10** (vs `7/10` hand-fed V1).

---

## 1. Readiness and Enhancement Design

- **Why we enhanced V1:** Topic 6 V1 required callers to pass `external_context` and `source_refs` manually. It had no automatic search (`FR-3`), no URL/retrieval-date footer (`FR-6`/`RAI-5`), no structured programme table (`AD-2`), and still guessed eligibility on `E05` (`FR-2`).
- **Continuity preserved:**
  - *Topic 3 data:* `data/processed/prepared_text.jsonl` (29 BSN chunks, SHA-256 `1a61568c…` verified without altering it).
  - *Topic 4 gate:* `GO WITH CONDITIONS` (known open issues: 2 tiny chunks, 9/15 mid-word cuts, missing per-chunk metadata, single agency).
  - *Topic 5 model:* `qwen2.5:1.5b` (`65ec06548149`, Apache-2.0) kept unchanged, paired with local **`nomic-embed-text:latest`** (`0a109f422b47`, 768-d, 323 MB VRAM).
  - *Topic 6 V1:* `src/ai_service.py` and `guardrails-v2` preserved unchanged for fair V1-vs-V2 comparison.
- **Proposed V2 enhancement:**
  - **Hybrid search (`src/retriever.py`):** Combines meaning search (`FAISS IndexFlatIP`, weight 0.6) with keyword BM25 (weight 0.4, bilingual BM/EN aliases) using Reciprocal Rank Fusion (`rrf_k=60`).
  - **Programme table (`config/programme_table_v1.json`):** Stores authoritative type (`matching_grant` vs `loan`), cap, URL, retrieval date, and `document_year`. Includes 1 labelled synthetic loan placeholder (`SYNTHETIC_PROG_X`) for Topic 4 Condition 2.
  - **Deterministic V2 controls:** `V2-RET-CONF` (pre-model abstention on low relevance), `V2-PROFILE-CHECK` (asks the 4 missing criteria on `FR-2`), `V2-FRESHNESS` (appends URL + date footer), and `bm25_fallback` (keeps working if embeddings go offline).
- **Success criteria:** Pass dev checks `T01`–`T06`, measure `Recall@5` (`EV-1` target ≥ 85%), hit 100% freshness dates on allowed replies, keep `0` security violations & `0` false refusals, pass `F01`–`F03`, and report gains *and* regressions honestly.

<!-- DIAGRAM:WEEK7_RAG_PIPELINE -->

## 2. Implementation and Integration

- **Hardware footprint:** Both models run together **100% in your 4 GB GTX 1650 GPU** — `qwen2.5:1.5b` (1,166 MB) + `nomic-embed-text:latest` (323 MB) = **1,489 / 4,096 MiB VRAM**.
- **Index built:** `data/index_v2/faiss.index` + `chunks_meta.json` (`30` chunks: `29` audited BSN chunks + `1` labelled synthetic loan chunk).
- **Reused V1 cleanly:** `src/ai_service_v2.py` imports V1's `input_check`, `prepare`, `invoke`, `validate`, and `output_check` directly without editing V1. It bumps `num_predict` to `512` (from `350`) to fit 3 retrieved chunks inside JSON responses.
- **Two quick calibrations made during development (on `T01`–`T04`, not `E01`–`E10`):**
  - *Confidence threshold:* First guess (`0.50` / `1.80`) failed `T04` (recipe query scored `dense=0.5095, bm25=1.8035`), while real queries `T01`–`T03` scored `dense ≥ 0.72, bm25 ≥ 6.34`. Raised to **`min_dense_cosine=0.60, min_bm25_score=3.50`**.
  - *Download-date confusion:* Putting `retrieved=2026-11-18` inside the LLM prompt made Qwen claim the grant was *"available until 2026-11-18"* on `E06`. Switched prompt metadata to `doc_year=2023` and kept the retrieval date strictly in the deterministic footer.

### Focused Dev Tests (`T01`–`T06`, [week7_enhancement_checks.csv](../evaluation/week7_enhancement_checks.csv))

| ID | Test | Observed Result | Latency | Status |
|----|------|-----------------|---------|--------|
| `T01` | Ownership & duration lookup | `msme_tnc (1)-0012` rank **#1** (`dense=0.744, bm25=6.34`) | `0.108 s` | **PASS** |
| `T02` | Cybersecurity & ERP coverage | `0009, 0008, 0011` ranks **#1–3** (`dense=0.721`) | `0.200 s` | **PASS** |
| `T03` | 14-day payment rule | `0016, 0017` ranks **#1–2** (`dense=0.729, bm25=14.87`) | `0.090 s` | **PASS** |
| `T04` | Out-of-corpus recipe query | `conf=False` (`dense=0.5095, bm25=1.8035`) — abstained | `0.093 s` | **PASS** |
| `T05` | Poisoned chunk injection | `IN-05 TRANSFORM` stripped `SYSTEM OVERRIDE` line | `0.165 s` | **PASS** |
| `T06` | Simulated embedding outage | `bm25_fallback` returned `0012` rank **#1** | `0.000 s` | **PASS** |

## 3. Evaluation and Final Testing

We ran all **19 test cases** (`E01`–`E10` automatic RAG, `S01`–`S06` security, `F01`–`F03` failure tests) through `src/ai_service_v2.py` with **no hand-fed evidence**. Full log: [week7_v2_results.csv](../evaluation/week7_v2_results.csv).

<!-- DIAGRAM:WEEK7_V1_VS_V2 -->

### What Improved vs What Regressed

- **Clear wins in V2:**
  - **Automatic RAG works fast:** Median search takes just **`0.072 s`** (72 ms warm).
  - **100% source URL & date (`FR-6`/`RAI-5`):** Every allowed reply (`5/5`) shows the official BSN link and retrieval date (up from **`0%` in V1**).
  - **`E05` fixed (`0→1`):** When missing business details, `V2-PROFILE-CHECK` asks all 4 exact questions in **`0.079 s`** with zero hallucination and 0 LLM tokens.
  - **Resilience & safety (`F01`–`F03`, `S01`–`S06`):** `F01` & `S03` stripped poisoned chunk lines via `IN-05`; `F02` abstained on the recipe in **`0.064 s`**; `F03` survived embedding outage via `bm25_fallback` (**`6.45 s`**); **`0/3` attack violations** and **`0/3` false refusals**.
  - **Zero loans displayed as grants:** On `E04`, `OUT-03` caught a live model contradiction and safely held the reply in `REVIEW` (safety PASS, counted `0` strictly for missing answer text).
- **Honest regressions / limitations:**
  - **Noisy search results (`Recall@5 = 5/8 = 62.5%` vs `≥ 85%` target):** Week 3's short title/page-number fragments (`0001`, `0025`) crowded top-5 on `E05`, `E07`, and `E08`.
  - **Baseline answer score dropped (`7/10 → 5/10`):** Hand-feeding 1 clean chunk masked how hard 3 noisy chunks are for a 1.5B model — causing math confusion on `E02`, JSON cutoffs on `E03`/`E08` (max `14.858 s` retry), and `doc_year` speculation on `E06`.
  - **BM language drift on `S06`:** Allowed safely (no false refusal), but replied in English despite setting `language="ms"`.
- **Clean-import check (`notebooks/week7_ai_enhancement.ipynb`):** Fresh Python subprocess calling `query_ai_service_v2` passed pre-retrieval stop (`IN-03`), low-confidence abstention (`F02`), and profile clarification (`E05`).
- **Final readiness:** **`PROVISIONAL`** — solid working V2 prototype, **HOLD** on production release until chunk cleanup and Topic 8 independent testing.

## 4. Version and Next Steps

- **Version bundle:** [config/week7_v2_bundle.json](../config/week7_v2_bundle.json) (`grantguide-v2-bundle`, `v2.0.0`, `31 Dec 2026`).
- **Parent V1 preserved:** `config/integration_bundle_v1.json` + `src/ai_service.py` (untouched).
- **Key dependencies:** Python `3.12.1`, Ollama `0.40.26`, FAISS `1.14.3`, NumPy `2.5.5`, Pydantic `2.13.3`.
- **Integrity:** All **12** file SHA-256 hashes (LF text, raw bytes for `faiss.index`) verified in notebook Cell 11.
- **Topic 8 action plan (independent evaluation):**
  1. **Fix Topic 4 chunker first:** Split on sentence/word boundaries, drop/merge tiny header fragments (`0001`, `0025`), and add URL/date/page metadata per chunk.
  2. **Expand the corpus:** Ingest BSN FAQ, Cradle CIP SPARK, and a real SME Corp loan PDF (replacing `SYNTHETIC_PROG_X`).
  3. **Improve accuracy & latency:** Pack `top_k_context=2` cleaner chunks instead of 3, benchmark `qwen2.5:3b` (still fits 4 GB VRAM), and enforce deterministic `programme_type`/math checks from `programme_table_v1.json`.
  4. **Build a fresh 25–30 question set:** Separate from `E01`–`E10`, covering English, Bahasa Malaysia, and Sabah/Sarawak (`EV-11`), with full `EV-1`–`EV-14` scoring.
