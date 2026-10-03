# Kryonix Architecture Guide

## Phase 1 Research Flow

```text
User Question
     │
     ▼
[ResearchOrchestrator]
     │
     ├── 1. PlannerAgent (Decomposes question into 3-5 bounded subquestions)
     │
     ├── 2. ResearchAgent (Queries search provider, deduplicates URLs, retrieves sources)
     │
     ├── 3. EvidenceAgent (Extracts verifiable quotes, locations, and atomic claims)
     │
     ├── 4. VerificationAgent (Evaluates claims against evidence snippets: supported/mixed/insufficient)
     │
     └── 5. ReportAgent (Synthesizes cited markdown report with uncertainty and limitations)
```

## Budget Manager & Hard Ceilings

Every agent operation checks and pre-reserves budget before invoking external providers:
- `reserve("llm")`
- `reserve("search")`
- `reserve("source_fetch")`
- `reserve("verification")`

When any limit is reached, execution gracefully degrades and completes without failing the entire run.
