// Kryonix Frontend Controller

document.addEventListener("DOMContentLoaded", () => {
  const queryInput = document.getElementById("query-input");
  const btnStartResearch = document.getElementById("btn-start-research");
  const pastRunsSelect = document.getElementById("past-runs-select");
  const activeRunIdEl = document.getElementById("active-run-id");
  const depthSelect = document.getElementById("depth-select");
  const systemStatusPill = document.getElementById("system-status-pill");
  const systemStatusText = document.getElementById("system-status-text");

  const modeMockLabel = document.getElementById("mode-mock-label");
  const modeLiveLabel = document.getElementById("mode-live-label");

  const agentCards = {
    planner: document.getElementById("agent-card-planner"),
    researcher: document.getElementById("agent-card-researcher"),
    evidence: document.getElementById("agent-card-evidence"),
    verifier: document.getElementById("agent-card-verifier"),
    reporter: document.getElementById("agent-card-reporter"),
  };

  const statusBadges = {
    planner: document.getElementById("status-badge-planner"),
    researcher: document.getElementById("status-badge-researcher"),
    evidence: document.getElementById("status-badge-evidence"),
    verifier: document.getElementById("status-badge-verifier"),
    reporter: document.getElementById("status-badge-reporter"),
  };

  const metricBadges = {
    planner: document.getElementById("agent-metric-planner"),
    researcher: document.getElementById("agent-metric-researcher"),
    evidence: document.getElementById("agent-metric-evidence"),
    verifier: document.getElementById("agent-metric-verifier"),
    reporter: document.getElementById("agent-metric-reporter"),
  };

  let currentRunData = null;

  // 1. Initial Health Check
  fetch("/health")
    .then(r => r.json())
    .then(data => {
      systemStatusText.textContent = `${data.app} ${data.version} (${data.models.planner})`;
    })
    .catch(() => {
      systemStatusText.textContent = "Offline";
      systemStatusPill.style.color = "#ef4444";
    });

  // 2. Load Past Runs
  function loadPastRuns(selectRunId = null) {
    fetch("/api/v1/runs")
      .then(r => r.json())
      .then(data => {
        pastRunsSelect.innerHTML = "";
        const runs = data.runs || [];
        if (runs.length === 0) {
          pastRunsSelect.innerHTML = '<option value="">No runs available</option>';
          return;
        }

        runs.forEach((r, idx) => {
          const opt = document.createElement("option");
          opt.value = r.run_id;
          const shortQ = r.question.length > 38 ? r.question.substring(0, 38) + "..." : r.question;
          opt.textContent = `[${r.mode.toUpperCase()}] ${shortQ} (${r.run_id.slice(-6)})`;
          pastRunsSelect.appendChild(opt);
        });

        const targetId = selectRunId || runs[0].run_id;
        pastRunsSelect.value = targetId;
        loadRunDetails(targetId);
      });
  }

  // 3. Load Run Details
  function loadRunDetails(runId) {
    if (!runId) return;
    activeRunIdEl.textContent = "Loading run: " + runId;

    fetch(`/api/v1/runs/${runId}`)
      .then(r => r.json())
      .then(data => {
        currentRunData = data;
        renderRunData(data);
      })
      .catch(err => {
        activeRunIdEl.textContent = "Failed to load: " + err.message;
      });
  }

  // 4. Render Run Data
  function renderRunData(data) {
    const meta = data.metadata || {};
    activeRunIdEl.textContent = `Run ID: ${data.run_id} [${meta.mode || "mock"}]`;

    if (meta.research_question) {
      queryInput.value = meta.research_question;
    }

    Object.keys(agentCards).forEach(key => {
      agentCards[key].classList.remove("running");
      agentCards[key].classList.add("completed");
      statusBadges[key].textContent = "completed";
    });

    const subqCount = data.plan?.subquestions?.length || 0;
    metricBadges.planner.textContent = `${subqCount} subquestions decomposed`;

    const sourcesCount = data.sources?.length || 0;
    metricBadges.researcher.textContent = `${sourcesCount} sources retrieved`;

    const evCount = data.evidence?.length || 0;
    const clCount = data.claims?.length || 0;
    metricBadges.evidence.textContent = `${evCount} snippets & ${clCount} claims`;

    const verifCount = data.verifications?.length || 0;
    const supportedCount = data.verifications?.filter(v => v.status === "supported").length || 0;
    metricBadges.verifier.textContent = `${supportedCount} supported / ${verifCount} verified`;
    metricBadges.reporter.textContent = data.report_markdown ? "Report generated ✓" : "Incomplete";

    document.getElementById("count-verifications").textContent = clCount;
    document.getElementById("count-sources").textContent = sourcesCount;

    renderVerificationMatrix(data.claims || [], data.verifications || [], data.evidence || []);
    renderReport(data.report_markdown || "");
    renderSourcesAndEvidence(data.sources || [], data.evidence || []);
    renderTelemetry(meta.budget_summary || {}, data.execution_log || "");
  }

  function renderVerificationMatrix(claims, verifications, evidence) {
    const container = document.getElementById("claims-verification-container");
    container.innerHTML = "";

    const vMap = {};
    verifications.forEach(v => { vMap[v.claim_id] = v; });

    const evMap = {};
    evidence.forEach(e => { evMap[e.evidence_id] = e; });

    let supported = 0, insufficient = 0, mixed = 0, contradicted = 0;

    claims.forEach(c => {
      const v = vMap[c.claim_id] || {};
      const status = (v.status || c.verification_status || "unverified").toLowerCase();

      if (status === "supported") supported++;
      else if (status === "contradicted") contradicted++;
      else if (status === "mixed") mixed++;
      else insufficient++;

      const card = document.createElement("div");
      card.className = "claim-card";

      let quoteHtml = "";
      const evIds = c.evidence_ids || v.evidence_ids || [];
      if (evIds.length > 0 && evMap[evIds[0]]) {
        const evItem = evMap[evIds[0]];
        quoteHtml = `
          <div class="claim-evidence-box">
            <p class="evidence-quote">"${escapeHtml(evItem.quote)}"</p>
            <div class="evidence-meta">Grounding: ${escapeHtml(evItem.location || "Source Passage")} [${evItem.source_id}]</div>
          </div>
        `;
      }

      card.innerHTML = `
        <div class="claim-card-top">
          <span class="claim-statement">${escapeHtml(c.statement)}</span>
          <span class="badge-verdict badge-${status}">${status}</span>
        </div>
        ${quoteHtml}
        <div class="claim-reason-box">
          <strong>Verifier Assessment:</strong> ${escapeHtml(v.reason || "No reasoning documented")}
        </div>
      `;
      container.appendChild(card);
    });

    document.getElementById("stat-supported-count").textContent = supported;
    document.getElementById("stat-insufficient-count").textContent = insufficient;
    document.getElementById("stat-mixed-count").textContent = mixed;
    document.getElementById("stat-contradicted-count").textContent = contradicted;

    if (claims.length === 0) {
      container.innerHTML = '<div class="empty-state">No claims extracted in this run.</div>';
    }
  }

  function renderReport(markdown) {
    const container = document.getElementById("report-rendered-container");
    if (!markdown) {
      container.innerHTML = '<div class="empty-state">No markdown report produced for this run.</div>';
      return;
    }

    let html = markdown
      .replace(/^### (.*$)/gim, "<h3>$1</h3>")
      .replace(/^## (.*$)/gim, "<h2>$1</h2>")
      .replace(/^# (.*$)/gim, "<h1>$1</h1>")
      .replace(/\*\*(.*?)\*\*/gim, "<strong>$1</strong>")
      .replace(/\*(.*?)\*/gim, "<em>$1</em>")
      .replace(/\[(src_[a-zA-Z0-9_-]+|ev_[a-zA-Z0-9_-]+|claim_[a-zA-Z0-9_-]+)\]/g, '<span class="citation-pill">[$1]</span>')
      .replace(/^\s*-\s*(.*$)/gim, "<li>$1</li>")
      .replace(/(<li>.*<\/li>)/gims, "<ul>$1</ul>")
      .replace(/\n\n+/g, "<p></p>")
      .replace(/\n/g, "<br>");

    container.innerHTML = html;
  }

  function renderSourcesAndEvidence(sources, evidence) {
    const sContainer = document.getElementById("sources-list-container");
    const eContainer = document.getElementById("evidence-list-container");

    sContainer.innerHTML = "";
    eContainer.innerHTML = "";

    sources.forEach(s => {
      const el = document.createElement("div");
      el.className = "source-item";
      el.innerHTML = `
        <div class="source-title">[${s.source_id}] ${escapeHtml(s.title || "Untitled")}</div>
        <a class="source-url" href="${s.url}" target="_blank" rel="noopener">${s.url}</a>
        <div class="source-snippet">${escapeHtml(s.content_snippet || "")}</div>
      `;
      sContainer.appendChild(el);
    });

    evidence.forEach(e => {
      const el = document.createElement("div");
      el.className = "evidence-item";
      el.innerHTML = `
        <div class="source-title">[${e.evidence_id}] from ${e.source_id}</div>
        <div class="evidence-quote">"${escapeHtml(e.quote)}"</div>
        <div class="evidence-meta">Location: ${escapeHtml(e.location || "General passage")}</div>
      `;
      eContainer.appendChild(el);
    });

    if (sources.length === 0) sContainer.innerHTML = '<div class="empty-state">No sources found.</div>';
    if (evidence.length === 0) eContainer.innerHTML = '<div class="empty-state">No evidence extracted.</div>';
  }

  function renderTelemetry(budgetSummary, executionLog) {
    const usage = budgetSummary.usage || {};
    document.getElementById("tel-tokens-in").textContent = (usage.tokens_input || 0).toLocaleString();
    document.getElementById("tel-tokens-out").textContent = (usage.tokens_output || 0).toLocaleString();
    document.getElementById("tel-llm-calls").textContent = `${usage.llm_calls || 0} / 15`;
    document.getElementById("tel-search-calls").textContent = `${usage.search_calls || 0} / 12`;
    document.getElementById("tel-duration").textContent = `${usage.elapsed_seconds || 0}s`;

    const logBody = document.getElementById("terminal-log-body");
    logBody.textContent = executionLog || "No execution.log records found for this run.";
  }

  document.querySelectorAll(".preset-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      queryInput.value = btn.getAttribute("data-query");
    });
  });

  modeMockLabel.addEventListener("click", () => {
    modeMockLabel.classList.add("active");
    modeLiveLabel.classList.remove("active");
    modeMockLabel.querySelector("input").checked = true;
  });

  modeLiveLabel.addEventListener("click", () => {
    modeLiveLabel.classList.add("active");
    modeMockLabel.classList.remove("active");
    modeLiveLabel.querySelector("input").checked = true;
  });

  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));

      btn.classList.add("active");
      const targetTab = btn.getAttribute("data-tab");
      document.getElementById(targetTab).classList.add("active");
    });
  });

  pastRunsSelect.addEventListener("change", () => {
    loadRunDetails(pastRunsSelect.value);
  });

  btnStartResearch.addEventListener("click", async () => {
    const question = queryInput.value.trim();
    if (!question) {
      alert("Please enter a research question.");
      return;
    }

    const selectedMode = document.querySelector('input[name="research-mode"]:checked').value;
    const selectedDepth = depthSelect.value;

    btnStartResearch.disabled = true;
    btnStartResearch.classList.add("loading");
    btnStartResearch.querySelector(".btn-text").textContent = "Researching...";

    const stages = ["planner", "researcher", "evidence", "verifier", "reporter"];
    stages.forEach(st => {
      agentCards[st].classList.remove("completed");
      agentCards[st].classList.remove("running");
      statusBadges[st].textContent = "queued";
    });

    let activeStageIdx = 0;
    agentCards[stages[0]].classList.add("running");
    statusBadges[stages[0]].textContent = "running";

    const stageInterval = setInterval(() => {
      if (activeStageIdx < stages.length - 1) {
        agentCards[stages[activeStageIdx]].classList.remove("running");
        agentCards[stages[activeStageIdx]].classList.add("completed");
        statusBadges[stages[activeStageIdx]].textContent = "done";

        activeStageIdx++;
        agentCards[stages[activeStageIdx]].classList.add("running");
        statusBadges[stages[activeStageIdx]].textContent = "running";
      }
    }, selectedMode === "live" ? 6000 : 900);

    try {
      const resp = await fetch("/api/v1/research", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: question,
          mode: selectedMode,
          depth: selectedDepth,
        }),
      });

      clearInterval(stageInterval);

      if (!resp.ok) {
        const err = await resp.json();
        throw new Error(err.detail || "Research failed");
      }

      const resData = await resp.json();
      loadPastRuns(resData.run_id);

    } catch (e) {
      clearInterval(stageInterval);
      alert("Research error: " + e.message);
    } finally {
      btnStartResearch.disabled = false;
      btnStartResearch.classList.remove("loading");
      btnStartResearch.querySelector(".btn-text").textContent = "Execute Multi-Agent Research";
    }
  });

  const btnTestVerification = document.getElementById("btn-test-verification");
  const labClaimInput = document.getElementById("lab-claim-input");
  const labEvidenceInput = document.getElementById("lab-evidence-input");
  const labVerdictCard = document.getElementById("lab-verdict-card");
  const labVerdictBadge = document.getElementById("lab-verdict-badge");
  const labStatementText = document.getElementById("lab-statement-text");
  const labReasoningText = document.getElementById("lab-reasoning-text");
  const labLimitationsList = document.getElementById("lab-limitations-list");

  btnTestVerification.addEventListener("click", async () => {
    const claim = labClaimInput.value.trim();
    const evidence = labEvidenceInput.value.trim();
    if (!claim || !evidence) {
      alert("Please provide both a claim statement and a grounding evidence quote.");
      return;
    }

    const mode = document.querySelector('input[name="lab-mode"]:checked').value;
    btnTestVerification.disabled = true;
    btnTestVerification.textContent = "Verifying Fact...";

    try {
      const resp = await fetch("/api/v1/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          statement: claim,
          quote: evidence,
          mode: mode,
        }),
      });

      if (!resp.ok) {
        const err = await resp.json();
        throw new Error(err.detail || "Verification failed");
      }

      const verdict = await resp.json();
      labVerdictCard.classList.remove("hidden");

      labVerdictBadge.className = "badge-verdict badge-" + verdict.status.toLowerCase();
      labVerdictBadge.textContent = verdict.status.toUpperCase();

      labStatementText.textContent = verdict.statement;
      labReasoningText.textContent = verdict.reason || "Evaluated by Kryonix Verification Engine";

      labLimitationsList.innerHTML = "";
      const limits = verdict.limitations || [];
      if (limits.length === 0) {
        labLimitationsList.innerHTML = "<li>No boundary conditions or discrepancies identified.</li>";
      } else {
        limits.forEach(l => {
          const li = document.createElement("li");
          li.textContent = l;
          labLimitationsList.appendChild(li);
        });
      }

    } catch (e) {
      alert("Verification lab error: " + e.message);
    } finally {
      btnTestVerification.disabled = false;
      btnTestVerification.textContent = "Evaluate Claim Against Evidence ⚖️";
    }
  });

  document.getElementById("btn-copy-report").addEventListener("click", () => {
    if (!currentRunData?.report_markdown) return;
    navigator.clipboard.writeText(currentRunData.report_markdown)
      .then(() => alert("Report markdown copied to clipboard!"))
      .catch(() => alert("Failed to copy report."));
  });

  document.getElementById("btn-download-report").addEventListener("click", () => {
    if (!currentRunData?.report_markdown) return;
    const blob = new Blob([currentRunData.report_markdown], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `kryonix_report_${currentRunData.run_id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  });

  function escapeHtml(text) {
    if (!text) return "";
    const map = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
    return String(text).replace(/[&<>"']/g, m => map[m]);
  }

  loadPastRuns();
});
