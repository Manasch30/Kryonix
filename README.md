# Kryonix 🧊
## Open-Source Multi-Agent Deep Research & Fact-Verification Engine (Phase 1)

Kryonix is an open-source multi-agent research engine that decomposes open-ended questions into bounded research plans, gathers public evidence, extracts verifiable claims, cross-checks claims against evidentiary snippets, and generates structured, cited reports with explicit uncertainty indicators.

---

## 🏛️ Core Principles (Phase 1)

1. **Evidence-First Architecture:** LLMs are orchestrators, summarizers, and interpreters—not ungrounded sources of truth. Every factual statement must cite verifiable evidence.
2. **Strict 3-Model Limit:** Kryonix achieves multi-agent decomposition across 5 logical roles using only 3 models (Planner/Reporter, Fast Researcher/Extractor, and Independent Verifier).
3. **Bounded Autonomy & Central Budgets:** All operations pass through a thread-safe `BudgetManager`. Hard ceilings on tokens, requests, and wall-clock time prevent runaway spend.
4. **Offline Mock-First Development:** Full test coverage and smoke testing run 100% offline with zero external tokens or network calls in `--mode mock`.

---

## 📂 Repository Structure

```text
kryonix/
├── KRYONIX_PHASE_1_PROJECT_SPEC.md   # Non-negotiable engineering source of truth
├── README.md                          # Project documentation
├── pyproject.toml                     # Python package metadata and dependencies
├── .env.example                       # Reference environment configuration
├── LICENSE                            # MIT License
│
├── docs/
│   ├── architecture.md                # System and agent architecture
│   └── development.md                 # Developer setup and testing guide
│
├── src/kryonix/
│   ├── api/                           # FastAPI server & health endpoints
│   ├── config/                        # Pydantic Settings configuration
│   ├── domain/models/                 # Normalized domain models (Source, Evidence, Claim, etc.)
│   ├── agents/                        # Specialized agents (Planner, Researcher, Evidence, Verifier, Reporter)
│   ├── orchestration/                 # Central ResearchOrchestrator pipeline
│   ├── providers/                     # LLM, Search, and Source Fetch protocols & mock adapters
│   ├── budgets/                       # Centralized BudgetManager enforcing hard ceilings
│   ├── storage/                       # Filesystem persistence for run artifacts
│   └── cli.py                         # CLI entrypoint (`kryonix research ...`)
│
├── tests/
│   ├── unit/                          # Unit tests for domain models, budgets, and mock providers
│   └── integration/                   # End-to-end integration tests & health checks
│
└── scripts/
    └── smoke_test.py                  # Standalone verification smoke test
```

---

## 🚀 Quickstart

### 1. Installation

```bash
# Clone and enter directory
cd /path/to/Kryonix

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -e ".[dev]"
```

### 2. Run Tests

```bash
PYTHONPATH=src pytest -v
```

### 3. Run the Smoke Test

```bash
python scripts/smoke_test.py
```

### 4. CLI Research Command

Run a deterministic, zero-token research run:

```bash
python -m kryonix.cli research "What are the main differences between Approach X and Approach Y?" --mode mock
```

Output:
```text
Kryonix Research Engine [mode=mock, depth=standard]
Question: "What are the main differences between Approach X and Approach Y?"

Planning ✓
Researching ✓
Evidence extraction ✓
Verification ✓
Report generation ✓

Run ID: run_20261003_092311_ee0177

Sources: 2
Claims: 9
Verified: 6
Mixed: 3

Report saved to:
runs/run_20261003_092311_ee0177/report.md
```

### 5. Start the API Server

```bash
uvicorn kryonix.api.app:app --host 0.0.0.0 --port 8000
```

Check health:
```bash
curl http://localhost:8000/health
```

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
| `KRYONIX_DEPTH` | `standard` | `fast`, `standard`, or `deep` |
| `PLANNER_MODEL` | `deepseek-v4-reasoner` | Strong model for planning and report synthesis |
| `RESEARCHER_MODEL` | `deepseek-v4-flash` | Fast model for retrieval and extraction |
| `VERIFIER_MODEL` | `deepseek-v4-verifier` | Independent model for cross-verification |
| `MAX_LLM_CALLS` | `15` | Hard limit on LLM invocations per run |
| `MAX_SEARCH_CALLS` | `12` | Hard limit on search queries per run |
| `MAX_SOURCE_FETCHES`| `20` | Hard limit on source downloads per run |
| `MAX_VERIFICATION_CALLS` | `5` | Hard limit on verification calls |
| `MAX_RUN_SECONDS` | `120` | Wall-clock execution timeout |

---

## 🛡️ License

MIT License. See [LICENSE](LICENSE) for details.
