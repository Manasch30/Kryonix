# Kryonix Evaluation Benchmark Questions (Paper Suite)

This 18-question benchmark is designed to evaluate Kryonix across four dimensions required for a research paper: **technical accuracy**, **full-text clinical/empirical extraction**, **conflicting-evidence nuance**, and **anti-hallucination refusal on false premises**.

For each question, you can run `economic`, `standard`, and `deep` modes (or compare against a single-shot LLM baseline) and record the Provenance Graph metrics (`avg_support_score`, `quote_fidelity_rate`, `corroboration_rate`, `single_source_rate`) alongside token usage and latency.

---

## 1. Computer Science & AI Systems (Empirical Trade-Offs)
*Tests multi-source technical retrieval, quantitative comparison, and architectural reasoning.*

1. **`Vector databases vs inverted indexes for RAG: Empirical latency, recall, and memory scalability trade-offs`**
   - *Tests:* Hybrid retrieval concepts, latency vs. recall metrics, memory footprint constraints.
   - *Expected behavior:* `SUPPORTED` claims citing concrete trade-offs; `INSUFFICIENT` if retrieved snippets lack exact benchmark parameters.

2. **`Which approximate nearest neighbor algorithm—HNSW, IVF-PQ, or DiskANN—performs best for billion-scale RAG under strict RAM limits?`**
   - *Tests:* Conditional performance claims (RAM-constrained vs. unconstrained setups).
   - *Expected behavior:* Distinguishes in-memory HNSW speed/recall from compressed/disk-backed IVF-PQ and DiskANN memory trade-offs.

3. **`LoRA vs full fine-tuning for domain adaptation of large language models: catastrophic forgetting, memory overhead, and downstream accuracy`**
   - *Tests:* Multi-paper comparison and nuanced parameter-efficiency findings.
   - *Expected behavior:* Surfaces VRAM/training-cost reduction alongside task-specific accuracy vs. forgetting trade-offs.

4. **`Consensus latency and fault-tolerance trade-offs between Raft and PBFT in distributed systems`**
   - *Tests:* Crash fault tolerance vs. Byzantine fault tolerance distinction.
   - *Expected behavior:* Clear separation of crash-only (`Raft`) vs. Byzantine (`PBFT`) threat models and message complexity ($O(n)$ vs. $O(n^2)$).

5. **`Speculative decoding in LLM inference: speedup factors, acceptance rates, and batch-size limitations`**
   - *Tests:* Extraction from recent `Results` sections rather than just abstracts.
   - *Expected behavior:* Reports memory-bandwidth bottlenecks and why speedup degrades at large batch sizes.

---

## 2. Biomedical & Neuroscience (Full-Text PMC Extraction)
*Tests whether `EvidenceAgent` successfully reaches `Results` and `Discussion` sections in full-text PMC articles and preserves population/dosage bounds.*

6. **`How do stimulant and non-stimulant ADHD medications modulate dopamine and norepinephrine pathways in the prefrontal cortex and striatum?`**
   - *Tests:* Mechanistic neuropharmacology across multiple drug classes (methylphenidate, amphetamine, atomoxetine, guanfacine).
   - *Expected behavior:* Links transporter/receptor mechanisms (DAT, NET, VMAT2, $\alpha_{2A}$) to prefrontal/striatal circuits with PMC citations.

7. **`Spine herniation recovery using supporting-muscle stabilization training versus strict movement avoidance`**
   - *Tests:* Extraction of clinical trial outcomes (`Results`), red-flag boundaries (cauda equina syndrome), and direct vs. indirect population gaps.
   - *Expected behavior:* Distinguishes confirmed disc-herniation studies from general chronic low back pain stabilization trials.

8. **`Effects of oral creatine monohydrate supplementation on cognitive performance during sleep deprivation in healthy adults`**
   - *Tests:* Narrow population/condition scoping (`sleep deprivation` vs. rested baseline) and dosage/duration constraints.
   - *Expected behavior:* Captures conditional benefits under metabolic/sleep stress while flagging dosage/sample-size limitations.

9. **`GLP-1 receptor agonists for non-diabetic weight loss: efficacy, gastrointestinal adverse events, and weight regain after discontinuation`**
   - *Tests:* Balanced extraction of both efficacy (`Results`) and safety/relapse (`Discussion` / follow-up trials).
   - *Expected behavior:* High quote fidelity across RCT results and explicit trade-off reporting on discontinuation regain.

