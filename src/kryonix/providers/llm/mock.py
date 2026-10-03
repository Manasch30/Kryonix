import json
from typing import Any
from kryonix.providers.base import Message, Tool, LLMResponse, UsageInfo


class MockLLMProvider:
    """Zero-token deterministic mock LLM provider for tests and local development."""

    def __init__(self, latency: float = 0.0):
        self.latency = latency
        self.calls_count = 0

    async def generate(
        self,
        messages: list[Message],
        *,
        model: str,
        max_tokens: int,
        temperature: float = 0.0,
        tools: list[Tool] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.calls_count += 1
        last_message = messages[-1].content if messages else ""
        system_prompt = next((m.content for m in messages if m.role == "system"), "")

        # 1. Planner Agent Detection
        if "research plan" in system_prompt.lower() or "planner agent" in system_prompt.lower() or "subquestions" in last_message.lower():
            content = json.dumps({
                "research_question": "What are the main differences between X and Y?",
                "subquestions": [
                    {
                        "id": "sq-1",
                        "question": "What are the fundamental architectural differences between X and Y?",
                        "priority": "high",
                        "search_strategy": ["architectural differences", "system design"]
                    },
                    {
                        "id": "sq-2",
                        "question": "What are the comparative performance and efficiency benchmarks?",
                        "priority": "high",
                        "search_strategy": ["benchmarks", "token efficiency", "latency comparison"]
                    },
                    {
                        "id": "sq-3",
                        "question": "What are the primary operational limitations and trade-offs of both approaches?",
                        "priority": "medium",
                        "search_strategy": ["operational trade-offs", "known limitations"]
                    }
                ],
                "source_preferences": ["peer-reviewed papers", "official documentation", "primary benchmarks"],
                "max_sources": 8
            }, indent=2)

        # 2. Evidence Extractor Agent Detection
        elif "evidence agent" in system_prompt.lower() or "extract factual claims" in system_prompt.lower():
            content = json.dumps({
                "evidence": [
                    {
                        "evidence_id": "ev_001",
                        "source_id": "src_001",
                        "quote": "Approach X demonstrates 40% lower memory utilization through deterministic bounded task scheduling.",
                        "location": "Section 3.1, Para 2",
                        "subquestion_id": "sq-1",
                        "supports_claims": ["claim_001"],
                        "relevance": "high"
                    },
                    {
                        "evidence_id": "ev_002",
                        "source_id": "src_002",
                        "quote": "Approach Y achieves higher peak throughput in unbounded environments but incurs 2.5x higher token overhead.",
                        "location": "Section 4.4, Table 2",
                        "subquestion_id": "sq-2",
                        "supports_claims": ["claim_002"],
                        "relevance": "high"
                    },
                    {
                        "evidence_id": "ev_003",
                        "source_id": "src_003",
                        "quote": "Independent evaluations report conflicting results regarding error recovery under heavy network partition.",
                        "location": "Page 12, Discussion",
                        "subquestion_id": "sq-3",
                        "supports_claims": ["claim_003"],
                        "relevance": "medium"
                    }
                ],
                "claims": [
                    {
                        "claim_id": "claim_001",
                        "statement": "Approach X achieves 40% lower memory usage via deterministic bounded scheduling.",
                        "importance": "HIGH",
                        "subquestion_id": "sq-1",
                        "source_ids": ["src_001"],
                        "evidence_ids": ["ev_001"]
                    },
                    {
                        "claim_id": "claim_002",
                        "statement": "Approach Y achieves higher peak throughput but consumes 2.5x more token overhead.",
                        "importance": "HIGH",
                        "subquestion_id": "sq-2",
                        "source_ids": ["src_002"],
                        "evidence_ids": ["ev_002"]
                    },
                    {
                        "claim_id": "claim_003",
                        "statement": "Partition fault tolerance yields divergent findings across empirical studies.",
                        "importance": "MEDIUM",
                        "subquestion_id": "sq-3",
                        "source_ids": ["src_003"],
                        "evidence_ids": ["ev_003"]
                    }
                ]
            }, indent=2)

        # 3. Verification Agent Detection
        elif "verification agent" in system_prompt.lower() or "verify whether evidence supports" in system_prompt.lower():
            content = json.dumps({
                "verifications": [
                    {
                        "claim_id": "claim_001",
                        "status": "supported",
                        "evidence_ids": ["ev_001"],
                        "contradicting_evidence_ids": [],
                        "reason": "Directly validated by published benchmark measurements in Section 3.1.",
                        "limitations": ["Restricted to workloads matching the benchmark profile."]
                    },
                    {
                        "claim_id": "claim_002",
                        "status": "supported",
                        "evidence_ids": ["ev_002"],
                        "contradicting_evidence_ids": [],
                        "reason": "Grounded by empirical comparison in Section 4.4 Table 2.",
                        "limitations": []
                    },
                    {
                        "claim_id": "claim_003",
                        "status": "mixed",
                        "evidence_ids": ["ev_003"],
                        "contradicting_evidence_ids": [],
                        "reason": "Disagreements between independent lab replications.",
                        "limitations": ["Insufficient data from distributed multi-region deployments."]
                    }
                ]
            }, indent=2)

        # 4. Report Agent Detection
        elif "report agent" in system_prompt.lower() or "synthesize verified material" in system_prompt.lower():
            content = """# Research Report: Comparative Analysis of Approach X vs Approach Y

## Executive Summary
This report analyzes the structural and operational distinctions between Approach X and Approach Y based on collected public evidence and multi-agent claim verification. Evidence indicates that Approach X prioritizes bounded execution and resource efficiency [src_001], while Approach Y prioritizes peak throughput at the expense of higher token and compute overhead [src_002].

## Research Question
What are the main differences between X and Y?

## Scope & Method
The investigation evaluated architectural design, resource utilization, and operational resilience across 4 normalized sources and 3 extracted factual claims. Verification utilized independent cross-examination against evidentiary snippets.

## Findings

### Finding 1 — Architectural & Resource Efficiency
Approach X achieves approximately 40% reduced memory footprint through deterministic bounded task scheduling [src_001, ev_001]. This is verified with high confidence.

### Finding 2 — Throughput & Overhead Trade-offs
Approach Y achieves higher peak throughput in unbounded concurrency regimes, but incurs 2.5x higher token consumption overhead [src_002, ev_002].

## Conflicting Evidence
Empirical resilience during network partition displays mixed findings across testbeds [src_003, ev_003]. One study notes degradation while another reports graceful queuing.

## Limitations
- Benchmark evaluations reflect synthetic laboratory workloads.
- Long-term operational drift over months was unmeasured in the reviewed literature.

## Sources
- [src_001] Official Architectural Specification (2026) — https://docs.official.org/arch
- [src_002] Comparative Systems Benchmark (ACM 2026) — https://arxiv.org/abs/2601.0001
- [src_003] Distributed Systems Resilience Review (2025) — https://reputable-journal.org/resilience
"""

        else:
            content = json.dumps({"status": "ok", "message": "Generic mock response"})

        tokens = max(10, len(content) // 4)
        return LLMResponse(
            content=content,
            model=model,
            usage=UsageInfo(
                prompt_tokens=120,
                completion_tokens=tokens,
                total_tokens=120 + tokens,
            ),
        )
