import io
import httpx
import pytest
from pypdf import PdfWriter
from bs4 import BeautifulSoup
from kryonix.agents.evidence import _extract_hybrid_bm25
from kryonix.agents.reporter import ReportAgent
from kryonix.budgets.manager import BudgetManager
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.services.provenance import check_quote_grounding
from kryonix.providers.base import LLMResponse, UsageInfo
from kryonix.providers.source.http import HttpSourceFetchProvider, _extract_html_text


def test_http_fetcher_extracts_pdf_bytes():
    # Create a real minimal valid PDF via pypdf
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_metadata({"/Title": "Raft vs PBFT Paper"})
    buf = io.BytesIO()
    writer.write(buf)
    pdf_bytes = buf.getvalue()

    fetcher = HttpSourceFetchProvider()
    fake_resp = httpx.Response(
        200,
        content=pdf_bytes,
        headers={"content-type": "application/pdf"},
        request=httpx.Request("GET", "https://arxiv.org/pdf/2401.00001"),
    )
    assert fetcher._is_pdf_response("https://arxiv.org/pdf/2401.00001", fake_resp) is True
    title, text = fetcher._extract_pdf_text(pdf_bytes, fallback_title="fallback")
    assert title == "Raft vs PBFT Paper"
    assert isinstance(text, str)


