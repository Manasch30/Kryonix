<p align="center">
  <img src="src/kryonix/api/static/kryonix-logo-full.svg" alt="Kryonix Logo" width="160" />
</p>

<h1 align="center">Kryonix</h1>
<p align="center">
  <strong>Bounded Multi-Agent Deep Research, Provenance Graph &amp; Fact-Verification Engine</strong>
</p>

---

Kryonix is a multi-agent deep research and fact-verification engine that extracts a prompt's **core theme and anchor entities**, runs academic-first 2-tier retrieval over open-access repositories and native PDFs, selects dense quantitative evidence and data tables via **Hybrid BM25**, balances claims across subquestions, verifies them sequentially with fail-closed epistemic defaults, builds a deterministic **Claim–Evidence Provenance Graph**, and synthesizes cited reports (with explicit **`Not evidenced`** gaps and comparison tables) scored from **0%–100%**.

---

## ✨ Key Capabilities

- **Core-Theme Planning & Pre-Fetch Entity Gate:** `PlannerAgent` identifies `core_theme` and `3–6` `target_entities` before decomposing bounded subquestions (including a dedicated counter-evidence/limitations subquestion). `ResearchAgent` filters and re-ranks search hits against those anchors *before* downloading sources to reject off-topic drift early.
- **Academic-First 2-Tier Retrieval:** Excludes tertiary sites (`wikipedia.org`, `wikimedia.org`, `britannica.com`, `coursehero.com`, `chegg.com`), queries **OpenAlex** (with optional `OPENALEX_API_KEY` + reconstructed abstracts + PMC/arXiv full-text prioritization), **NIH PubMed Central (`PMC`)**, and **arXiv** (`sortBy=relevance` + keyword overlap gate) concurrently in Tier 1, falling back to **Crossref DOIs + filtered DuckDuckGo** in Tier 2.
- **100k Full-Paper PDF & Structured `[TABLE]` Extraction:** Fetches up to **100,000 characters** per source across clean HTML, native PDFs (`pypdf.PdfReader`), and automatic `arxiv.org/html/ → /pdf/ → /abs/` cascades—converting HTML data tables into `[TABLE]` pipe blocks while pruning layout noise and keeping clean `##` headings.
- **Quantitative Hybrid BM25 (0 LLM Tokens):** Anchors the opening Title/Abstract (`1,000` chars) and scores remaining paragraphs/tables with pure-Python BM25 ($k_1=1.5, b=0.75$), applying boost multipliers to `[TABLE]` blocks (**`×1.35`**, `1,800`-char slice cap) and quantitative statistic paragraphs (**`×1.25`**) before restoring document order.
- **Balanced Claim Routing & Fail-Closed Verification:** Normalizes globally unique `ev_*` / `claim_*` IDs, balances claim selection round-robin across subquestions (`_select_balanced_claims`), verifies in **sequential `<=3`-claim batches**, and strictly defaults unparsed or budget-exhausted claims to `insufficient`.
- **Claim–Evidence Provenance Graph (`graph.json`) & Deterministic Support Score (`0%–100%`):**
  Computes $S(c) = \min(1.0,\; W_{\text{verdict}} + 0.20\bar{g} + W_{\text{corr}} + W_{\text{auth}}) \cdot R(q, c)$ in pure Python:
  - **Verifier Verdict (`+5%` to `+55%`):** `supported` (`55%`), `mixed` (`30%`), `insufficient` (`15%`), `unverified` (`10%`), `contradicted` (`5%`)
  - **Quote Fidelity (`0%` to `+20%`):** Pure-Python `verbatim` (`1.0`) / `partial` / `ungrounded` verification against fetched source text
  - **Supporting Corroboration (`0%` to `+15%`):** `+15%` granted *only* when $\ge 2$ distinct **supporting and grounded** sources back a non-contradicted claim (`+5%` single-source)
  - **Source Authority (`+4%` to `+10%`):** Peer-reviewed papers (`+10%`), academic (`+8%`), documentation (`+7%`), other web (`+4%`)
  - **Question-Relevance Gate ($R(q, c) \in [0.25, 1.0]$):** Penalizes off-topic retrieval/premise mismatches (`off_topic_rate`)
