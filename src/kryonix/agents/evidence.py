import math
import re
from collections import Counter
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.source import Source
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.claim import Claim, ClaimImportance

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
    "what", "when", "which", "with", "does", "do", "can", "into", "their",
})


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in _STOPWORDS]


_QUANT_STAT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|ms|us|µs|s|tps|tx/s|ops/s|req/s|gb|mb|kb|qps)\b"
    r"|\b[pn]\s*[<≤=>]\s*0?\.\d+\b|\b2f\s*\+\s*1\b|\b3f\s*\+\s*1\b|O\(n\^?2\)",
    re.IGNORECASE,
)


def _extract_hybrid_bm25(text: str, query: str, max_chars: int = 4500) -> str:
    """Anchor Title/Abstract (first 1,000 chars) + rank remaining paragraphs/tables via BM25 (0 LLM tokens)."""
    if not text or len(text) <= max_chars:
        return text

    anchor = text[:1000].strip()
    body = text[1000:]
    raw_paras = [
        p.strip()
        for p in re.split(r"\n{2,}", body)
        if len(p.strip()) >= 75 or p.strip().startswith("[TABLE]")
    ]
    if not raw_paras:
        return _extract_key_paper_sections(text, max_chars=max_chars)

    query_tokens = _tokenize(query)
    if not query_tokens:
        return _extract_key_paper_sections(text, max_chars=max_chars)

    tokenized_docs = [_tokenize(p) for p in raw_paras]
    n_docs = len(tokenized_docs)
    avgdl = sum(len(d) for d in tokenized_docs) / max(n_docs, 1)
    df: Counter[str] = Counter()
    for doc in tokenized_docs:
        for term in set(doc):
            df[term] += 1

    k1, b = 1.5, 0.75
    scored: list[tuple[float, int]] = []
    for idx, doc in enumerate(tokenized_docs):
        if not doc:
            continue
        tf = Counter(doc)
        score = 0.0
        dl = len(doc)
        for q in query_tokens:
            if q not in tf:
                continue
            idf = math.log(1.0 + (n_docs - df[q] + 0.5) / (df[q] + 0.5))
            num = tf[q] * (k1 + 1.0)
            den = tf[q] + k1 * (1.0 - b + b * (dl / max(avgdl, 1.0)))
            score += idf * (num / den)
        if score > 0.0:
            para = raw_paras[idx]
            if para.startswith("[TABLE]"):
                score *= 1.35
            elif _QUANT_STAT_RE.search(para):
                score *= 1.25
            scored.append((score, idx))

    if not scored:
        return _extract_key_paper_sections(text, max_chars=max_chars)

    # Select top paragraphs/tables within remaining budget, then restore document order
    scored.sort(key=lambda x: x[0], reverse=True)
    budget_left = max_chars - len(anchor) - 20
    chosen_indices: list[int] = []
    for _, idx in scored:
        limit_slice = 1800 if raw_paras[idx].startswith("[TABLE]") else 1200
        para = raw_paras[idx][:limit_slice]
        if len(para) + 6 <= budget_left:
            chosen_indices.append(idx)
            budget_left -= len(para) + 6
        if budget_left < 180:
            break

    if not chosen_indices:
        return _extract_key_paper_sections(text, max_chars=max_chars)

    chosen_indices.sort()
    selected = [
        raw_paras[i][: (1800 if raw_paras[i].startswith("[TABLE]") else 1200)]
        for i in chosen_indices
    ]
    return (anchor + "\n\n...\n\n" + "\n\n".join(selected))[:max_chars]


def _extract_key_paper_sections(text: str, max_chars: int = 4500) -> str:
    """Extract Abstract/Intro + Evaluation/Results + Discussion/Conclusion rather than only the first N chars."""
    if not text or len(text) <= max_chars:
        return text

    chunks: list[str] = [text[:1200]]
    used = len(chunks[0])

    for section_name, budget in (
        ("evaluation", 1600),
        ("results", 1600),
        ("experiments", 1200),
        ("discussion", 1000),
        ("conclusion", 500),
    ):
        match = re.search(rf"(?im)^(?:#+\s*)?{section_name}s?\b[:\s]*$", text)
        if not match:
            match = re.search(rf"(?i)\b{section_name}s?\b[:\s]{{1,3}}[A-Z]", text[1200:])
            start = (1200 + match.start()) if match else -1
        else:
            start = match.start()

        if start != -1 and start >= 1200:
            snippet = text[start : start + budget].strip()
            if snippet:
                chunks.append(f"[{section_name.upper()} SECTION]\n{snippet}")
                used += len(snippet)

    if len(chunks) == 1:
        # No explicit section headers found (e.g. unstructured full text): take start + middle
        mid = len(text) // 2
        chunks.append(text[mid : mid + (max_chars - used)])

    return "\n\n...\n\n".join(chunks)[:max_chars]


