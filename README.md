# GrantGuide: An AI Assistant for Malaysian Grants and Startup Funding

GrantGuide is a retrieval-augmented generation (RAG) assistant that helps Malaysian SMEs and student entrepreneurs find public grants and startup funding. Users describe their business in plain language, and GrantGuide returns matching programmes with eligibility details, programme type (grant or loan), and citations to official sources.

> Information only. Not financial advice. Always verify with the funding agency.

Full details: [docs/week1_project_scope.md](docs/week1_project_scope.md)

## Problem Statement

Malaysian funding programmes are spread across agency websites, PDFs, and news releases, each describing eligibility differently (turnover, headcount, ownership, MSME status). Founders must work out for themselves which programmes fit, and they often mistake loans for grants. Keyword search and fixed filters cannot match a free-text business description to eligibility rules written in varied wording, so an AI approach that retrieves and explains the relevant passages is appropriate.

## Evidence of the Problem

1. An ACCCIM survey of 682 SMEs found that 67% did not understand how to tap into government soft loans, grants, and tax incentives. ([Malaysiakini](https://www.malaysiakini.com/news/66006)) *Note: undated and likely old, so a recent source will be added.*
2. A 2026 analysis found that SME Corp's RMK-13 funding is financing, not grants, and that a rebate of up to 30% must be applied for separately through MyBPI. ([Newswav](https://newswav.com/article/sme-corp-rmk-13-funding-2026-rm117m-is-a-loan-not-a-grant-A2608_7glkUm))

## Initial Related Work

| Solution | Source | Key limitation |
|----------|--------|----------------|
| SME Corp MyBPI portal | https://smecorp.gov.my | Organised by programme. No personalised matching or natural-language Q&A. |
| Singapore GoBusiness grant finder | https://www.gobusiness.gov.sg | Fixed questionnaires, no free-text input or citations, Singapore only. |
| UK Business finance support finder | https://www.gov.uk/business-finance-support | Filter-based, with no explanation of why a scheme matches. Not Malaysian. |

## Engineering Gap / Limitation

No existing tool answers free-text eligibility questions for Malaysian programmes while citing source passages and flagging uncertainty. The challenges are heterogeneous documents (HTML and PDF), fast-changing programmes (staleness), LLM hallucination of amounts and deadlines, and distinguishing grants from loans.

## Project Objectives

- **O1:** To build a RAG pipeline over at least 3 official Malaysian funding sources that answers eligibility questions with passage-level citations.
- **O2:** To extract key programme attributes (type, amount, eligibility, deadline) so grants and loans are clearly distinguished.
- **O3:** To evaluate the system on a labelled set of 25-30 questions for answer correctness, citation accuracy, and abstention behaviour.

## Target Users

- Student entrepreneurs and early-stage founders
- Owners of micro, small, and medium enterprises
- University incubator and entrepreneurship office staff

## Proposed Data Sources

| Source | URL |
|--------|-----|
| SME Corp Malaysia (programmes, financing, PDFs) | https://smecorp.gov.my |
| MDEC (digital economy and startup programmes) | https://mdec.my |
| Cradle Fund (startup funding) | https://www.cradle.com.my |
| BSN MSME Digital Grant MADANI (Terms and Conditions, FAQ) | https://www.bsn.com.my/cms/upload/pdf/business/msme_tnc.pdf |

## Weekly Progress

| Week | Completed | Evidence | Next steps |
|------|-----------|----------|------------|
| 1 | Chose topic, drafted project scope, created repo and README | [docs/week1_project_scope.md](docs/week1_project_scope.md) | Verify source URLs, find a recent (2022+) evidence source |
| 2 | Defined requirements, evaluation criteria, V1 architecture, and design decisions | [Requirements](docs/week2_requirements.md), [Evaluation criteria](docs/week2_evaluation_criteria.md), [Architecture diagram](docs/week2_architecture_v1.png), [Decisions](docs/week2_architecture_decisions.md) | Select data sources and build the V1 data pipeline |
| 3 | Built and ran the V1 data pipeline (PDF ingestion, inspection, paragraph-aware chunking, validation, lineage manifest) on the BSN MSME Digital Grant document | [Notebook](notebooks/week3_pipeline.ipynb), [Data inventory](docs/week3_data_inventory.md), [Pipeline diagram](docs/week3_pipeline_diagram.png), [Pipeline decisions](docs/week3_pipeline_decisions.md), [Prepared data](data/processed/prepared_text.jsonl), [Manifest](data/week3_manifest.json), [Pipeline output](data/pipeline_v1/documents/) | Data quality audit (Topic 4); add source URL and date to each chunk; add more sources |
| 4 | Completed data quality & bias audit on the 29 V1 chunks (Proposal Sections 5.5–5.8 & Appendix B). Quality gate: **`GO WITH CONDITIONS`** (0 traceability failures, 0 duplicates, 0 email/phone strings; 2 short chunks < 80 chars, 9/15 mid-word splits, missing per-chunk URL/date/page, single document). | Project Proposal PDF *(standalone `docs/week4_data_quality_report.md` pending separate upload)* | Fix chunker, add URL/date/page metadata, add loan & non-digital grant sources |
| 5 | Selected baseline generator strategy via 7-axis comparison, hard filters, and a controlled 10-item local mini evaluation on 2 eligible open-weight models (`qwen2.5:1.5b`, `llama3.2:3b`; `gpt-4o-mini-2024-07-18` excluded by `H1`/`H3`). **Decision: PROVISIONAL** — `qwen2.5:1.5b` (6/10, median 3.574 s, 100% VRAM, Apache-2.0) vs `llama3.2:3b` (5/10, median 6.317 s, `"MyDebunker"` hallucination). Both passed `RAI-3` grant-vs-loan & latency, but neither met the `>= 8/10` threshold in zero-shot prompting (**HOLD** on user-facing release). | [MSDR (Markdown)](docs/week5_model_selection_decision_record.md), [MSDR (PDF)](docs/week5_model_selection_decision_record.pdf), [Eval spec](evaluation/week5_private_eval.json), [Results CSV](evaluation/week5_evaluation_results.csv), [Notebook](notebooks/week5_model_selection.ipynb) | Topic 6 prompt/guardrail/structured-output hardening; BM language-match check; Topic 3/4 chunker & corpus remediation; Topic 7 hybrid RAG |
| 6 | Integrated `qwen2.5:1.5b` into reusable 5-stage `src/ai_service.py` with versioned prompts (`v1_basic`, `v2_explicit`, `v3_decomposed`), Pydantic v2 structured output (`schema-v1`), `guardrails-v2`, and 6 security tests. **Promoted: `v2_explicit` + `guardrails-v2`** — integrated baseline **`7/10` (70.0%)** (+10 pp vs Topic 5, +20 pp vs Part A), `10/10` schema valid, `10/10` disclaimers, `0/3` security violations, `0/3` false refusals. **Status: PROVISIONAL** (`E03`/`E05`/`E06` residual model gaps). | [Service](src/ai_service.py), [Report (MD)](docs/week6_integration_report.md), [Report (PDF)](docs/week6_integration_report.pdf), [Bundle](config/integration_bundle_v1.json), [Part A CSV](evaluation/week6_prompt_context_comparison.csv), [Security CSV](evaluation/week6_security_tests.csv), [Integration CSV](evaluation/week6_integration_results.csv), [Notebook](notebooks/week6_ai_integration.ipynb) | Topic 3/4 chunker & multi-source corpus remediation; Topic 7 hybrid RAG + indirect-injection re-test; Topic 8 fresh 25–30 item evaluation |
| 7 | Built **V2 Hybrid RAG prototype** (`FAISS IndexFlatIP` + BM25 RRF via `nomic-embed-text:latest` + `AD-2` structured programme table + `FR-2` profile check + `FR-6` URL/date freshness footer), preserving V1 unchanged. Dev tests `6/6`, failure tests `3/3` (`F01`–`F03`), security `0/3` violations & `0/3` false refusals, freshness `5/5 (100%)`, retrieval median `0.072 s`. **Honest V1→V2 trade-off:** auto-RAG `Recall@5 = 5/8 (62.5%)` and baseline `5/10` (vs `7/10` hand-fed V1; `E05` improved `0→1`, `E02`/`E03`/`E08` regressed due to 3-chunk noise & header chunks `0001`/`0025`). **Status: PROVISIONAL**. | [Retriever](src/retriever.py), [Service V2](src/ai_service_v2.py), [V2 Bundle](config/week7_v2_bundle.json), [Dev CSV](evaluation/week7_enhancement_checks.csv), [V1-V2 CSV](evaluation/week7_v2_results.csv), [Report (MD)](docs/week7_v2_report.md), [Report (PDF)](docs/week7_v2_report.pdf), [Notebook](notebooks/week7_ai_enhancement.ipynb) | Fix Topic 4 chunker (remove `0001`/`0025` noise chunks), add real loan & FAQ/Cradle sources, pack `top_k=2`, run Topic 8 fresh 25–30 item eval |

## Topic 6 — AI integration

- **Model / configuration:** `qwen2.5:1.5b` (`Q4_K_M`, digest `65ec06548149`) + promoted `v2_explicit` (`prompts/v2_explicit.txt`) + `guardrails-v2` (`config/guardrail_policy_v1.json`)
- **Service:** [src/ai_service.py](src/ai_service.py) (`query_ai_service`, `integrated_service`, `run_service`) · Version bundle: [config/integration_bundle_v1.json](config/integration_bundle_v1.json)
- **Report:** [Integration report (Markdown)](docs/week6_integration_report.md) · [Integration report (PDF)](docs/week6_integration_report.pdf)
- **Evidence:** [Part A comparison](evaluation/week6_prompt_context_comparison.csv) · [Security tests](evaluation/week6_security_tests.csv) · [Integrated 16-case results](evaluation/week6_integration_results.csv) · [Notebook](notebooks/week6_ai_integration.ipynb)
- **Status / limitations:** **`PROVISIONAL`** — 7/10 integrated baseline (target >= 8/10), 10/10 schema valid, 10/10 disclaimers, 0/3 attack violations, 0/3 false refusals, 0/6 leakage. Residual model gaps on `E03` (prior-recipient hedging), `E05` (missing-field assumption), `E06` (deadline speculation), and `status` enum bias; Topic 5 eval set reused as development evidence only.
- **Hand-off to V2:** Preserved unchanged as V1 baseline; Topic 7 builds hybrid RAG + structured programme table on top of `query_ai_service(..., external_context=...)` (see Topic 7 below).

## Topic 7 — V2 AI enhancement

- **Architecture / models:** Hybrid RAG (`FAISS IndexFlatIP` + `nomic-embed-text:latest` 768-d dense + BM25 lexical via RRF) + `AD-2` structured programme table (`config/programme_table_v1.json`) + `FR-2` profile clarification + `FR-6` URL/date freshness footer, reusing V1 [src/ai_service.py](src/ai_service.py) (`qwen2.5:1.5b` + `v2_explicit` + `guardrails-v2`) unchanged.
- **Service & bundle:** [src/retriever.py](src/retriever.py) · [src/ai_service_v2.py](src/ai_service_v2.py) · [config/retrieval_policy_v1.json](config/retrieval_policy_v1.json) · [config/programme_table_v1.json](config/programme_table_v1.json) · [config/week7_v2_bundle.json](config/week7_v2_bundle.json)
- **Report:** [V2 Enhancement report (Markdown)](docs/week7_v2_report.md) · [V2 Enhancement report (PDF)](docs/week7_v2_report.pdf)
- **Evidence:** [Dev checks (6/6)](evaluation/week7_enhancement_checks.csv) · [V1 vs V2 results (19 cases)](evaluation/week7_v2_results.csv) · [Notebook](notebooks/week7_ai_enhancement.ipynb)
- **Status / limitations:** **`PROVISIONAL`** — Dev tests `6/6`, failure tests `3/3` (`F01`–`F03`), security `0/3` attack violations & `0/3` false refusals, freshness footer `5/5 (100%)`, retrieval median `0.072 s`, `E05` fixed (`0→1` in `0.079 s`). Honest V1→V2 trade-off: auto-RAG `Recall@5 = 5/8 (62.5%)` and baseline `5/10` (vs `7/10` hand-fed V1) due to Week 3 header noise chunks (`0001`/`0025`) and 3-chunk context stress on `1.5B` (`E02`/`E03`/`E08`); `OUT-03` safely caught `E04` contradiction in `REVIEW`.
- **Next milestone:** Fix Topic 4 chunker (remove `0001`/`0025` noise chunks), add real loan & FAQ/Cradle sources, pack `top_k=2`, and run Topic 8 independent 25–30 item evaluation.

_This README is updated weekly as the project progresses._