- **Grounded Comparison Synthesis & Warning Transparency:** `ReportAgent` generates cited Markdown comparison tables marking missing cells explicitly as **`Not evidenced`**, recovers cleanly from scratchpad leakage (`_build_structured_fallback`), and surfaces retrieval/parsing/verifier warnings end-to-end (`RunContext.warnings` → `execution.log`, `run_metadata.json`, `## Limitations`, and the UI warning banner).
- **Interactive Web Workspace (`http://localhost:8000`):** Live 5-stage horizontal pipeline diagram, streaming `execution.log`, **Fact-Verification Matrix** & **Interactive Claim Lab** (`POST /api/v1/verify`), hyperlinked `[claim_*]` / `[src_*]` / `[ev_*]` citations, interactive **Provenance Graph** DAG (`tab-graph`), built-in **Guide & Scoring** (`tab-guide`), and optional **`LIVE_ACCESS_KEY`** guard.
- **4 Research Depth Modes & Offline Mock Mode:** `economic` (batched evidence calls), `fast`, `standard`, and `deep`, plus deterministic zero-token `--mode mock` for CI.

---

## 📂 Repository Structure

```text
Kryonix/
├── README.md                              # Project overview & quickstart
├── pyproject.toml                         # Python package metadata and dependencies
├── start.sh                               # One-command web server launcher
├── render.yaml / Procfile / vercel.json   # Optional cloud deployment configs
├── .env.example                           # Reference environment configuration
├── LICENSE                                # MIT License
│
├── docs/
│   ├── architecture.md                    # System and agent architecture
│   └── development.md                     # Developer setup and testing guide
│
├── src/kryonix/
│   ├── api/
│   │   ├── app.py                         # FastAPI server, access guard & REST endpoints
│   │   └── static/                        # Web UI (HTML/CSS/JS + Kryonix SVG logos)
│   ├── config/                            # Pydantic Settings (Gemini / AgentRouter / OpenAlex)
│   ├── domain/
│   │   ├── models/                        # Normalized models (Plan, Source, Evidence, Claim, Run)
│   │   └── services/provenance.py         # Quote grounding, relevance gate, support score & graph
│   ├── agents/                            # Planner, Researcher, Evidence, Verifier, Reporter
│   ├── orchestration/                     # ResearchOrchestrator, balanced claim selection & DEPTH_PROFILES
│   ├── providers/                         # LLM gateways, 2-tier academic search, HTML/PDF source fetcher
│   ├── budgets/                           # Thread-safe BudgetManager enforcing hard ceilings
│   ├── storage/                           # Filesystem persistence for run artifacts & graph.json
│   └── cli.py                             # CLI entrypoint (`kryonix research ...`)
│
├── tests/
│   ├── unit/                              # Unit tests (search, PDF/tables, theme filter, verifier, provenance)
│   └── integration/                       # End-to-end pipeline integration tests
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
pip install -e ".[dev]"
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

Run a deterministic zero-token run or a live comparison run:

```bash
python -m kryonix.cli research "Vector databases vs inverted indexes for RAG" --mode mock --depth standard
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
| `LLM_PROVIDER` | `gemini` | `gemini` or `agentrouter` (OpenAI-compatible gateway) |
| `GEMINI_API_KEY` | — | API key when `LLM_PROVIDER=gemini` |
| `PLANNER_MODEL` / `RESEARCHER_MODEL` / `VERIFIER_MODEL` | `gemini-3.5-flash-lite` | Non-reasoning flash-lite recommended (or `deepseek-v4.1-flash` via AgentRouter) |
| `OPENALEX_API_KEY` | — | Optional free OpenAlex key to avoid shared-IP `HTTP 429` limits |
| `MAX_LLM_CALLS` / `MAX_SEARCH_CALLS` / `MAX_SOURCE_FETCHES` | `15` / `12` / `20` | Hard run ceilings per execution |
| `MAX_VERIFICATION_CALLS` / `MAX_RUN_SECONDS` | `5` / `120` | Verification call limit and wall-clock timeout |
| `LIVE_ACCESS_KEY` | — | Optional passcode protecting `live` mode on public deployments |

---

## 🛡️ License

MIT License. See [LICENSE](LICENSE) for details.