class EvidenceAgent(BaseAgent):
    """Extracts compact evidence snippets and atomic factual claims from sources (Section 5.3 & 13-14)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_warnings: list[str] = []

    async def extract(
        self,
        sources: list[Source],
        subquestion_id: str,
        *,
        query_hint: str = "",
        max_chars: int = 4500,
        use_bm25: bool = True,
    ) -> tuple[list[Evidence], list[Claim]]:
        self.last_warnings = []
        if not sources:
            self.last_warnings.append(f"[{subquestion_id}] No sources provided to EvidenceAgent.")
            return [], []

        # Build concise summaries covering Intro, Results, and Discussion (or BM25 ranked paragraphs)
        source_blocks = []
        for s in sources:
            raw_text = s.full_content or s.content_snippet or ""
            if use_bm25 and query_hint:
                extract_snip = _extract_hybrid_bm25(raw_text, query_hint, max_chars=max_chars)
            else:
                extract_snip = _extract_key_paper_sections(raw_text, max_chars=max_chars)
            source_blocks.append(
                f"[{s.source_id}] {s.title} ({s.url})\nExtract:\n{extract_snip}"
            )
        source_summaries = "\n---\n".join(source_blocks)

        system_prompt = (
            "You are the Kryonix Evidence Agent. Your responsibility is to analyze retrieved sources "
            "(including Preliminaries, Methods, Results, and Discussion sections when present) and extract "
            "(1) compact verifiable evidence snippets with exact quotes and locations, and (2) atomic factual "
            "claims supported by those snippets across ALL provided sources (prioritize quantitative benchmarks, "
            "protocol rules/complexities, mechanisms, and explicit limitations—never stop after one abstract sentence "
            "if substantive findings appear deeper in the Extract). Output strict JSON conforming to this schema:\n"
            "{\n"
            '  "evidence": [{"evidence_id": "ev_001", "source_id": "src_...", "quote": "...", "location": "...", "subquestion_id": "...", "supports_claims": ["claim_001"], "relevance": "high"}],\n'
            '  "claims": [{"claim_id": "claim_001", "statement": "...", "importance": "HIGH", "subquestion_id": "...", "source_ids": ["src_..."], "evidence_ids": ["ev_001"]}]\n'
            "}\n"
            "CRITICAL RULE FOR `quote`: Each `quote` MUST be copied EXACTLY character-for-character from the "
            "provided Extract (1–2 concise contiguous sentences <= 350 chars, OR an exact `[TABLE]` header + relevant data row line(s)). When `[TABLE]` "
            "rows or quantitative statistics (`ms`, `tx/s`, `%`, `O(N^2)`, `n=`) appear in the Extract, quote those exact "
            "rows/values instead of only introductory prose. NEVER use '...' ellipses, NEVER stitch distant phrases, "
            "and NEVER paraphrase inside `quote`."
        )
        user_prompt = f"Extract evidence and claims for subquestion {subquestion_id} from sources:\n{source_summaries}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=6000)
        data = self.parse_json_safely(raw_output)
        if not isinstance(data, dict):
            data = {}

        ev_raw = data.get("evidence", [])
        cl_raw = data.get("claims", [])

        if not isinstance(ev_raw, list):
            ev_raw = []
        if not isinstance(cl_raw, list):
            cl_raw = []

        # If data has items list, extract dicts safely
        items = data.get("items")
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    if "quote" in it:
                        ev_raw.append(it)
                    elif "statement" in it:
                        cl_raw.append(it)

        # Filter strictly to dicts
        ev_raw = [ev for ev in ev_raw if isinstance(ev, dict)]
        cl_raw = [cl for cl in cl_raw if isinstance(cl, dict)]

        # Fallback if model failed to extract anything
        if not ev_raw and sources:
            self.last_warnings.append(
                f"[{subquestion_id}] EvidenceAgent JSON parsing returned 0 items; degraded to source-excerpt fallback on {sources[0].source_id}."
            )
            src = sources[0]
            snip = (src.content_snippet or src.full_content or "Source content available")[:250]
            ev_raw = [{
                "evidence_id": "ev_001",
                "source_id": src.source_id,
                "quote": snip,
                "location": "Source Text",
                "subquestion_id": subquestion_id,
                "supports_claims": ["claim_001"],
                "relevance": "high",
            }]
            cl_raw = [{
                "claim_id": "claim_001",
                "statement": f"Findings reported in {src.title}: {snip[:120]}...",
                "importance": "MEDIUM",
                "subquestion_id": subquestion_id,
                "source_ids": [src.source_id],
                "evidence_ids": ["ev_001"],
            }]

        evidence_list = []
        for i, ev in enumerate(ev_raw):
            supports = ev.get("supports_claims", [])
            if not isinstance(supports, list):
                supports = [str(supports)] if supports else []
            evidence_list.append(
                Evidence(
                    evidence_id=str(ev.get("evidence_id", f"ev_{i+1:03d}")),
                    source_id=str(ev.get("source_id", sources[0].source_id)),
                    quote=str(ev.get("quote", "")),
                    location=str(ev.get("location", "Main text")),
                    subquestion_id=subquestion_id,
                    supports_claims=[str(x) for x in supports],
                    relevance=str(ev.get("relevance", "high")),
                )
            )

        claims_list: list[Claim] = []
        for i, cl in enumerate(cl_raw):
            raw_imp = str(cl.get("importance", "MEDIUM")).upper()
            if raw_imp not in ["LOW", "MEDIUM", "HIGH", "CRITICAL"]:
                raw_imp = "MEDIUM"

            src_ids = cl.get("source_ids", [sources[0].source_id])
            if not isinstance(src_ids, list):
                src_ids = [str(src_ids)] if src_ids else [sources[0].source_id]

            ev_ids = cl.get("evidence_ids", [evidence_list[0].evidence_id if evidence_list else "ev_001"])
            if not isinstance(ev_ids, list):
                ev_ids = [str(ev_ids)] if ev_ids else []

            claims_list.append(
                Claim(
                    claim_id=str(cl.get("claim_id", f"claim_{i+1:03d}")),
                    statement=str(cl.get("statement", "")),
                    importance=raw_imp,  # type: ignore
                    subquestion_id=subquestion_id,
                    source_ids=[str(s) for s in src_ids],
                    evidence_ids=[str(e) for e in ev_ids],
                    verification_status="unverified",
                )
            )

        return evidence_list, claims_list
