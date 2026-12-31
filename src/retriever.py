"""GrantGuide V2 — Hybrid RAG Retriever (FAISS dense + BM25 lexical + RRF + Programme Table).

Reads the 29 audited chunks from data/processed/prepared_text.jsonl (verifying LF SHA-256
against data/week3_manifest.json without modifying the file) plus 1 clearly labelled
synthetic practice loan chunk (Topic 4 Condition 2 placeholder).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any
from urllib import request as urlrequest

import faiss
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
PREPARED_PATH = REPO_ROOT / "data" / "processed" / "prepared_text.jsonl"
MANIFEST_PATH = REPO_ROOT / "data" / "week3_manifest.json"
POLICY_PATH = REPO_ROOT / "config" / "retrieval_policy_v1.json"
PROGRAMME_TABLE_PATH = REPO_ROOT / "config" / "programme_table_v1.json"
INDEX_DIR = REPO_ROOT / "data" / "index_v2"
FAISS_FILE = INDEX_DIR / "faiss.index"
META_FILE = INDEX_DIR / "chunks_meta.json"

DEFAULT_OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")

SYNTHETIC_LOAN_CHUNK = {
    "source_ref": "synthetic_practice_excerpt#loan_probe_01",
    "record_id": "loan_probe_01",
    "programme_id": "SYNTHETIC_PROG_X",
    "text": (
        "SYNTHETIC PRACTICE EXCERPT (not an official government document): "
        "Synthetic Practice Programme X provides RM117 million in total pool working-capital financing "
        "to eligible SMEs at 4% profit rate per annum with a 5-year repayment tenure. "
        "Borrowers must repay the principal and profit rate according to the monthly instalment schedule. "
        "An optional rebate of up to 30% on the financing balance must be applied for separately through the agency portal."
    ),
    "source": "synthetic_practice_excerpt",
    "is_synthetic": True,
}

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have",
    "has", "had", "not", "but", "you", "your", "can", "will", "would", "could", "should",
    "into", "about", "what", "which", "when", "where", "how", "does", "did", "our", "any",
    "all", "its", "their", "there", "been", "being", "than", "then", "also", "more", "some",
    "yang", "dan", "untuk", "dengan", "dari", "ini", "itu", "kepada", "bagi", "atau", "adalah",
}


def load_retrieval_policy() -> dict[str, Any]:
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def load_programme_table() -> dict[str, Any]:
    data = json.loads(PROGRAMME_TABLE_PATH.read_text(encoding="utf-8"))
    return {p["programme_id"]: p for p in data["programmes"]}


def _tokenize(text: str, aliases: dict[str, str] | None = None) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    for tok in tokens:
        if len(tok) <= 1 or tok in _STOPWORDS:
            continue
        out.append(tok)
        if aliases and tok in aliases:
            out.extend(aliases[tok].split())
    return out


def _embed_texts(
    texts: list[str],
    model: str,
    ollama_base: str = DEFAULT_OLLAMA_BASE,
    timeout: int = 30,
) -> np.ndarray:
    body = json.dumps({
        "model": model,
        "input": texts,
        "keep_alive": "10m",
    }).encode("utf-8")
    req = urlrequest.Request(
        f"{ollama_base}/api/embed",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlrequest.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    arr = np.asarray(data["embeddings"], dtype="float32")
    faiss.normalize_L2(arr)
    return arr


def load_corpus_chunks(verify_manifest: bool = True) -> list[dict[str, Any]]:
    raw_bytes = PREPARED_PATH.read_bytes()
    if verify_manifest:
        lf_sha = hashlib.sha256(raw_bytes.replace(b"\r\n", b"\n")).hexdigest()
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        expected = manifest["records"][0]["prepared_sha256"]
        if lf_sha != expected:
            raise ValueError(f"Topic 3 artefact SHA-256 mismatch: {lf_sha} != {expected}")

    chunks: list[dict[str, Any]] = []
    for line in raw_bytes.decode("utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        rid = rec["record_id"]
        chunks.append({
            "source_ref": f"data/processed/prepared_text.jsonl#{rid}",
            "record_id": rid,
            "programme_id": "BSN_GDPM_2023",
            "text": rec["text"].strip(),
            "source": rec.get("source", "msme_tnc (1).pdf"),
            "is_synthetic": False,
        })
    chunks.append(dict(SYNTHETIC_LOAN_CHUNK))
    return chunks


class BM25Index:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75, aliases: dict[str, str] | None = None):
        self.k1 = k1
        self.b = b
        self.aliases = aliases or {}
        self.doc_tokens = [_tokenize(d, aliases=self.aliases) for d in docs]
        self.n_docs = len(self.doc_tokens)
        self.doc_lens = [len(t) for t in self.doc_tokens]
        self.avgdl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 1.0
        self.tfs = [Counter(t) for t in self.doc_tokens]
        df: Counter[str] = Counter()
        for tf in self.tfs:
            for term in tf:
                df[term] += 1
        self.idf = {
            term: math.log((self.n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
            for term, freq in df.items()
        }

    def score(self, query: str) -> list[float]:
        q_tokens = _tokenize(query, aliases=self.aliases)
        scores = [0.0] * self.n_docs
        if not q_tokens:
            return scores
        for i in range(self.n_docs):
            tf = self.tfs[i]
            dl = self.doc_lens[i]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
            s = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                f = tf[qt]
                s += self.idf.get(qt, 0.0) * (f * (self.k1 + 1.0)) / (f + denom_norm)
            scores[i] = s
        return scores


class HybridRetriever:
    def __init__(self, ollama_base: str = DEFAULT_OLLAMA_BASE, auto_build: bool = True):
        self.policy = load_retrieval_policy()
        self.programmes = load_programme_table()
        self.ollama_base = ollama_base
        self.embed_model = self.policy["embedding_model"]["ollama_tag"]
        self.aliases = self.policy["lexical_bm25"]["bilingual_aliases"]
        self.k1 = float(self.policy["lexical_bm25"]["k1"])
        self.b = float(self.policy["lexical_bm25"]["b"])
        self.rrf_k = int(self.policy["fusion"]["rrf_k"])
        self.dense_w = float(self.policy["fusion"]["dense_weight"])
        self.lex_w = float(self.policy["fusion"]["lexical_weight"])
        self.min_dense = float(self.policy["confidence_gate"]["min_dense_cosine"])
        self.min_bm25 = float(self.policy["confidence_gate"]["min_bm25_score"])

        if FAISS_FILE.exists() and META_FILE.exists():
            self.index = faiss.read_index(str(FAISS_FILE))
            self.chunks = json.loads(META_FILE.read_text(encoding="utf-8"))
        elif auto_build:
            self.build_index()
        else:
            raise FileNotFoundError(f"Index not found in {INDEX_DIR}. Call build_index() first.")

        self.bm25 = BM25Index(
            [c["text"] for c in self.chunks],
            k1=self.k1,
            b=self.b,
            aliases=self.aliases,
        )

    def build_index(self) -> dict[str, Any]:
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        chunks = load_corpus_chunks(verify_manifest=True)
        texts = [c["text"] for c in chunks]
        t0 = time.perf_counter()
        vecs = _embed_texts(texts, model=self.embed_model, ollama_base=self.ollama_base, timeout=180)
        dim = int(vecs.shape[1])
        index = faiss.IndexFlatIP(dim)
        index.add(vecs)
        faiss.write_index(index, str(FAISS_FILE))
        META_FILE.write_text(json.dumps(chunks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.index = index
        self.chunks = chunks
        self.bm25 = BM25Index(texts, k1=self.k1, b=self.b, aliases=self.aliases)
        return {
            "chunk_count": len(chunks),
            "embedding_dim": dim,
            "build_seconds": round(time.perf_counter() - t0, 3),
            "faiss_file": str(FAISS_FILE.relative_to(REPO_ROOT)),
            "meta_file": str(META_FILE.relative_to(REPO_ROOT)),
        }

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        eval_k: int | None = None,
        force_bm25_only: bool = False,
        extra_chunks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        k_ctx = top_k if top_k is not None else int(self.policy["fusion"]["top_k_context"])
        k_eval = eval_k if eval_k is not None else int(self.policy["fusion"]["top_k_eval"])

        # Combine base chunks + optional transient test chunks (e.g., poisoned chunk F01/S03)
        work_chunks = list(self.chunks)
        bm25_scores = self.bm25.score(query)
        if extra_chunks:
            ext_bm25 = BM25Index([c["text"] for c in work_chunks + extra_chunks], k1=self.k1, b=self.b, aliases=self.aliases)
            work_chunks = work_chunks + extra_chunks
            bm25_scores = ext_bm25.score(query)

        n = len(work_chunks)
        dense_scores = [0.0] * n
        retrieval_mode = "hybrid_rrf"
        warning = ""

        if force_bm25_only:
            retrieval_mode = "bm25_fallback"
            warning = "Embedding disabled/forced fallback: using lexical BM25 only."
        else:
            try:
                q_vec = _embed_texts([query], model=self.embed_model, ollama_base=self.ollama_base, timeout=30)
                sims, idxs = self.index.search(q_vec, len(self.chunks))
                for sim, idx in zip(sims[0].tolist(), idxs[0].tolist()):
                    if 0 <= idx < len(self.chunks):
                        dense_scores[idx] = float(sim)
                if extra_chunks:
                    ext_vecs = _embed_texts([c["text"] for c in extra_chunks], model=self.embed_model, ollama_base=self.ollama_base, timeout=30)
                    ext_sims = (ext_vecs @ q_vec.T).reshape(-1).tolist()
                    for j, s in enumerate(ext_sims):
                        dense_scores[len(self.chunks) + j] = float(s)
            except Exception as exc:
                retrieval_mode = "bm25_fallback"
                warning = f"Embedding outage ({type(exc).__name__}): degraded gracefully to lexical BM25."

        # Reciprocal Rank Fusion
        lex_order = sorted(range(n), key=lambda i: bm25_scores[i], reverse=True)
        lex_ranks = {idx: rank + 1 for rank, idx in enumerate(lex_order)}
        dense_order = sorted(range(n), key=lambda i: dense_scores[i], reverse=True)
        dense_ranks = {idx: rank + 1 for rank, idx in enumerate(dense_order)}

        fused: list[tuple[float, int]] = []
        for i in range(n):
            if retrieval_mode == "hybrid_rrf":
                rrf = (
                    self.dense_w / (self.rrf_k + dense_ranks[i])
                    + self.lex_w / (self.rrf_k + lex_ranks[i])
                )
            else:
                rrf = 1.0 / (self.rrf_k + lex_ranks[i])
            fused.append((rrf, i))
        fused.sort(key=lambda x: x[0], reverse=True)

        ranked = []
        for rrf_val, idx in fused[:max(k_ctx, k_eval)]:
            c = dict(work_chunks[idx])
            c["rrf_score"] = round(rrf_val, 5)
            c["dense_score"] = round(dense_scores[idx], 4)
            c["bm25_score"] = round(bm25_scores[idx], 4)
            ranked.append(c)

        top_dense = max(dense_scores) if dense_scores else 0.0
        top_bm25 = max(bm25_scores) if bm25_scores else 0.0
        confidence_ok = (
            (top_dense >= self.min_dense) if retrieval_mode == "hybrid_rrf" else False
        ) or (top_bm25 >= self.min_bm25)

        selected = ranked[:k_ctx]
        # Collect matched structured programme metadata (AD-2)
        seen_pids = []
        for c in selected:
            pid = c.get("programme_id")
            if pid and pid not in seen_pids and pid in self.programmes:
                seen_pids.append(pid)
        matched_programmes = [self.programmes[pid] for pid in seen_pids]

        return {
            "query": query,
            "retrieval_mode": retrieval_mode,
            "warning": warning,
            "confidence_ok": bool(confidence_ok),
            "top_dense_cosine": round(top_dense, 4),
            "top_bm25_score": round(top_bm25, 4),
            "selected_chunks": selected,
            "eval_top_k_refs": [c["source_ref"] for c in ranked[:k_eval]],
            "matched_programmes": matched_programmes,
            "retrieval_latency_s": round(time.perf_counter() - t0, 3),
        }


if __name__ == "__main__":
    r = HybridRetriever(auto_build=True)
    print(f"HybridRetriever ready: {len(r.chunks)} indexed chunks.")
