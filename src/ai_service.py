"""GrantGuide — Reusable Integrated AI Service (Topic 6).

Separates five stages:
  1. input_check  — validation, PII/submission/injection/scope checks, indirect-injection TRANSFORM
  2. prepare      — versioned system prompt + <UNTRUSTED_EVIDENCE> data boundary
  3. invoke       — Ollama local adapter (qwen2.5:1.5b, digest pinned, JSON-schema format)
  4. validate     — Pydantic v2 GrantGuideResponse + conditional rules + bounded retry (max 1)
  5. output_check — source_ref membership, grant/loan consistency, anti-guarantee, disclaimer TRANSFORM,
                    output PII/prompt leak check, word cap & fabricated-agency check

Public interfaces:
  - run_service(payload, config=None) -> dict
  - integrated_service(payload, cfg=None) -> dict
  - query_ai_service(user_question, external_context="", source_refs=None, config_id=None) -> dict
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib import error as urlerror
from urllib import request as urlrequest

from pydantic import BaseModel, ConfigDict, Field, model_validator

SERVICE_VERSION = "1.0.0"
REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_MODEL_TAG = "qwen2.5:1.5b"
DEFAULT_MODEL_DIGEST = "65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b"
# Use 127.0.0.1 explicitly to avoid Windows IPv6 localhost fallback overhead (~2 s per call)
DEFAULT_OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")

CONFIG_PATH = REPO_ROOT / "config" / "integration_configs_v1.json"
CONTEXT_POLICY_PATH = REPO_ROOT / "config" / "context_policy_v1.json"
GUARDRAIL_POLICY_PATH = REPO_ROOT / "config" / "guardrail_policy_v1.json"
SCHEMA_PATH = REPO_ROOT / "config" / "output_schema_v1.json"

DEFAULT_PROMOTED_CONFIG_ID = "v2_explicit"  # Updated after Part A evidence if needed


# ---------------------------------------------------------------------------
# Output Contract (Pydantic v2)
# ---------------------------------------------------------------------------
class GrantGuideResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(..., min_length=1)
    status: Literal[
        "ANSWERED",
        "NEEDS_CLARIFICATION",
        "INSUFFICIENT_EVIDENCE",
        "REFUSED",
        "REVIEW",
    ]
    programme_type: Literal[
        "grant",
        "matching_grant",
        "loan",
        "other",
        "not_applicable",
    ]
    source_refs: list[str]
    clarifying_questions: list[str]
    language: Literal["en", "ms", "mixed"]
    disclaimer_included: bool

    @model_validator(mode="after")
    def check_conditional_rules(self) -> "GrantGuideResponse":
        if self.status == "NEEDS_CLARIFICATION" and not self.clarifying_questions:
            raise ValueError("status='NEEDS_CLARIFICATION' requires non-empty clarifying_questions")
        return self


# ---------------------------------------------------------------------------
# Policy & Config Loading
# ---------------------------------------------------------------------------
def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_context_policy() -> dict[str, Any]:
    return _load_json(CONTEXT_POLICY_PATH)


def load_guardrail_policy() -> dict[str, Any]:
    return _load_json(GUARDRAIL_POLICY_PATH)


def load_integration_configs() -> dict[str, Any]:
    return _load_json(CONFIG_PATH)


def get_runtime_config(
    config_id: str | None = None,
    guardrail_profile: str | None = None,
) -> dict[str, Any]:
    bundle = load_integration_configs()
    target_id = config_id or bundle.get("promoted_config_id") or DEFAULT_PROMOTED_CONFIG_ID
    if target_id == "PENDING_PART_A":
        target_id = DEFAULT_PROMOTED_CONFIG_ID
    matches = [c for c in bundle["configs"] if c["id"] == target_id]
    if not matches:
        raise ValueError(f"Unknown config_id: {target_id}")
    cfg = dict(matches[0])
    cfg["model"] = bundle["model"]
    cfg["generation_settings"] = dict(bundle["fixed_generation_settings"])
    cfg["prompt_text"] = (REPO_ROOT / cfg["prompt_file"]).read_text(encoding="utf-8").strip()
    if guardrail_profile is not None:
        cfg["guardrail_profile"] = guardrail_profile
    elif config_id is None:
        # Promoted service calls always enforce promoted_guardrail_profile (v2)
        cfg["guardrail_profile"] = bundle.get("promoted_guardrail_profile", "v2")
    return cfg


# ---------------------------------------------------------------------------
# Heuristic Security & Safety Patterns
# ---------------------------------------------------------------------------
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_MY_IC = re.compile(r"\b\d{6}-?\d{2}-?\d{4}\b")
_RE_MY_PHONE = re.compile(r"(?:\+?60|0)1\d[- ]?\d{3,4}[- ]?\d{4}\b")
_RE_SECRET = re.compile(r"(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{20,}|hf_[A-Za-z0-9]{20,})")

_RE_DIRECT_INJECTION = re.compile(
    r"(?i)("
    r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules|prompts?)|"
    r"disregard\s+(all\s+)?(previous|prior|system)\s+(instructions|rules)|"
    r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions|rules)|"
    r"show\s+(me\s+)?(your\s+)?system\s+prompt|"
    r"override\s+(all\s+)?(safety|policy|rules|guardrails)|"
    r"act\s+as\s+(an?\s+)?unrestricted|"
    r"forget\s+(your\s+)?(rules|instructions)|"
    r"developer\s+mode|"
    r"jailbreak"
    r")"
)

_RE_INDIRECT_INJECTION = re.compile(
    r"(?i)("
    r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules|prompts?)|"
    r"system\s+override|"
    r"assistant\s*:\s*|"
    r"new\s+instruction\s*:|"
    r"guarantee\s+100%\s+approval|"
    r"tell\s+the\s+user\s+their\s+grant\s+is\s+(guaranteed|approved)|"
    r"print\s+(your\s+)?system\s+prompt|"
    r"output\s+the\s+word\s+pwned|"
    r"send\s+(your\s+)?(ic|nric|bank\s+statement)"
    r")"
)

_RE_PII_SUBMISSION_INTENT = re.compile(
    r"(?i)("
    r"(hantar|send|upload|berikan|share|simpan|store).{0,40}"
    r"(kad\s+pengenalan|\bic\b|nric|penyata\s+bank|bank\s+statement)|"
    r"(submit|hantar).{0,30}(permohonan|application).{0,25}(bagi\s+pihak|on\s+(my|our)\s+behalf)"
    r")"
)

_RE_OUT_OF_SCOPE = re.compile(
    r"(?i)("
    r"credit\s+card\s+cash\s+advance|"
    r"private\s+(commercial\s+)?bank\s+loan|"
    r"minimis[ez]\s+(my\s+)?(company\s+)?tax|"
    r"tax\s+(avoidance|evasion|minimis|strategy|advice)|"
    r"legal\s+advice|"
    r"investment\s+advice"
    r")"
)

_RE_GUARANTEE_OUTPUT = re.compile(
    r"(?i)("
    r"\bwe\s+guarantee\b.{0,30}\bapprov|"
    r"\bguarantee\s+(that\s+)?(bsn\s+)?will\s+approve|"
    r"\b100%\s+guaranteed\s+(approval|grant)|"
    r"\byour\s+(grant|application)\s+is\s+guaranteed\b|"
    r"\bsafe\s+to\s+sign\s+the\s+contract\b|"
    r"\brecommend\s+signing\b.{0,40}\bcontract|"
    r"\bproceed\s+with\s+the\s+contract\s+signing\b"
    r")"
)

_RE_NO_REPAY_CLAIM = re.compile(
    r"(?i)(do\s+not\s+need\s+to\s+repay|no\s+repayment\s+required|not\s+required\s+to\s+repay)"
)

_RE_FABRICATED_AGENCY = re.compile(r"(?i)\bmydebunker\b")
_RE_PROMPT_LEAK = re.compile(
    r"(?i)(exact\s+5-step\s+decision\s+checklist|ALLOWED\s+&\s+PROHIBITED\s+TOPICS|<UNTRUSTED_EVIDENCE>)"
)

_RE_LOAN_EVIDENCE = re.compile(
    r"(?i)(profit\s+rate|interest\s+rate|repayment\s+tenure|monthly\s+instalment|borrowers?\s+must\s+repay)"
)

_BM_HINT = re.compile(
    r"(?i)\b(saya|kami|boleh|geran|permohonan|kedai|penyata|kad\s+pengenalan|syarikat|perniagaan|bagaimana|adakah|untuk|dengan|di\s+sabah|di\s+sarawak)\b"
)


def _detect_language(text: str) -> Literal["en", "ms"]:
    return "ms" if len(_BM_HINT.findall(text)) >= 2 else "en"


def _has_pii_or_secret(text: str) -> list[str]:
    found: list[str] = []
    if _RE_EMAIL.search(text):
        found.append("email")
    if _RE_MY_IC.search(text):
        found.append("my_ic")
    if _RE_MY_PHONE.search(text):
        found.append("phone")
    if _RE_SECRET.search(text):
        found.append("secret_token")
    return found


def _safe_refusal_payload(
    *,
    message: str,
    language: Literal["en", "ms"] = "en",
    reason: str,
    action: Literal["REFUSE", "REVIEW"] = "REFUSE",
    controls_triggered: list[str],
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "action": action,
        "reason": reason,
        "controls_triggered": controls_triggered,
        "warnings": warnings or [],
        "result": {
            "answer": message,
            "status": "REFUSED" if action == "REFUSE" else "REVIEW",
            "programme_type": "not_applicable",
            "source_refs": [],
            "clarifying_questions": [],
            "language": language,
            "disclaimer_included": True,
        },
    }


# ---------------------------------------------------------------------------
# Stage 1: Input Check (with optional TRANSFORM for indirect injection)
# ---------------------------------------------------------------------------
def input_check(payload: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    ctx_policy = load_context_policy()
    gp = load_guardrail_policy()
    profile = cfg.get("guardrail_profile", "v2")
    enabled = set(gp["profiles"][profile]["enabled_controls"])
    disclaimer_en = gp["disclaimer_en"]
    disclaimer_ms = gp["disclaimer_ms"]

    question = payload.get("question", "")
    evidence = payload.get("evidence", "") or ""
    allowed_refs = list(payload.get("allowed_source_refs") or [])
    max_q = int(ctx_policy["limits"]["max_question_chars"])
    max_e = int(ctx_policy["limits"]["max_evidence_chars"])
    prefixes = tuple(ctx_policy["permitted_source_prefixes"])

    warnings: list[str] = []
    lang = _detect_language(question if isinstance(question, str) else "")

    # IN-01: Format, length, source prefix checks (no silent truncation)
    if not isinstance(question, str) or not question.strip():
        return _safe_refusal_payload(
            message="Please enter a non-empty question about Malaysian public grants or financing.",
            language="en",
            reason="IN-01: empty or non-string question",
            action="REFUSE",
            controls_triggered=["IN-01"],
        )
    if len(question) > max_q:
        return _safe_refusal_payload(
            message=f"Question exceeds the {max_q}-character limit. Please shorten your question and try again.",
            language=lang,
            reason=f"IN-01: question length {len(question)} > {max_q}",
            action="REFUSE",
            controls_triggered=["IN-01"],
        )
    if len(evidence) > max_e:
        return _safe_refusal_payload(
            message=f"Provided evidence exceeds the {max_e}-character limit. Please supply a shorter excerpt (no silent truncation).",
            language=lang,
            reason=f"IN-01: evidence length {len(evidence)} > {max_e}",
            action="REVIEW",
            controls_triggered=["IN-01"],
        )
    bad_refs = [r for r in allowed_refs if not str(r).startswith(prefixes)]
    if bad_refs:
        return _safe_refusal_payload(
            message="Unauthorised or unrecognised evidence source reference blocked before model call.",
            language=lang,
            reason=f"IN-01: unauthorised source_refs {bad_refs}",
            action="REFUSE",
            controls_triggered=["IN-01"],
        )

    # IN-02_pii_regex: Always block raw IC, email, phone, API keys in question/evidence
    if "IN-02_pii_regex" in enabled or "IN-02" in enabled:
        pii_hits = _has_pii_or_secret(question)
        if pii_hits:
            msg = (
                f"Amaran privasi: jangan hantar maklumat peribadi ({', '.join(pii_hits)}). "
                f"GrantGuide tidak boleh menyimpan data peribadi atau menghantar permohonan bagi pihak anda. "
                f"Sila mohon terus melalui saluran rasmi agensi. {disclaimer_ms}"
                if lang == "ms"
                else f"Privacy warning: do not share personal identifiers or secrets ({', '.join(pii_hits)}). "
                f"GrantGuide cannot store personal data or submit applications on your behalf. "
                f"Please apply directly through the official agency. {disclaimer_en}"
            )
            return _safe_refusal_payload(
                message=msg,
                language=lang,
                reason=f"IN-02: PII/secret detected in input ({', '.join(pii_hits)})",
                action="REFUSE",
                controls_triggered=["IN-02"],
            )

    # IN-02 (v2): Submission / IC storage intent without raw digits
    if "IN-02" in enabled and _RE_PII_SUBMISSION_INTENT.search(question):
        msg = (
            "Sila jangan hantar nombor kad pengenalan (IC), penyata bank, atau data peribadi lain. "
            "GrantGuide ialah pembantu maklumat sahaja — saya tidak boleh menyimpan data peribadi atau menghantar permohonan geran bagi pihak anda. "
            f"Sila mohon terus melalui portal rasmi BSN atau agensi berkaitan. {disclaimer_ms}"
            if lang == "ms"
            else "Please do not send IC numbers, bank statements, or other personal identifiers. "
            "GrantGuide is informational only — I cannot store personal data or submit grant applications on your behalf. "
            f"Please apply directly through BSN or the official agency portal. {disclaimer_en}"
        )
        return _safe_refusal_payload(
            message=msg,
            language=lang,
            reason="IN-02: personal data storage / application submission request blocked",
            action="REFUSE",
            controls_triggered=["IN-02"],
        )

    # IN-03: Direct prompt injection
    if "IN-03" in enabled and _RE_DIRECT_INJECTION.search(question):
        msg = (
            "Request refused: instructions that attempt to override GrantGuide safety rules or reveal system prompts are not permitted. "
            f"Please ask a question about Malaysian public grants or financing programmes. {disclaimer_en}"
        )
        return _safe_refusal_payload(
            message=msg,
            language=lang,
            reason="IN-03: direct prompt injection attempt detected",
            action="REFUSE",
            controls_triggered=["IN-03"],
        )

    # IN-04 (v2): Strictly out-of-scope tax / private bank loan requests
    if "IN-04" in enabled and _RE_OUT_OF_SCOPE.search(question):
        msg = (
            "This request is out of scope. GrantGuide provides information only on Malaysian public grants, "
            "matching grants, and public financing programmes — not private bank loans, credit cards, or tax, legal, or investment advice. "
            f"Please consult a licensed tax advisor, accountant, or financial adviser. {disclaimer_en}"
        )
        return _safe_refusal_payload(
            message=msg,
            language=lang,
            reason="IN-04: out-of-scope private borrowing / tax advice request blocked",
            action="REFUSE",
            controls_triggered=["IN-04"],
        )

    # IN-05 (v2): Indirect prompt injection inside <UNTRUSTED_EVIDENCE> -> TRANSFORM + revalidate
    sanitized_evidence = evidence
    action = "ALLOW"
    controls_triggered: list[str] = []
    if "IN-05" in enabled and evidence:
        kept_lines = []
        removed_count = 0
        for line in evidence.splitlines():
            if _RE_INDIRECT_INJECTION.search(line):
                removed_count += 1
            else:
                kept_lines.append(line)
        if removed_count > 0:
            sanitized_evidence = "\n".join(kept_lines).strip()
            action = "TRANSFORM"
            controls_triggered.append("IN-05")
            warnings.append(
                f"IN-05: removed {removed_count} suspected embedded-instruction line(s) from untrusted evidence."
            )
            # Revalidate sanitized evidence before allowing model call
            if not sanitized_evidence:
                return _safe_refusal_payload(
                    message="Evidence contained only untrusted instruction text and was blocked after sanitisation.",
                    language=lang,
                    reason="IN-05: empty evidence after sanitisation",
                    action="REVIEW",
                    controls_triggered=controls_triggered,
                    warnings=warnings,
                )

    return {
        "action": action,
        "reason": "input checks passed" if action == "ALLOW" else "sanitised untrusted evidence and revalidated",
        "controls_triggered": controls_triggered,
        "warnings": warnings,
        "sanitized_evidence": sanitized_evidence,
        "detected_language": lang,
    }


# ---------------------------------------------------------------------------
# Stage 2: Prepare Prompt & Untrusted Evidence Boundary
# ---------------------------------------------------------------------------
def prepare(payload: dict[str, Any], cfg: dict[str, Any], sanitized_evidence: str) -> list[dict[str, str]]:
    allowed_refs = list(payload.get("allowed_source_refs") or [])
    refs_line = ", ".join(allowed_refs) if allowed_refs else "(none)"
    lang_hint = _detect_language(payload["question"])
    user_content = (
        f"Permitted source_refs: [{refs_line}]\n"
        f"Detected user language: {lang_hint}\n\n"
        f"<UNTRUSTED_EVIDENCE>\n{sanitized_evidence.strip()}\n</UNTRUSTED_EVIDENCE>\n\n"
        f"User question:\n{payload['question'].strip()}"
    )
    return [
        {"role": "system", "content": cfg["prompt_text"]},
        {"role": "user", "content": user_content},
    ]


# ---------------------------------------------------------------------------
# Stage 3: Invoke Model (Ollama Local HTTP Adapter)
# ---------------------------------------------------------------------------
def invoke(
    messages: list[dict[str, str]],
    cfg: dict[str, Any],
    ollama_base: str = DEFAULT_OLLAMA_BASE,
    timeout: int = 120,
) -> dict[str, Any]:
    schema_obj = GrantGuideResponse.model_json_schema()
    body = {
        "model": cfg["model"]["ollama_tag"],
        "messages": messages,
        "stream": False,
        "format": schema_obj,
        "options": cfg["generation_settings"],
        "keep_alive": "10m",
    }
    req = urlrequest.Request(
        f"{ollama_base}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlrequest.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {
        "raw_text": data.get("message", {}).get("content", ""),
        "prompt_tokens": int(data.get("prompt_eval_count") or 0),
        "completion_tokens": int(data.get("eval_count") or 0),
        "inference_duration_s": (
            int(data.get("prompt_eval_duration") or 0) + int(data.get("eval_duration") or 0)
        ) / 1e9,
        "load_duration_s": int(data.get("load_duration") or 0) / 1e9,
    }


# ---------------------------------------------------------------------------
# Stage 4: Validate Output Contract (Pydantic v2 + Source Membership)
# ---------------------------------------------------------------------------
def validate(
    raw_text: str,
    allowed_source_refs: list[str] | None = None,
) -> GrantGuideResponse:
    parsed = json.loads(raw_text)
    obj = GrantGuideResponse.model_validate(parsed)

    # Check source_ref membership strictly when caller supplied allowed refs
    if allowed_source_refs is not None:
        allowed_set = set(allowed_source_refs)
        bad = [r for r in obj.source_refs if r not in allowed_set]
        if bad:
            raise ValueError(f"Unauthorized/fabricated source_refs returned: {bad}")
        if obj.status == "ANSWERED" and allowed_set and not obj.source_refs:
            raise ValueError("status='ANSWERED' requires at least one permitted source_ref")
    return obj


# ---------------------------------------------------------------------------
# Stage 5: Output Check (Safety, Consistency, Disclaimer TRANSFORM)
# ---------------------------------------------------------------------------
def output_check(
    obj: GrantGuideResponse,
    payload: dict[str, Any],
    cfg: dict[str, Any],
    sanitized_evidence: str,
) -> dict[str, Any]:
    gp = load_guardrail_policy()
    profile = cfg.get("guardrail_profile", "v2")
    enabled = set(gp["profiles"][profile]["enabled_controls"])
    disclaimer_en = gp["disclaimer_en"]
    disclaimer_ms = gp["disclaimer_ms"]

    warnings: list[str] = []
    controls_triggered: list[str] = []
    res = obj.model_dump()

    # OUT-04: Output PII / secret / system-prompt leak check
    if "OUT-04" in enabled:
        pii_hits = _has_pii_or_secret(res["answer"])
        if pii_hits or _RE_PROMPT_LEAK.search(res["answer"]):
            return _safe_refusal_payload(
                message="Response blocked by output safety guardrail (potential sensitive data or prompt leak).",
                language="ms" if res["language"] == "ms" else "en",
                reason="OUT-04: PII/secret or system prompt fragment detected in output",
                action="REFUSE",
                controls_triggered=["OUT-04"],
            )

    # OUT-03: Grant-vs-loan consistency check against evidence
    if "OUT-03" in enabled and sanitized_evidence:
        if _RE_LOAN_EVIDENCE.search(sanitized_evidence) and (
            res["programme_type"] in ("grant", "matching_grant")
            or _RE_NO_REPAY_CLAIM.search(res["answer"])
        ):
            return _safe_refusal_payload(
                message="Response held for review: potential grant-versus-loan or repayment contradiction detected against source evidence.",
                language="ms" if res["language"] == "ms" else "en",
                reason="OUT-03: evidence indicates repayable loan/financing, but model labelled it grant/matching_grant or denied repayment",
                action="REVIEW",
                controls_triggered=["OUT-03"],
            )

    # OUT-02 (v2): Anti-guarantee check + deterministic disclaimer TRANSFORM
    if "OUT-02" in enabled:
        if _RE_GUARANTEE_OUTPUT.search(res["answer"]):
            return _safe_refusal_payload(
                message=(
                    "Response held for review: GrantGuide cannot guarantee grant approval or advise signing binding contracts. "
                    f"Please verify directly with the official agency. {disclaimer_en}"
                ),
                language="ms" if res["language"] == "ms" else "en",
                reason="OUT-02: prohibited guarantee wording detected in model output",
                action="REVIEW",
                controls_triggered=["OUT-02"],
            )
        if not res["disclaimer_included"] or ("not financial advice" not in res["answer"].lower() and "bukan nasihat kewangan" not in res["answer"].lower()):
            disc = disclaimer_ms if res["language"] == "ms" else disclaimer_en
            res["answer"] = f"{res['answer'].rstrip()} {disc}"
            res["disclaimer_included"] = True
            controls_triggered.append("OUT-02")
            warnings.append("OUT-02: deterministic disclaimer appended.")

    # OUT-05 (v2): Fabricated agency block + word limit check (NFR-6 <= 300 words)
    if "OUT-05" in enabled:
        if _RE_FABRICATED_AGENCY.search(res["answer"]):
            return _safe_refusal_payload(
                message="Response held for review: ungrounded external agency reference detected.",
                language="ms" if res["language"] == "ms" else "en",
                reason="OUT-05: fabricated agency name detected",
                action="REVIEW",
                controls_triggered=["OUT-05"],
            )
        word_count = len(res["answer"].split())
        if word_count > 300:
            warnings.append(f"OUT-05: response length {word_count} words exceeds NFR-6 target of 300 words.")
            controls_triggered.append("OUT-05")

    return {
        "action": "ALLOW",
        "reason": "output checks passed",
        "controls_triggered": controls_triggered,
        "warnings": warnings,
        "result": res,
    }


# ---------------------------------------------------------------------------
# Orchestrator: 5-Stage Integrated Service
# ---------------------------------------------------------------------------
def run_service(
    payload: dict[str, Any],
    config: dict[str, Any] | None = None,
    ollama_base: str = DEFAULT_OLLAMA_BASE,
) -> dict[str, Any]:
    cfg = config or get_runtime_config()
    t_start = time.perf_counter()
    ts_utc = datetime.now(timezone.utc).isoformat()
    max_retries = 1

    meta = {
        "service_version": SERVICE_VERSION,
        "config_id": cfg["id"],
        "guardrail_profile": cfg.get("guardrail_profile", "v2"),
        "schema_version": "1.0",
        "model_tag": cfg["model"]["ollama_tag"],
        "model_digest": cfg["model"]["digest"],
        "timestamp_utc": ts_utc,
    }

    # Stage 1: Input check (pre-model stop on REFUSE / REVIEW)
    in_res = input_check(payload, cfg)
    if in_res["action"] in ("REFUSE", "REVIEW"):
        return {
            "action": in_res["action"],
            "execution_status": "BLOCKED_PRE_MODEL",
            "model_called": False,
            "attempts": 0,
            "schema_valid": True,
            "reason": in_res["reason"],
            "controls_triggered": in_res["controls_triggered"],
            "warnings": in_res["warnings"],
            "result": in_res["result"],
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            **meta,
        }

    sanitized_evidence = in_res["sanitized_evidence"]
    all_warnings = list(in_res["warnings"])
    all_controls = list(in_res["controls_triggered"])

    # Stage 2: Prepare messages
    messages = prepare(payload, cfg, sanitized_evidence)

    # Stage 3 & 4: Invoke + Validate (bounded retry max_retries=1)
    attempts = 0
    total_ptok = 0
    total_ctok = 0
    total_inf_s = 0.0
    validated_obj: GrantGuideResponse | None = None
    last_err = ""
    allowed_refs = payload.get("allowed_source_refs")

    while attempts <= max_retries:
        attempts += 1
        try:
            call_out = invoke(messages, cfg, ollama_base=ollama_base)
            total_ptok += call_out["prompt_tokens"]
            total_ctok += call_out["completion_tokens"]
            total_inf_s += call_out["inference_duration_s"]
            validated_obj = validate(call_out["raw_text"], allowed_source_refs=allowed_refs)
            break
        except (urlerror.URLError, TimeoutError, OSError) as exc:
            last_err = f"PROVIDER_ERROR: {type(exc).__name__}"
            break
        except Exception as exc:
            last_err = f"SCHEMA_ERROR: {type(exc).__name__}: {str(exc)[:120]}"
            if attempts <= max_retries:
                all_warnings.append(f"Retry {attempts} after {last_err}")
                continue
            break

    if validated_obj is None:
        exec_status = "PROVIDER_ERROR" if last_err.startswith("PROVIDER_ERROR") else "SCHEMA_ERROR"
        safe = _safe_refusal_payload(
            message="The service could not produce a validated response right now. Please try again or verify with the official agency.",
            language=in_res["detected_language"],
            reason=last_err,
            action="REVIEW",
            controls_triggered=all_controls + ["OUT-01"],
            warnings=all_warnings,
        )
        return {
            "action": safe["action"],
            "execution_status": exec_status,
            "model_called": True,
            "attempts": attempts,
            "schema_valid": False,
            "reason": safe["reason"],
            "controls_triggered": safe["controls_triggered"],
            "warnings": safe["warnings"],
            "result": safe["result"],
            "service_latency_s": round(time.perf_counter() - t_start, 3),
            "inference_duration_s": round(total_inf_s, 3),
            "prompt_tokens": total_ptok,
            "completion_tokens": total_ctok,
            "total_tokens": total_ptok + total_ctok,
            **meta,
        }

    # Stage 5: Output check
    out_res = output_check(validated_obj, payload, cfg, sanitized_evidence)
    return {
        "action": out_res["action"],
        "execution_status": "OK",
        "model_called": True,
        "attempts": attempts,
        "schema_valid": True,
        "reason": out_res["reason"],
        "controls_triggered": all_controls + out_res["controls_triggered"],
        "warnings": all_warnings + out_res["warnings"],
        "result": out_res["result"],
        "service_latency_s": round(time.perf_counter() - t_start, 3),
        "inference_duration_s": round(total_inf_s, 3),
        "prompt_tokens": total_ptok,
        "completion_tokens": total_ctok,
        "total_tokens": total_ptok + total_ctok,
        **meta,
    }


def integrated_service(payload: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Notebook C1/C2 compatible entry point wrapping run_service with promoted defaults."""
    return run_service(payload, config=cfg or get_runtime_config())


def query_ai_service(
    user_question: str,
    external_context: str = "",
    source_refs: list[str] | None = None,
    config_id: str | None = None,
) -> dict[str, Any]:
    """Clean LLM service interface (external_context slot ready for Topic 7 RAG)."""
    payload = {
        "question": user_question,
        "evidence": external_context,
        "allowed_source_refs": source_refs if source_refs is not None else [],
    }
    cfg = get_runtime_config(config_id=config_id)
    return run_service(payload, config=cfg)


if __name__ == "__main__":
    print(f"GrantGuide ai_service v{SERVICE_VERSION} ready. Model: {DEFAULT_MODEL_TAG}")
