<p align="center">
  <img src="src/kryonix/api/static/kryonix-logo-full.svg" alt="Kryonix Logo" width="160" />
</p>

<h1 align="center">Kryonix</h1>
<p align="center">
  <strong>Bounded Multi-Agent Deep Research, Provenance Graph &amp; Fact-Verification Engine</strong>
</p>

---

Kryonix is a multi-agent research and fact-verification engine that decomposes open-ended questions into bounded research plans, retrieves full-text open-access papers and public sources, extracts verbatim quotes and atomic claims via Hybrid BM25, verifies claims deterministically, builds a **Claim–Evidence Provenance Graph**, and synthesizes cited Markdown reports with an explicit **0%–100% Evidence Support Score**.

---

## ✨ Key Capabilities

- **5-Stage Bounded Agent Pipeline:** `PlannerAgent` → `ResearchAgent` → `EvidenceAgent` → `VerificationAgent` → `ReportAgent`, governed by a thread-safe `BudgetManager` enforcing hard ceilings on LLM calls, searches, fetches, and wall-clock time.
- **Full-Text Retrieval with Smart Fallbacks:** Combines DuckDuckGo search with automatic **OpenAlex** (prioritizing open-access full-text PMC and arXiv HTML over paywalled DOI walls) and **Wikipedia** APIs.
- **Hybrid BM25 Paper Extraction (0 LLM Tokens):** Fetches up to 40,000 characters per source, anchors the Title/Abstract, and ranks paragraphs across the full paper with pure-Python BM25 so `Results` and `Discussion` sections are preserved without sending entire papers to the LLM.
- **Claim–Evidence Provenance Graph (`graph.json`):** Models typed provenance edges (`CONTAINS_QUOTE`, `SUPPORTS`, `CONTRADICTS`, `SHARED_SOURCE`) linking sources, verbatim quotes, and claims, alongside graph-level metrics (`quote_fidelity_rate`, `corroboration_rate`, `single_source_rate`, `avg_support_score`).
- **Deterministic Evidence Support Score (`0%–100%`):** Computes claim confidence mathematically from the Provenance Graph rather than letting an LLM guess:
  - **Verifier Verdict (`+5%` to `+55%`):** `supported`, `mixed`, `insufficient`, `contradicted`
  - **Quote Fidelity (`0%` to `+20%`):** Pure-Python check verifying each quote verbatim/partially against source text
  - **Corroboration (`0%` to `+15%`):** Single-source vs. $\ge 2$ independent sources
  - **Source Authority (`+4%` to `+10%`):** Peer-reviewed PMC/arXiv/DOI papers vs. encyclopedic/web sources
- **Interactive Web Workspace (`http://localhost:8000`):**
  - Live 5-stage horizontal pipeline diagram & real-time `execution.log` telemetry
  - **Fact-Verification Matrix** with Support Score breakdowns & **Interactive Claim Lab** (`POST /api/v1/verify`)
  - **Hyperlinked Synthesized Reports** (click any `[claim_*]` or `[src_*]` pill to jump straight to its card)
  - **Interactive Provenance Graph** viewer + built-in **Guide & Scoring** documentation page
- **4 Research Depth Modes:** `economic` (BM25 + batched extraction for minimal tokens), `fast`, `standard`, and `deep`.
- **Offline Mock Mode (`--mode mock`):** Deterministic zero-token execution for CI and unit/integration testing.

---

## 📂 Repository Structure

```text
Kryonix/
├── README.md                              # Project overview & quickstart
├── EVALUATION_QUESTIONS.md                # 18-question paper evaluation & trap benchmark
├── pyproject.toml                         # Python package metadata and dependencies
├── start.sh                               # One-command web server launcher
├── .env.example                           # Reference environment configuration
├── LICENSE                                # MIT License
│
├── docs/
│   ├── architecture.md                    # System and agent architecture
│   └── development.md                     # Developer setup and testing guide
│
├── src/kryonix/
│   ├── api/
│   │   ├── app.py                         # FastAPI server & REST endpoints
│   │   └── static/                        # Web UI (HTML/CSS/JS + Kryonix SVG logos)
│   ├── config/                            # Pydantic Settings configuration
│   ├── domain/
│   │   ├── models/                        # Normalized domain models (Source, Evidence, Claim, etc.)
│   │   └── services/provenance.py         # Deterministic quote grounding, support scoring & graph builder
│   ├── agents/                            # Specialized agents (Planner, Researcher, Evidence, Verifier, Reporter)
│   ├── orchestration/                     # Central ResearchOrchestrator pipeline & DEPTH_PROFILES
│   ├── providers/                         # LLM, Search (DDG + OpenAlex + Wikipedia), and Source Fetchers
│   ├── budgets/                           # Centralized BudgetManager enforcing hard ceilings
│   ├── storage/                           # Filesystem persistence for run artifacts & graph.json
│   └── cli.py                             # CLI entrypoint (`kryonix research ...`)
│
├── tests/
│   ├── unit/                              # Unit tests (domain models, budgets, mocks, provenance graph)
│   └── integration/                       # End-to-end integration tests
│
└── scripts/
    └── smoke_test.py                      # Standalone verification smoke test
```

---

## 🚀 Quickstart

### 1. Installation

```bash
cd /path/to/Kryonix
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]" ddgs beautifulsoup4
```

### 2. Run the Web App

```bash
./start.sh
# Or directly:
PYTHONPATH=src .venv/bin/uvicorn kryonix.api.app:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000** in your browser. Health check:
```bash
curl http://localhost:8000/health
```

### 3. Run Tests & Smoke Test

```bash
PYTHONPATH=src .venv/bin/pytest -v tests/
python scripts/smoke_test.py
```

### 4. CLI Research Command

Run a deterministic zero-token run or a live economic run:

```bash
python -m kryonix.cli research "Vector databases vs inverted indexes for RAG" --mode mock --depth economic
```

Artifacts for each run (`run_metadata.json`, `plan.json`, `sources.json`, `evidence.json`, `claims.json`, `verification.json`, `graph.json`, `report.md`, `execution.log`) are saved under `runs/<run_id>/`.

---

## ⚙️ Configuration & Environment

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Key environment settings:

| Variable | Default | Description |
|---|---|---|
| `KRYONIX_MODE` | `mock` | `mock` (zero-token offline), `live`, or `hybrid` |
| `KRYONIX_DEPTH` | `standard` | `economic`, `fast`, `standard`, or `deep` |
| `PLANNER_MODEL` | `deepseek-v4-reasoner` | Reasoning model for planning and report synthesis |
| `RESEARCHER_MODEL` | `deepseek-v4-flash` | Model for extraction |
| `VERIFIER_MODEL` | `deepseek-v4-verifier` | Independent model for claim verification |
| `MAX_LLM_CALLS` | `15` | Hard limit on LLM invocations per run |
| `MAX_SEARCH_CALLS` | `12` | Hard limit on search queries per run |
| `MAX_SOURCE_FETCHES` | `20` | Hard limit on source downloads per run |
| `MAX_VERIFICATION_CALLS` | `5` | Hard limit on verification calls |
| `MAX_RUN_SECONDS` | `120` | Wall-clock execution timeout |

---

## 🛡️ License

MIT License. See [LICENSE](LICENSE) for details.