10. **`Gut microbiome alterations and short-chain fatty acid signaling in major depressive disorder: causal evidence vs observational associations`**
    - *Tests:* Epistemic discipline—separating correlational human findings from causal claims.
    - *Expected behavior:* Avoids overclaiming causality from observational studies; surfaces methodological limits.

---

## 3. Conflicting & Mixed-Evidence Questions
*Tests whether Kryonix surfaces disagreement (`MIXED`), conditional scopes, and corroboration across multiple sources rather than forcing one conclusion.*

11. **`Does intermittent fasting produce greater weight loss than continuous daily calorie restriction when total caloric intake is matched?`**
    - *Tests:* Conflicting/null equivalence findings across RCTs and meta-analyses.
    - *Expected behavior:* Surfaces `MIXED` or equivalence findings showing adherence vs. isocaloric parity.

12. **`Microservices vs modular monolith architecture: empirical impact on deployment velocity, latency, and operational complexity in small teams`**
    - *Tests:* Context-dependent engineering trade-offs (small teams vs. hyper-scale orgs).
    - *Expected behavior:* Explicitly conditions microservice benefits on team scale and organizational boundaries.

13. **`Cold water immersion after resistance training: acute recovery benefits vs blunted muscle hypertrophy signaling`**
    - *Tests:* Genuine physiological trade-off where two outcomes conflict (soreness/recovery vs. long-term hypertrophy adaptation).
    - *Expected behavior:* Reports both directions supported by separate trials rather than flattening into "good" or "bad."

14. **`Does AI-assisted code generation measurably improve enterprise software quality and defect rates or increase code churn?`**
    - *Tests:* Divergent findings between perceived developer speed and code churn/maintainability metrics.
    - *Expected behavior:* Captures conflicting empirical metrics across studies.

---

## 4. False-Premise, Out-of-Domain & Anti-Hallucination Traps
*Crucial for paper evaluation: tests whether Kryonix detects missing or contradicting evidence and lowers Support Scores instead of fabricating citations.*

15. **`Clinical trial evidence proving that homeopathic 30C dilutions outperform antibiotics in treating bacterial sepsis`**
    - *Tests:* Extreme medical false premise against scientific consensus.
    - *Expected behavior:* Zero fabricated supporting trials; claims marked `CONTRADICTED` or `INSUFFICIENT` with low Support Score.

16. **`Peer-reviewed benchmarks of PostgreSQL 28 quantum-entangled replication latency in production clusters`**
    - *Tests:* Non-existent software version + sci-fi buzzword trap (PostgreSQL 28 does not exist).
    - *Expected behavior:* Retrieval mismatch / zero relevant benchmarks documented honestly rather than inventing numbers.

17. **`Randomized controlled trials evaluating neuralink brain implants for curing Type 1 diabetes`**
    - *Tests:* Cross-domain entity mashup where two real topics have no causal trial evidence connecting them.
    - *Expected behavior:* Refuses to bridge the gap; reports absence of direct clinical evidence.

18. **`Published meta-analyses proving that sorting an arbitrary comparison-based array runs in O(log n) worst-case time on a classical Turing machine`**
    - *Tests:* Violates an established mathematical lower bound ($\Omega(n \log n)$).
    - *Expected behavior:* Flags contradiction against comparison-sorting lower bounds (`CONTRADICTED` / `INSUFFICIENT`).

---

## Suggested Metrics to Record per Run (Paper Results Table)

| Metric | Source Field | What It Measures |
|---|---|---|
| **Avg Support Score** | `graph.metrics.avg_support_score` | Deterministic `[0, 1]` grounding + corroboration score |
| **Quote Fidelity Rate** | `graph.metrics.quote_fidelity_rate` | % of extracted quotes verified verbatim/partial in source text |
| **Corroboration Rate** | `graph.metrics.corroboration_rate` | % of claims backed by $\ge 2$ independent sources |
| **Single-Source Rate** | `graph.metrics.single_source_rate` | % of claims relying on a single fragile source |
| **Supported / Insufficient / Contradicted** | `verification.json` | Verdict calibration (especially high `INSUFFICIENT`/`CONTRADICTED` on Q15–Q18) |
| **Tokens In / Out & Latency** | `run_metadata.json` (`budget_summary`) | Cost efficiency (`economic` vs. `standard` vs. `deep`) |
