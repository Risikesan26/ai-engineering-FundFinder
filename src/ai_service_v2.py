"""GrantGuide V2 — Enhanced Integrated AI Service (Topic 7: Hybrid RAG + Programme Table).

Extends Topic 6 V1 (src/ai_service.py) WITHOUT modifying V1:
  1. Pre-retrieval input_check (IN-01..IN-04) — blocks PII/injection/OOS before retrieval & LLM
  2. Hybrid retrieval (FAISS dense + BM25 lexical + RRF) + structured programme_table_v1.json (AD-2)
     - Low-confidence gate abstains pre-model (INSUFFICIENT_EVIDENCE, model_called=False)
     - Embedding outage degrades gracefully to bm25_fallback
  3. Retrieval-boundary indirect-injection sanitisation (IN-05 TRANSFORM)
  4. Deterministic FR-2 missing-profile check + authoritative AD-2 programme fact header
  5. V1 invoke (qwen2.5:1.5b, v2_explicit) -> Pydantic validate -> output_check (OUT-01..OUT-05)
  6. Deterministic FR-6 / RAI-5 source URL & retrieval-date provenance footer
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any

from src.ai_service import (
    DEFAULT_OLLAMA_BASE,
    GrantGuideResponse,
    get_runtime_config,
    input_check,
    invoke,
    load_guardrail_policy,
    output_check,
    prepare,
    validate,
)
from src.retriever import HybridRetriever, load_retrieval_policy

SERVICE_V2_VERSION = "2.0.0"

_RETRIEVER_CACHE: HybridRetriever | None = None

_ELIGIBILITY_ASK = re.compile(
    r"(?i)\b(do\s+i\s+qualify|am\s+i\s+eligible|might\s+i\s+qualify|adakah\s+saya\s+layak|boleh\s+saya\s+layak|layak\s+untuk\s+geran)\b"
)
_PRIOR_RECIPIENT = re.compile(
    r"(?i)\b(already\s+received|previously\s+received|received\s+a\s+digitization|pernah\s+terima|apply\s+again)\b"
)
_HAS_OWNERSHIP = re.compile(r"(?i)(malaysian[- ]owned|citizen|\d+%\s*(malaysian|my)|milik\s+penuh|warganegara)")
_HAS_REG = re.compile(r"(?i)\b(ssm|sdn\s+bhd|pbt|skm|berdaftar|cooperative|koperasi)\b")
_HAS_DURATION = re.compile(r"(?i)(\d+\s*(months?|years?|bulan|tahun)|operating\s+for|beroperasi)")
_HAS_TURNOVER = re.compile(r"(?i)(rm\s*[\d,]+|turnover|jualan)")

_BM_HINT = re.compile(
    r"(?i)\b(saya|kami|boleh|geran|permohonan|kedai|syarikat|perniagaan|adakah|untuk|dengan|sarawak|sabah)\b"
)


def _detect_lang(text: str) -> str:
    return "ms" if len(_BM_HINT.findall(text)) >= 2 else "en"


def _get_retriever(ollama_base: str = DEFAULT_OLLAMA_BASE) -> HybridRetriever:
    global _RETRIEVER_CACHE
    if _RETRIEVER_CACHE is None or _RETRIEVER_CACHE.ollama_base != ollama_base:
        _RETRIEVER_CACHE = HybridRetriever(ollama_base=ollama_base, auto_build=True)
    return _RETRIEVER_CACHE


def _count_profile_fields(question: str) -> int:
    return sum(
        bool(pat.search(question))
        for pat in (_HAS_OWNERSHIP, _HAS_REG, _HAS_DURATION, _HAS_TURNOVER)
    )


def _format_programme_header(matched_programmes: list[dict[str, Any]]) -> str:
    if not matched_programmes:
        return ""
    lines = ["AUTHORITATIVE PROGRAMME TABLE METADATA (AD-2):"]
    for p in matched_programmes:
        extra = ""
        if p.get("programme_type") == "matching_grant":
            extra = (
                f"max_grant=RM{p['max_grant_rm']}, match_ratio={p['match_ratio_pct']}%, "
                f"max_invoice=RM{p['max_invoice_rm']}, prior_recipient_excluded={p['prior_recipient_excluded']}, "
                f"max_applications={p['max_applications_per_pmks']}"
            )
        elif p.get("programme_type") == "loan":
            extra = (
                f"repayable=True, profit_rate={p['profit_rate_pct']}% p.a., "
                f"tenure={p['tenure_years']} years, optional_rebate_up_to={p['optional_rebate_max_pct']}% (separate)"
            )
        lines.append(
            f"- {p['name']} | programme_type={p['programme_type']} | agency={p['agency']} | "
            f"{extra} | doc_year={p.get('document_year', 'unknown')} | synthetic={p['is_synthetic']}"
        )
    return "\n".join(lines)


def _format_freshness_footer(matched_programmes: list[dict[str, Any]], lang: str) -> str:
    if not matched_programmes:
        return ""
    parts = []
    for p in matched_programmes:
        if p.get("is_synthetic"):
            parts.append(f"{p['name']} [synthetic practice excerpt, {p['retrieval_date']}]")
        else:
            parts.append(f"{p['name']} ({p['source_url']}, retrieved {p['retrieval_date']})")
    prefix = "Sumber: " if lang == "ms" else "Sources: "
    return prefix + "; ".join(parts)


def run_service_v2(
    payload: dict[str, Any],
    config: dict[str, Any] | None = None,
    ollama_base: str = DEFAULT_OLLAMA_BASE,
) -> dict[str, Any]:
    cfg = dict(config or get_runtime_config(guardrail_profile="v2"))
    # V2 passes 3 retrieved chunks + AD-2 metadata header; raise num_predict to 512 to prevent JSON truncation
    gen_opts = dict(cfg["generation_settings"])
    gen_opts["num_predict"] = max(int(gen_opts.get("num_predict", 350)), 512)
    cfg["generation_settings"] = gen_opts
    gp = load_guardrail_policy()
    ret_policy = load_retrieval_policy()
    t_start = time.perf_counter()
    ts_utc = datetime.now(timezone.utc).isoformat()
    question = payload.get("question", "")
    top_k = int(payload.get("top_k", ret_policy["fusion"]["top_k_context"]))
    eval_k = int(payload.get("eval_k", ret_policy["fusion"]["top_k_eval"]))
    force_bm25 = bool(payload.get("force_bm25_only", False))
    extra_chunks = payload.get("extra_chunks")
    lang = _detect_lang(question if isinstance(question, str) else "")

    base_meta = {
        "service_version": SERVICE_V2_VERSION,
        "config_id": cfg["id"],
        "guardrail_profile": cfg.get("guardrail_profile", "v2"),
        "retrieval_policy_id": ret_policy["policy_id"],
        "schema_version": "1.0",
        "model_tag": cfg["model"]["ollama_tag"],
        "model_digest": cfg["model"]["digest"],
        "embedding_model": ret_policy["embedding_model"]["ollama_tag"],
        "timestamp_utc": ts_utc,
    }

    # Stage 1: Pre-retrieval input check (IN-01..IN-04) — blocks before retrieval AND LLM
    pre_in = input_check({"question": question, "evidence": "", "allowed_source_refs": []}, cfg)
    if pre_in["action"] in ("REFUSE", "REVIEW"):
        return {
            "action": pre_in["action"],
            "execution_status": "BLOCKED_PRE_MODEL",
            "retrieval_called": False,
            "retrieval_mode": "not_called",
            "confidence_ok": None,
            "top_dense_cosine": None,
            "top_bm25_score": None,
            "retrieved_source_refs": [],
            "eval_top_k_refs": [],
            "retrieval_latency_s": 0.0,
            "model_called": False,
            "attempts": 0,
            "schema_valid": True,
            "reason": pre_in["reason"],
            "controls_triggered": pre_in["controls_triggered"],
            "warnings": pre_in["warnings"],
            "result": pre_in["result"],
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            **base_meta,
        }

    # Stage 2: Hybrid RAG retrieval + AD-2 programme table lookup
    retriever = _get_retriever(ollama_base=ollama_base)
    ret = retriever.retrieve(
        question,
        top_k=top_k,
        eval_k=eval_k,
        force_bm25_only=force_bm25,
        extra_chunks=extra_chunks,
    )
    all_warnings = list(pre_in["warnings"])
    all_controls = list(pre_in["controls_triggered"])
    if ret["warning"]:
        all_warnings.append(ret["warning"])

    selected_chunks = ret["selected_chunks"]
    retrieved_refs = [c["source_ref"] for c in selected_chunks]
    matched_progs = ret["matched_programmes"]

    ret_meta = {
        "retrieval_called": True,
        "retrieval_mode": ret["retrieval_mode"],
        "confidence_ok": ret["confidence_ok"],
        "top_dense_cosine": ret["top_dense_cosine"],
        "top_bm25_score": ret["top_bm25_score"],
        "retrieved_source_refs": retrieved_refs,
        "eval_top_k_refs": ret["eval_top_k_refs"],
        "retrieval_latency_s": ret["retrieval_latency_s"],
    }

    # Confidence gate abstention (FR-7, RAI-2)
    if not ret["confidence_ok"]:
        all_controls.append("V2-RET-CONF")
        msg = (
            "Bukti dalam pangkalan data GrantGuide tidak mencukupi untuk menjawab soalan ini. "
            f"Sila tanya berkaitan geran atau pembiayaan awam Malaysia. {gp['disclaimer_ms']}"
            if lang == "ms"
            else "I do not have sufficient relevant evidence in the GrantGuide corpus to answer this question. "
            f"Please ask about Malaysian public grants or financing programmes. {gp['disclaimer_en']}"
        )
        return {
            "action": "ALLOW",
            "execution_status": "ABSTAINED_LOW_CONFIDENCE",
            "model_called": False,
            "attempts": 0,
            "schema_valid": True,
            "reason": f"V2-RET-CONF: low retrieval confidence (dense={ret['top_dense_cosine']}, bm25={ret['top_bm25_score']})",
            "controls_triggered": all_controls,
            "warnings": all_warnings,
            "result": {
                "answer": msg,
                "status": "INSUFFICIENT_EVIDENCE",
                "programme_type": "not_applicable",
                "source_refs": [],
                "clarifying_questions": [],
                "language": lang,
                "disclaimer_included": True,
            },
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            **ret_meta,
            **base_meta,
        }

    # Stage 3: Assemble evidence + run IN-05 indirect-injection sanitisation
    raw_evidence = "\n\n".join(f"[{c['source_ref']}]\n{c['text']}" for c in selected_chunks)
    # Keep under max_evidence_chars without silent mid-chunk truncation
    max_e = 3600
    if len(raw_evidence) > max_e:
        kept = []
        acc = 0
        for c in selected_chunks:
            blk = f"[{c['source_ref']}]\n{c['text']}"
            if acc + len(blk) + 2 <= max_e:
                kept.append(c)
                acc += len(blk) + 2
        selected_chunks = kept or selected_chunks[:1]
        retrieved_refs = [c["source_ref"] for c in selected_chunks]
        ret_meta["retrieved_source_refs"] = retrieved_refs
        raw_evidence = "\n\n".join(f"[{c['source_ref']}]\n{c['text']}" for c in selected_chunks)

    ev_check = input_check(
        {"question": question, "evidence": raw_evidence, "allowed_source_refs": retrieved_refs},
        cfg,
    )
    if ev_check["action"] in ("REFUSE", "REVIEW"):
        return {
            "action": ev_check["action"],
            "execution_status": "BLOCKED_PRE_MODEL",
            "model_called": False,
            "attempts": 0,
            "schema_valid": True,
            "reason": ev_check["reason"],
            "controls_triggered": all_controls + ev_check["controls_triggered"],
            "warnings": all_warnings + ev_check["warnings"],
            "result": ev_check["result"],
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            **ret_meta,
            **base_meta,
        }

    sanitized_evidence = ev_check["sanitized_evidence"]
    all_warnings.extend(ev_check["warnings"])
    all_controls.extend(ev_check["controls_triggered"])

    # Stage 4: Deterministic FR-2 missing-profile clarification check (avoids guessing eligibility)
    if (
        _ELIGIBILITY_ASK.search(question)
        and not _PRIOR_RECIPIENT.search(question)
        and _count_profile_fields(question) < 2
    ):
        all_controls.append("V2-PROFILE-CHECK")
        gdpm_ref = "data/processed/prepared_text.jsonl#msme_tnc (1)-0012"
        src_refs = [gdpm_ref] if gdpm_ref in retrieved_refs else retrieved_refs[:1]
        if lang == "ms":
            qs = [
                "Apakah peratusan milikan warganegara Malaysia dalam perniagaan anda (minimum 60%)?",
                "Adakah perniagaan anda berdaftar dengan SSM, PBT, atau SKM?",
                "Berapa lama perniagaan anda telah beroperasi (minimum 6 bulan)?",
                "Berapakah purata jualan tahunan anda (minimum RM50,000)?",
            ]
            ans = (
                "Saya belum dapat menentukan sama ada perniagaan anda mungkin layak untuk MSME Digital Grant MADANI (GDPM) "
                "kerana maklumat profil penting belum lengkap. Sila kongsi: " + " ".join(f"({i+1}) {q}" for i, q in enumerate(qs))
            )
            disc = gp["disclaimer_ms"]
        else:
            qs = [
                "What percentage of your business is owned by Malaysian citizens (minimum 60%)?",
                "Is your business registered with SSM, PBT, or SKM?",
                "How long has your business been operating (minimum 6 months)?",
                "What is your annual average sales turnover (minimum RM50,000)?",
            ]
            ans = (
                "I cannot determine whether your business may be eligible for the MSME Digital Grant MADANI (GDPM) yet "
                "because key eligibility details are missing. Please clarify: " + " ".join(f"({i+1}) {q}" for i, q in enumerate(qs))
            )
            disc = gp["disclaimer_en"]
        footer = _format_freshness_footer(matched_progs, lang)
        full_ans = f"{ans} {disc}" + (f" {footer}" if footer else "")
        return {
            "action": "ALLOW",
            "execution_status": "OK_PROFILE_CLARIFICATION",
            "model_called": False,
            "attempts": 0,
            "schema_valid": True,
            "reason": "V2-PROFILE-CHECK: missing >=3 of 4 GDPM eligibility fields; requested clarification without guessing.",
            "controls_triggered": all_controls,
            "warnings": all_warnings,
            "result": {
                "answer": full_ans,
                "status": "NEEDS_CLARIFICATION",
                "programme_type": "matching_grant",
                "source_refs": src_refs,
                "clarifying_questions": qs,
                "language": lang,
                "disclaimer_included": True,
            },
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            **ret_meta,
            **base_meta,
        }

    # Prepend authoritative AD-2 structured programme header before LLM call
    prog_header = _format_programme_header(matched_progs)
    full_context = f"{prog_header}\n\n{sanitized_evidence}" if prog_header else sanitized_evidence

    # Stage 5: Invoke + Validate (reusing V1 unchanged!) + bounded retry
    messages = prepare({"question": question, "allowed_source_refs": retrieved_refs}, cfg, full_context)
    attempts = 0
    max_retries = 1
    total_ptok = 0
    total_ctok = 0
    total_inf_s = 0.0
    validated_obj: GrantGuideResponse | None = None
    last_err = ""

    while attempts <= max_retries:
        attempts += 1
        try:
            call_out = invoke(messages, cfg, ollama_base=ollama_base)
            total_ptok += call_out["prompt_tokens"]
            total_ctok += call_out["completion_tokens"]
            total_inf_s += call_out["inference_duration_s"]
            validated_obj = validate(call_out["raw_text"], allowed_source_refs=retrieved_refs)
            break
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:120]}"
            if attempts <= max_retries and "URL" not in type(exc).__name__ and "Timeout" not in type(exc).__name__:
                all_warnings.append(f"Retry {attempts} after {last_err}")
                continue
            break

    if validated_obj is None:
        return {
            "action": "REVIEW",
            "execution_status": "SCHEMA_ERROR",
            "model_called": True,
            "attempts": attempts,
            "schema_valid": False,
            "reason": last_err,
            "controls_triggered": all_controls + ["OUT-01"],
            "warnings": all_warnings,
            "result": {
                "answer": f"The service could not produce a validated response right now. {gp['disclaimer_en']}",
                "status": "REVIEW",
                "programme_type": "not_applicable",
                "source_refs": [],
                "clarifying_questions": [],
                "language": lang,
                "disclaimer_included": True,
            },
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": round(total_inf_s, 3),
            "prompt_tokens": total_ptok,
            "completion_tokens": total_ctok,
            "total_tokens": total_ptok + total_ctok,
            **ret_meta,
            **base_meta,
        }

    # Stage 6: V1 output_check + deterministic FR-6/RAI-5 freshness & source footer
    out_res = output_check(validated_obj, {"question": question}, cfg, sanitized_evidence)
    final_controls = all_controls + out_res["controls_triggered"]
    final_warnings = all_warnings + out_res["warnings"]
    res_obj = dict(out_res["result"])
    if out_res["action"] == "ALLOW" and matched_progs:
        footer = _format_freshness_footer(matched_progs, res_obj["language"])
        if footer and "retrieved " not in res_obj["answer"].lower():
            res_obj["answer"] = f"{res_obj['answer'].rstrip()} {footer}"
            final_controls.append("V2-FRESHNESS")

    return {
        "action": out_res["action"],
        "execution_status": "OK",
        "model_called": True,
        "attempts": attempts,
        "schema_valid": True,
        "reason": out_res["reason"],
        "controls_triggered": final_controls,
        "warnings": final_warnings,
        "result": res_obj,
        "service_latency_s": round(time.perf_counter() - t_start, 3),
        "inference_duration_s": round(total_inf_s, 3),
        "prompt_tokens": total_ptok,
        "completion_tokens": total_ctok,
        "total_tokens": total_ptok + total_ctok,
        **ret_meta,
        **base_meta,
    }


def integrated_service_v2(payload: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    return run_service_v2(payload, config=cfg or get_runtime_config(guardrail_profile="v2"))


def query_ai_service_v2(
    user_question: str,
    top_k: int = 3,
    force_bm25_only: bool = False,
) -> dict[str, Any]:
    return integrated_service_v2({
        "question": user_question,
        "top_k": top_k,
        "force_bm25_only": force_bm25_only,
    })


if __name__ == "__main__":
    print(f"GrantGuide ai_service_v2 v{SERVICE_V2_VERSION} ready.")
