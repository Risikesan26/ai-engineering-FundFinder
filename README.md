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

_This README is updated weekly as the project progresses._