@pytest.mark.asyncio
async def test_report_agent_grounds_prompt_in_quotes_rationales_and_limitations():
    captured_prompts: list[str] = []

    class _CaptureLLM:
        async def generate(self, messages, *, model, max_tokens=1500, temperature=0.0, tools=None, response_format=None):
            captured_prompts.append(messages[-1].content)
            return LLMResponse(
                content=(
                    "# Research Report: Vector Indexing\n"
                    "## Executive Summary\nSummary [src_1, claim_001]\n"
                    "## Research Question\nQ\n## Scope & Method\nM\n"
                    "## Findings\n### Finding 1 — HNSW\nText [src_1, claim_001]\n"
                    "## Conflicting Evidence\nNone\n## Limitations\nMemory limit [claim_001]\n## Sources\n- [src_1]"
                ),
                model=model,
                usage=UsageInfo(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            )

    sources = [Source(source_id="src_1", url="https://arxiv.org/pdf/2401.00001", canonical_url="https://arxiv.org/pdf/2401.00001", title="DiskANN Paper", source_type="paper")]
    evidence = [Evidence(evidence_id="ev_001", source_id="src_1", quote="DiskANN achieves 95% recall@10 under 64GB RAM budgets.", location="Section 4", subquestion_id="sq-1")]
    claims = [
        Claim(claim_id=f"claim_{i:03d}", statement=f"Claim statement {i}", subquestion_id="sq-1", source_ids=["src_1"], evidence_ids=["ev_001"], verification_status="supported")
        for i in range(1, 7)
    ]
    verifs = [
        VerificationResult(claim_id="claim_001", status="supported", evidence_ids=["ev_001"], reason="Matches Table 2 benchmark.", limitations=["Evaluated only on SIFT-1B dataset"], support_score=0.9)
    ]

    agent = ReportAgent("ReportAgent", "Synthesize", _CaptureLLM(), BudgetManager(), "deepseek-v4.1-flash")
    report = await agent.generate_report("run_1", "Which ANN works best under RAM limits?", sources, evidence, claims, verifs)

    prompt_sent = captured_prompts[0]
    assert "DiskANN achieves 95% recall@10 under 64GB RAM budgets." in prompt_sent
    assert "Matches Table 2 benchmark." in prompt_sent
    assert "Evaluated only on SIFT-1B dataset" in prompt_sent
    assert len(report.findings) == 6
    assert "Evaluated only on SIFT-1B dataset" in report.limitations


def test_html_extractor_preserves_tables_headings_and_inline_stats():
    html = """
    <html><head><title>Consensus Paper</title></head><body><article>
      <h2>Abstract</h2>
      <p>We evaluate Raft and PBFT latency in clusters.</p>
      <h2>Results</h2>
      <p>Raft requires <code>2f+1</code> replicas while PBFT requires <code>3f+1</code> replicas.</p>
      <table class="ltx_equation"><tr><td>E = mc^2</td><td>(1)</td></tr></table>
      <table>
        <caption>Table 1: Measured Latency</caption>
        <tr><th>Protocol</th><th>Quorum</th><th>p99 Latency</th></tr>
        <tr><td>Raft</td><td>2f+1</td><td>4.2 ms</td></tr>
        <tr><td>PBFT</td><td>3f+1</td><td>18.7 ms</td></tr>
      </table>
    </article></body></html>
    """
    title, text = _extract_html_text(BeautifulSoup(html, "html.parser"), max_chars=20000)
    assert title == "Consensus Paper"
    assert "## Results" in text
    assert "Raft requires 2f+1 replicas while PBFT requires 3f+1 replicas." in text
    assert "E = mc^2" not in text
    assert "[TABLE] Table 1: Measured Latency" in text
    assert "| Raft | 2f+1 | 4.2 ms |" in text
    assert "| PBFT | 3f+1 | 18.7 ms |" in text

    # Verbatim quote grounding works directly against extracted table rows
    src = Source(source_id="s1", url="https://arxiv.org/html/1", canonical_url="https://arxiv.org/html/1", title="P", source_type="paper", full_content=text)
    status, score = check_quote_grounding("| PBFT | 3f+1 | 18.7 ms |", src)
    assert status == "verbatim"
    assert score == 1.0


def test_hybrid_bm25_boosts_quantitative_tables():
    filler = "Consensus protocols coordinate distributed nodes over networks. " * 25
    text = (
        filler
        + "\n\n"
        + filler
        + "\n\n[TABLE] Benchmark Results\n| Protocol | Latency | Throughput |\n| Raft | 4.2 ms | 12000 ops/s |\n| PBFT | 18.7 ms | 3100 ops/s |\n\n"
        + filler
    )
    snip = _extract_hybrid_bm25(text, "Raft vs PBFT latency throughput benchmark", max_chars=1600)
    assert "[TABLE] Benchmark Results" in snip
    assert "18.7 ms" in snip


@pytest.mark.asyncio
async def test_report_agent_repairs_mid_sentence_truncation():
    class _TruncatedLLM:
        async def generate(self, messages, *, model, max_tokens=1500, temperature=0.0, tools=None, response_format=None):
            return LLMResponse(
                content=(
                    "# Research Report: Raft vs PBFT\n"
                    "## Executive Summary\nSummary.\n"
                    "## Research Question\nQ\n## Scope & Method\nM\n"
                    "## Findings\n### Finding 1 — Fault model\nHotStuff is positioned as BFT consensus in"
                ),
                model=model,
                usage=UsageInfo(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            )

    sources = [Source(source_id="src_1", url="https://arxiv.org/html/1803.05069", canonical_url="https://arxiv.org/html/1803.05069", title="HotStuff", source_type="paper")]
    evidence = [Evidence(evidence_id="ev_001", source_id="src_1", quote="HotStuff reaches linear complexity.", location="Intro", subquestion_id="sq-1")]
    claims = [Claim(claim_id="claim_001", statement="HotStuff reduces overhead.", subquestion_id="sq-1", source_ids=["src_1"], evidence_ids=["ev_001"], verification_status="supported")]
    verifs = [VerificationResult(claim_id="claim_001", status="supported", evidence_ids=["ev_001"], reason="Confirmed.")]

    agent = ReportAgent("ReportAgent", "Synthesize", _TruncatedLLM(), BudgetManager(), "deepseek-v4.1-flash")
    report = await agent.generate_report("run_t", "Raft vs PBFT", sources, evidence, claims, verifs)

    assert "*(truncated due to output limit)*" in report.markdown_content
    assert "## Conflicting Evidence" in report.markdown_content
    assert "## Limitations" in report.markdown_content
    assert "## Sources" in report.markdown_content
    assert "[src_1]" in report.markdown_content
    assert len(agent.last_warnings) == 1
