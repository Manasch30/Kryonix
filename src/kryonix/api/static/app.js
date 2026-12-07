document.addEventListener("DOMContentLoaded", () => {
  // Elements
  const queryInput = document.getElementById("query-input");
  const btnStartResearch = document.getElementById("btn-start-research");
  const depthSelect = document.getElementById("depth-select");
  const pastRunsSelect = document.getElementById("past-runs-select");
  const modeMockLabel = document.getElementById("mode-mock-label");
  const modeLiveLabel = document.getElementById("mode-live-label");
  const accessKeyInput = document.getElementById("live-access-key-input");

  let requiresLivePasscode = false;
  if (accessKeyInput) {
    const savedKey = sessionStorage.getItem("kryonix_live_key");
    if (savedKey) accessKeyInput.value = savedKey;
    accessKeyInput.addEventListener("input", () => {
      sessionStorage.setItem("kryonix_live_key", accessKeyInput.value);
    });
  }

  async function checkBackendHealth() {
    try {
      const res = await fetch("/health");
      if (!res.ok) return;
      const health = await res.json();
      requiresLivePasscode = Boolean(health.requires_live_passcode);
      if (accessKeyInput) {
        accessKeyInput.classList.toggle("hidden", !requiresLivePasscode);
      }
    } catch (e) {
      console.warn("Health check failed:", e);
    }
  }

  const progressBanner = document.getElementById("live-progress-banner");
  const bannerStageText = document.getElementById("banner-stage-text");
  const bannerDetailText = document.getElementById("banner-detail-text");

  const agentCards = {
    planner: document.getElementById("agent-card-planner"),
    researcher: document.getElementById("agent-card-researcher"),
    evidence: document.getElementById("agent-card-evidence"),
    verifier: document.getElementById("agent-card-verifier"),
    reporter: document.getElementById("agent-card-reporter"),
  };

  const statusBadges = {
    planner: document.getElementById("status-planner"),
    researcher: document.getElementById("status-researcher"),
    evidence: document.getElementById("status-evidence"),
    verifier: document.getElementById("status-verifier"),
    reporter: document.getElementById("status-reporter"),
  };

  let currentRunData = null;
  let activePollInterval = null;

  // Load Past Runs List into dropdown
  async function loadPastRuns(selectRunId = null) {
    try {
      const res = await fetch("/api/v1/runs");
      const data = await res.json();
      pastRunsSelect.innerHTML = '<option value="">Select past research run...</option>';

      if (data.runs && data.runs.length > 0) {
        data.runs.forEach(r => {
          const opt = document.createElement("option");
          opt.value = r.run_id;
          const qSnippet = r.question ? (r.question.length > 45 ? r.question.substring(0, 45) + "..." : r.question) : r.run_id;
          opt.textContent = `[${r.mode.toUpperCase()}] ${qSnippet}`;
          pastRunsSelect.appendChild(opt);
        });

        if (selectRunId) {
          pastRunsSelect.value = selectRunId;
          loadRunDetails(selectRunId);
        }
      }
    } catch (e) {
      console.error("Failed to load past runs", e);
    }
  }

  // Load Run Details
  async function loadRunDetails(runId) {
    if (!runId) return;
    try {
      const res = await fetch(`/api/v1/runs/${runId}`);
      if (!res.ok) throw new Error("Could not fetch run details");
      const data = await res.json();
      currentRunData = data;

      // Update UI Views
      renderRunWarnings(data.metadata || {});
      renderVerificationMatrix(data.claims || [], data.verifications || []);
      renderReportMarkdown(data.report_markdown, data.metadata);
      renderSourcesAndEvidence(data.sources || [], data.evidence || []);
      renderProvenanceGraph(data.graph || { nodes: [], edges: [], metrics: {} });
      renderTelemetry(data.metadata?.budget_summary || {}, data.execution_log || "");

      // Highlight all stages completed
      const stages = ["planner", "researcher", "evidence", "verifier", "reporter"];
      stages.forEach(st => {
        agentCards[st].className = "pipeline-step-card completed";
        statusBadges[st].className = "agent-status-badge badge-done";
        statusBadges[st].textContent = "done";
      });

    } catch (e) {
      console.error("Error loading run details:", e);
    }
  }

  function renderVerificationMatrix(claims, verifications) {
    const container = document.getElementById("claims-verification-container");
    container.innerHTML = "";

    const verifMap = {};
    verifications.forEach(v => {
      verifMap[v.claim_id] = v;
    });

    let counts = { supported: 0, insufficient: 0, mixed: 0, contradicted: 0 };

    claims.forEach(c => {
      const v = verifMap[c.claim_id] || {
        status: c.verification_status || "insufficient",
        reason: "No explicit verification verdict returned.",
        limitations: [],
      };

      const st = (v.status || "insufficient").toLowerCase();
      if (counts[st] !== undefined) counts[st]++;

      const card = document.createElement("div");
      card.className = `claim-card status-border-${st}`;
      card.id = `ref-${c.claim_id}`;

      const limitsHtml = (v.limitations && v.limitations.length > 0)
        ? `<div class="claim-limitations"><strong>Limitations / Discrepancies:</strong> ${v.limitations.map(l => escapeHtml(l)).join("; ")}</div>`
        : "";

      const scoreVal = typeof v.support_score === "number" && v.support_score > 0
        ? v.support_score
        : (typeof c.confidence === "number" ? c.confidence : 0);
      const scorePct = Math.round(scoreVal * 100);
      const scoreTier = scorePct >= 75 ? "high" : scorePct >= 45 ? "medium" : "low";
      const bd = v.score_breakdown || {};
      const relNote = typeof bd.question_relevance === "number" && bd.question_relevance < 1
        ? `<span>Relevance Gate: ×${Math.round(bd.question_relevance * 100)}%${bd.question_relevance <= 0.25 ? " (Off-Topic)" : ""}</span>`
        : "";
      const breakdownHtml = Object.keys(bd).length > 0
        ? `<div class="score-breakdown">
            <span>Verdict: +${Math.round((bd.verdict_base || 0) * 100)}%</span>
            <span>Quote Match: +${Math.round((bd.quote_grounding || 0) * 100)}%</span>
            <span>Corroboration: +${Math.round((bd.corroboration || 0) * 100)}%</span>
            <span>Authority: +${Math.round((bd.source_authority || 0) * 100)}%</span>
            ${relNote}
          </div>`
        : "";

      card.innerHTML = `
        <div class="claim-card-header">
          <div class="claim-id-badge">${escapeHtml(c.claim_id)}</div>
          <div class="claim-badges-right">
            <span class="support-score-pill score-${scoreTier}" title="Deterministic Evidence Support Score">
              Support: ${scorePct}%
            </span>
            <span class="badge-verdict badge-${st}">${st.toUpperCase()}</span>
          </div>
        </div>
        <div class="claim-statement">"${escapeHtml(c.statement)}"</div>
        <div class="claim-reasoning">
          <strong>Verification Assessment:</strong> ${escapeHtml(v.reason || "Evaluated by verification agent.")}
        </div>
        ${breakdownHtml}
        ${limitsHtml}
      `;
      container.appendChild(card);
    });

    document.getElementById("stat-supported-count").textContent = counts.supported;
    document.getElementById("stat-insufficient-count").textContent = counts.insufficient;
    document.getElementById("stat-mixed-count").textContent = counts.mixed;
    document.getElementById("stat-contradicted-count").textContent = counts.contradicted;
    document.getElementById("count-verifications").textContent = claims.length;

    if (claims.length === 0) {
      container.innerHTML = '<div class="empty-state">No claims found in this research run.</div>';
    }
  }

  function renderRunWarnings(meta) {
    const banner = document.getElementById("run-warnings-banner");
    if (!banner) return;
    const warnings = Array.isArray(meta?.warnings) ? meta.warnings.slice() : [];
    if (meta?.error_message) {
      warnings.unshift(`Run failed: ${meta.error_message}`);
    }
    if (!warnings.length) {
      banner.classList.add("hidden");
      banner.innerHTML = "";
      return;
    }
    const itemsHtml = warnings.map(w => `<li>${escapeHtml(w)}</li>`).join("");
    banner.innerHTML = `
      <div class="warnings-header">
        <span class="warnings-badge">⚠ ${warnings.length} Pipeline Diagnostic${warnings.length > 1 ? "s" : ""}</span>
        <span class="warnings-subtitle">Retrieval, parsing, or fallback gaps surfaced for this run</span>
      </div>
      <ul class="warnings-list">${itemsHtml}</ul>
    `;
    banner.classList.remove("hidden");
  }

  function formatInlineMarkdown(safeText) {
    return safeText
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.*?)\*/g, '<em>$1</em>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\b((?:src|claim|ev)_[a-zA-Z0-9_-]+)\b/g, (match) => {
        const kind = match.startsWith("claim_") ? "claim" : match.startsWith("src_") ? "src" : "ev";
        return `<a href="#ref-${match}" class="citation-tag citation-link citation-${kind}" data-ref-id="${match}" title="Jump to ${match}">${match}</a>`;
      });
  }

  function renderPipeTableHtml(pipeLines, captionText = "") {
    const parsedRows = pipeLines
      .map(line => line.trim())
      .filter(line => line.startsWith("|"))
      .filter(line => !/^\|[\s:|-]+\|?$/.test(line))
      .map(line =>
        line
          .replace(/^\|/, "")
          .replace(/\|$/, "")
          .split("|")
          .map(cell => cell.trim())
      );

    if (!parsedRows.length) return "";
    const [headerRow, ...bodyRows] = parsedRows;
    const capHtml = captionText ? `<caption class="md-table-caption">${formatInlineMarkdown(escapeHtml(captionText))}</caption>` : "";
    const theadHtml = `<thead><tr>${headerRow.map(c => `<th scope="col">${formatInlineMarkdown(escapeHtml(c))}</th>`).join("")}</tr></thead>`;
    const tbodyHtml = bodyRows.length
      ? `<tbody>${bodyRows.map(row => `<tr>${row.map(c => `<td>${formatInlineMarkdown(escapeHtml(c))}</td>`).join("")}</tr>`).join("")}</tbody>`
      : "";
    return `<div class="md-table-wrap">${`<table class="md-table">${capHtml}${theadHtml}${tbodyHtml}</table>`}</div>`;
  }

  function renderReportMarkdown(markdown, meta) {
    const container = document.getElementById("report-rendered-container");
    if (!markdown) {
      container.innerHTML = '<div class="empty-state">No report available for this run.</div>';
      return;
    }

    const lines = markdown.replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const rawLine = lines[i];
      const trimmed = rawLine.trim();
      if (!trimmed) {
        i += 1;
        continue;
      }

      if (/^#{1,4}\s+/.test(trimmed)) {
        const level = trimmed.match(/^(#{1,4})/)[1].length;
        const content = formatInlineMarkdown(escapeHtml(trimmed.replace(/^#{1,4}\s+/, "")));
        const tag = `h${Math.min(level, 4)}`;
        out.push(`<${tag} class="report-h${Math.min(level, 3)}">${content}</${tag}>`);
        i += 1;
        continue;
      }

      if (trimmed.startsWith("|") && trimmed.includes("|", 1)) {
        const tableLines = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          tableLines.push(lines[i]);
          i += 1;
        }
        out.push(renderPipeTableHtml(tableLines));
        continue;
      }

      if (/^[-*]\s+/.test(trimmed)) {
        const listItems = [];
        while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
          const itemText = lines[i].trim().replace(/^[-*]\s+/, "");
          listItems.push(`<li>${formatInlineMarkdown(escapeHtml(itemText))}</li>`);
          i += 1;
        }
        out.push(`<ul class="report-list">${listItems.join("")}</ul>`);
        continue;
      }

      const paraLines = [];
      while (
        i < lines.length &&
        lines[i].trim() !== "" &&
        !/^#{1,4}\s+/.test(lines[i].trim()) &&
        !/^[-*]\s+/.test(lines[i].trim()) &&
        !(lines[i].trim().startsWith("|") && lines[i].trim().includes("|", 1))
      ) {
        paraLines.push(formatInlineMarkdown(escapeHtml(lines[i].trim())));
        i += 1;
      }
      if (paraLines.length) {
        out.push(`<p>${paraLines.join("<br>")}</p>`);
      }
    }

    container.innerHTML = `<div class="markdown-article">${out.join("")}</div>`;
  }

  function renderSourcesAndEvidence(sources, evidence) {
    const sContainer = document.getElementById("sources-list-container");
    const eContainer = document.getElementById("evidence-list-container");
    sContainer.innerHTML = "";
    eContainer.innerHTML = "";

    document.getElementById("count-sources").textContent = sources.length;

    sources.forEach(s => {
      const el = document.createElement("div");
      el.className = "source-card";
      el.id = `ref-${s.source_id}`;
      el.innerHTML = `
        <div class="source-header">
          <span class="source-tag">${escapeHtml(s.source_id)}</span>
          <span class="source-type">${escapeHtml(s.source_type || "web")}</span>
        </div>
        <div class="source-title"><a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.title || s.url)}</a></div>
        <div class="source-snippet">${escapeHtml(s.content_snippet || (s.full_content ? s.full_content.substring(0, 160) + '...' : 'No snippet'))}</div>
      `;
      sContainer.appendChild(el);
    });

    const seenEvIds = {};
    evidence.forEach(ev => {
      const el = document.createElement("div");
      el.className = "evidence-card";
      seenEvIds[ev.evidence_id] = (seenEvIds[ev.evidence_id] || 0) + 1;
      const domId = seenEvIds[ev.evidence_id] === 1 ? ev.evidence_id : `${ev.evidence_id}__${ev.source_id}`;
      el.id = `ref-${domId}`;
      const safeSrcId = escapeHtml(ev.source_id);
      const gs = (ev.grounded_status || "unchecked").toLowerCase();
      const gsLabelMap = {
        verbatim: "✓ Verbatim in Source",
        partial: "≈ Partial Match",
        ungrounded: "⚠ Ungrounded Quote",
        unchecked: "Unchecked",
      };
      const gsLabel = gsLabelMap[gs] || gs;
      const quoteRaw = String(ev.quote || "");
      const quoteLines = quoteRaw.split("\n");
      const pipeQuoteLines = quoteLines.filter(l => l.trim().startsWith("|") && l.trim().includes("|", 1));
      let quoteHtml;
      if (pipeQuoteLines.length > 0) {
        const captionPart = quoteLines
          .filter(l => !l.trim().startsWith("|"))
          .map(l => l.replace(/^\[TABLE\]\s*/i, "").trim())
          .filter(Boolean)
          .join(" ");
        quoteHtml = `<div class="evidence-quote evidence-quote-table">${renderPipeTableHtml(pipeQuoteLines, captionPart)}</div>`;
      } else {
        quoteHtml = `<blockquote class="evidence-quote">"${escapeHtml(quoteRaw)}"</blockquote>`;
      }

      el.innerHTML = `
        <div class="evidence-header">
          <span class="evidence-tag">${escapeHtml(ev.evidence_id)}</span>
          <span class="grounding-badge ground-${escapeHtml(gs)}">${escapeHtml(gsLabel)}</span>
          <a href="#ref-${safeSrcId}" class="evidence-source citation-link" data-ref-id="${safeSrcId}" title="Jump to ${safeSrcId}">${safeSrcId}</a>
        </div>
        ${quoteHtml}
        <div class="evidence-meta">Location: ${escapeHtml(ev.location || "Main Text")}</div>
      `;
      eContainer.appendChild(el);
    });

    if (sources.length === 0) sContainer.innerHTML = '<div class="empty-state">No sources found.</div>';
    if (evidence.length === 0) eContainer.innerHTML = '<div class="empty-state">No evidence extracted.</div>';
  }

  function renderProvenanceGraph(graph) {
    const container = document.getElementById("provenance-graph-container");
    const nodes = graph?.nodes || [];
    const edges = graph?.edges || [];
    const metrics = graph?.metrics || {};

    document.getElementById("count-graph-nodes").textContent = nodes.length;
    document.getElementById("graph-avg-score").textContent = `${Math.round((metrics.avg_support_score || 0) * 100)}%`;
    document.getElementById("graph-quote-fidelity").textContent = `${Math.round((metrics.quote_fidelity_rate || 0) * 100)}%`;
    document.getElementById("graph-corroboration").textContent = `${Math.round((metrics.corroboration_rate || 0) * 100)}%`;
    document.getElementById("graph-edges-count").textContent = edges.length;

    if (nodes.length === 0) {
      container.innerHTML = '<div class="empty-state">No provenance graph available for this run.</div>';
      return;
    }

    const srcNodes = nodes.filter(n => n.kind === "source");
    const evNodes = nodes.filter(n => n.kind === "evidence");
    const clNodes = nodes.filter(n => n.kind === "claim");

    const rowH = 68;
    const padY = 48;
    const maxRows = Math.max(srcNodes.length, evNodes.length, clNodes.length, 1);
    const svgH = Math.max(380, maxRows * rowH + padY * 2);
    const svgW = 1040;
    const colX = { source: 28, evidence: 375, claim: 725 };
    const boxW = 285;
    const boxH = 52;

    const pos = {};
    const layoutColumn = (list, x) => {
      const totalH = list.length * rowH;
      const startY = Math.max(padY, (svgH - totalH) / 2 + 12);
      list.forEach((n, idx) => {
        pos[n.id] = { x, y: startY + idx * rowH, node: n };
      });
    };
    layoutColumn(srcNodes, colX.source);
    layoutColumn(evNodes, colX.evidence);
    layoutColumn(clNodes, colX.claim);

    let edgesSvg = "";
    edges.forEach(e => {
      const p1 = pos[e.source];
      const p2 = pos[e.target];
      if (!p1 || !p2) return;

      if (e.relation === "SHARED_SOURCE") {
        // Arc along the right edge between co-sourced claims
        const xR = p1.x + boxW;
        const y1 = p1.y + boxH / 2;
        const y2 = p2.y + boxH / 2;
        const ctrlX = xR + 36;
        edgesSvg += `<path class="pg-edge pg-edge-shared" data-src="${escapeHtml(e.source)}" data-dst="${escapeHtml(e.target)}" d="M ${xR} ${y1} C ${ctrlX} ${y1}, ${ctrlX} ${y2}, ${xR} ${y2}" />`;
        return;
      }

      const x1 = p1.x + boxW;
      const y1 = p1.y + boxH / 2;
      const x2 = p2.x;
      const y2 = p2.y + boxH / 2;
      const mx = (x1 + x2) / 2;
      const relClass = e.relation === "CONTRADICTS" ? "pg-edge-contradicts" : e.relation === "SUPPORTS" ? "pg-edge-supports" : "pg-edge-contains";
      edgesSvg += `<path class="pg-edge ${relClass}" data-src="${escapeHtml(e.source)}" data-dst="${escapeHtml(e.target)}" d="M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}" />`;
    });

    let nodesHtml = "";
    const renderNodeCard = (n) => {
      const p = pos[n.id];
      if (!p) return "";
      let badgeText = n.id;
      let extraClass = `pg-node-${n.kind}`;
      let subtitle = n.label || "";
      if (n.kind === "evidence") {
        badgeText = `${n.display_id || n.id} · ${n.grounded_status || "unchecked"}`;
        extraClass += ` pg-ground-${n.grounded_status || "unchecked"}`;
      } else if (n.kind === "claim") {
        const pct = Math.round((n.support_score || 0) * 100);
        badgeText = `${n.id} · ${(n.status || "").toUpperCase()} · ${pct}%`;
        extraClass += ` pg-status-${n.status || "insufficient"}`;
      }
      return `
        <div class="pg-node ${extraClass}" data-node-id="${escapeHtml(n.id)}"
             style="left:${p.x}px; top:${p.y}px; width:${boxW}px; height:${boxH}px;"
             title="${escapeHtml(n.statement || n.quote || n.title || n.label || "")}">
          <div class="pg-node-id">${escapeHtml(badgeText)}</div>
          <div class="pg-node-label">${escapeHtml(subtitle)}</div>
        </div>
      `;
    };
    nodes.forEach(n => { nodesHtml += renderNodeCard(n); });

    container.innerHTML = `
      <div class="pg-canvas" style="width:${svgW}px; height:${svgH}px;">
        <div class="pg-col-header" style="left:${colX.source}px;">SOURCES (${srcNodes.length})</div>
        <div class="pg-col-header" style="left:${colX.evidence}px;">QUOTES (${evNodes.length})</div>
        <div class="pg-col-header" style="left:${colX.claim}px;">CLAIMS & SUPPORT SCORE (${clNodes.length})</div>
        <svg class="pg-svg" width="${svgW}" height="${svgH}" viewBox="0 0 ${svgW} ${svgH}">
          ${edgesSvg}
        </svg>
        ${nodesHtml}
      </div>
    `;

    // Interactive hover highlighting + click to jump to full card
    const canvas = container.querySelector(".pg-canvas");
    const allNodes = canvas.querySelectorAll(".pg-node");
    const allEdges = canvas.querySelectorAll(".pg-edge");

    allNodes.forEach(nodeEl => {
      const nid = nodeEl.getAttribute("data-node-id");
      nodeEl.addEventListener("mouseenter", () => {
        const connected = new Set([nid]);
        allEdges.forEach(edgeEl => {
          const s = edgeEl.getAttribute("data-src");
          const d = edgeEl.getAttribute("data-dst");
          if (s === nid || d === nid) {
            edgeEl.classList.add("active");
            connected.add(s);
            connected.add(d);
          } else {
            edgeEl.classList.add("dimmed");
          }
        });
        allNodes.forEach(other => {
          if (!connected.has(other.getAttribute("data-node-id"))) {
            other.classList.add("dimmed");
          }
        });
      });

      nodeEl.addEventListener("mouseleave", () => {
        allEdges.forEach(e => e.classList.remove("active", "dimmed"));
        allNodes.forEach(n => n.classList.remove("dimmed"));
      });

      nodeEl.addEventListener("click", () => {
        jumpToReference(nid);
      });
    });
  }

  function renderTelemetry(budgetSummary, executionLog) {
    const usage = budgetSummary.usage || {};
    const limits = budgetSummary.limits || {};
    document.getElementById("tel-tokens-in").textContent = (usage.tokens_input || 0).toLocaleString();
    document.getElementById("tel-tokens-out").textContent = (usage.tokens_output || 0).toLocaleString();
    document.getElementById("tel-llm-calls").textContent = `${usage.llm_calls || 0} / ${limits.max_llm_calls || 15}`;
    document.getElementById("tel-search-calls").textContent = `${usage.search_calls || 0} / ${limits.max_search_calls || 12}`;
    document.getElementById("tel-duration").textContent = `${usage.elapsed_seconds || 0}s`;

    const logBody = document.getElementById("terminal-log-body");
    logBody.textContent = executionLog || "Awaiting execution records...";
  }

  // Sync pipeline budget badge with selected research depth mode
  const budgetBadge = document.getElementById("budget-ceiling-badge");
  const DEPTH_BADGE_LABELS = {
    economic: "Economic Profile: 3 Subq · ~5 LLM Calls · BM25 Batched",
    fast: "Fast Profile: 2 Subq · ≤2 Sources · Rapid Scan",
    standard: "Standard Profile: 4 Subq · ≤8 Sources · Hybrid BM25",
    deep: "Deep Profile: 5 Subq · ≤10 Sources · Comprehensive BM25",
  };
  function updateBudgetBadge(depth) {
    if (!budgetBadge) return;
    budgetBadge.textContent = DEPTH_BADGE_LABELS[depth] || DEPTH_BADGE_LABELS.standard;
  }
  if (depthSelect) {
    updateBudgetBadge(depthSelect.value);
    depthSelect.addEventListener("change", () => updateBudgetBadge(depthSelect.value));
  }

  // Mode switchers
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

  function activateTab(tabId) {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
    const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    const pane = document.getElementById(tabId);
    if (btn) btn.classList.add("active");
    if (pane) pane.classList.add("active");

    document.querySelectorAll(".nav-pill").forEach(pill => {
      const target = pill.getAttribute("data-nav-target");
      pill.classList.toggle("active", target === tabId);
    });
  }

  // Header nav pill routing
  document.querySelectorAll(".nav-pill").forEach(pill => {
    pill.addEventListener("click", () => {
      const target = pill.getAttribute("data-nav-target");
      if (target === "workspace") {
        document.querySelectorAll(".nav-pill").forEach(p => p.classList.remove("active"));
        pill.classList.add("active");
        window.scrollTo({ top: 0, behavior: "smooth" });
        return;
      }
      activateTab(target);
      const resultsEl = document.querySelector(".results-container");
      if (resultsEl) resultsEl.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  // Collapsible pipeline cards for extra reading room
  const togglePipelineBtn = document.getElementById("btn-toggle-pipeline");
  const pipelineSection = document.getElementById("pipeline-section");
  if (togglePipelineBtn && pipelineSection) {
    togglePipelineBtn.addEventListener("click", () => {
      const collapsed = pipelineSection.classList.toggle("collapsed");
      togglePipelineBtn.textContent = collapsed ? "Expand" : "Collapse";
      togglePipelineBtn.setAttribute("aria-expanded", String(!collapsed));
    });
  }

  function jumpToReference(refId) {
    if (!refId) return;
    const targetTab = refId.startsWith("claim_") ? "tab-verification" : "tab-sources";
    activateTab(targetTab);

    requestAnimationFrame(() => {
      const targetEl = document.getElementById(`ref-${refId}`);
      if (!targetEl) return;
      targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
      targetEl.classList.remove("ref-highlight");
      void targetEl.offsetWidth; // restart CSS animation on repeated clicks
      targetEl.classList.add("ref-highlight");
      setTimeout(() => targetEl.classList.remove("ref-highlight"), 2200);
    });
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest(".citation-link");
    if (!link) return;
    e.preventDefault();
    jumpToReference(link.getAttribute("data-ref-id"));
  });

  // Tab navigation
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      activateTab(btn.getAttribute("data-tab"));
    });
  });

  pastRunsSelect.addEventListener("change", () => {
    loadRunDetails(pastRunsSelect.value);
  });

  function updateAgentStageUI(stage) {
    const stages = ["planner", "researcher", "evidence", "verifier", "reporter"];
    const stageMap = {
      "planning": 0,
      "researching": 1,
      "extracting": 2,
      "evidence_extraction": 2,
      "verifying": 3,
      "verification": 3,
      "reporting": 4,
      "report_generation": 4,
      "completed": 5,
    };

    const currentIdx = stageMap[stage] !== undefined ? stageMap[stage] : 0;

    stages.forEach((st, idx) => {
      if (idx < currentIdx) {
        agentCards[st].className = "pipeline-step-card completed";
        statusBadges[st].className = "agent-status-badge badge-done";
        statusBadges[st].textContent = "done";
      } else if (idx === currentIdx && currentIdx < 5) {
        agentCards[st].className = "pipeline-step-card running";
        statusBadges[st].className = "agent-status-badge badge-running";
        statusBadges[st].textContent = "running";
      } else {
        agentCards[st].className = "pipeline-step-card";
        statusBadges[st].className = "agent-status-badge badge-idle";
        statusBadges[st].textContent = "queued";
      }
    });
  }

  // Execute Multi-Agent Research with Real-Time Polling
  btnStartResearch.addEventListener("click", async () => {
    const question = queryInput.value.trim();
    if (!question) {
      alert("Please enter a research question.");
      return;
    }

    const selectedMode = document.querySelector('input[name="research-mode"]:checked').value;
    const selectedDepth = depthSelect.value;
    const providedAccessKey = accessKeyInput ? accessKeyInput.value.trim() : "";

    if (selectedMode === "live" && requiresLivePasscode && !providedAccessKey) {
      alert("This deployment requires a Live Mode Passcode. Enter it or switch to Mock mode.");
      if (accessKeyInput) accessKeyInput.focus();
      return;
    }

    btnStartResearch.disabled = true;
    btnStartResearch.classList.add("loading");
    btnStartResearch.querySelector(".btn-text").textContent = "Researching...";

    // Reset UI states
    renderRunWarnings({});
    progressBanner.classList.remove("hidden");
    bannerStageText.textContent = "Launching multi-agent pipeline...";
    bannerDetailText.textContent = `Mode: ${selectedMode.toUpperCase()} | Depth: ${selectedDepth}`;

    const stages = ["planner", "researcher", "evidence", "verifier", "reporter"];
    stages.forEach(st => {
      agentCards[st].className = "pipeline-step-card";
      statusBadges[st].className = "agent-status-badge badge-idle";
      statusBadges[st].textContent = "queued";
    });

    agentCards["planner"].className = "pipeline-step-card running";
    statusBadges["planner"].className = "agent-status-badge badge-running";
    statusBadges["planner"].textContent = "running";

    try {
      const resp = await fetch("/api/v1/research", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: question,
          mode: selectedMode,
          depth: selectedDepth,
          access_key: providedAccessKey || null,
        }),
      });

      if (!resp.ok) {
        const err = await resp.json();
        throw new Error(err.detail || "Failed to start research");
      }

      const launchData = await resp.json();
      const runId = launchData.run_id;

      // Start live polling
      if (activePollInterval) clearInterval(activePollInterval);

      activePollInterval = setInterval(async () => {
        try {
          const statusResp = await fetch(`/api/v1/runs/${runId}/status`);
          if (!statusResp.ok) return;
          const statusData = await statusResp.json();

          // Update Banner
          bannerStageText.textContent = statusData.message || `Processing: ${statusData.stage}`;
          bannerDetailText.textContent = `Run ID: ${runId} | Status: ${statusData.status.toUpperCase()}`;

          // Update Agent Cards
          updateAgentStageUI(statusData.stage);

          // Update Terminal Logs live
          if (statusData.log_tail) {
            const logBody = document.getElementById("terminal-log-body");
            logBody.textContent = statusData.log_tail;
            logBody.scrollTop = logBody.scrollHeight;
          }

          if (statusData.status === "completed") {
            clearInterval(activePollInterval);
            progressBanner.classList.add("hidden");
            btnStartResearch.disabled = false;
            btnStartResearch.classList.remove("loading");
            btnStartResearch.querySelector(".btn-text").textContent = "Execute Multi-Agent Research";

            // Reload history and select this run
            await loadPastRuns(runId);

            // Automatically switch to the Synthesized Report tab
            document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
            document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
            const reportBtn = document.querySelector('[data-tab="tab-report"]');
            if (reportBtn) reportBtn.classList.add("active");
            document.getElementById("tab-report").classList.add("active");
          } else if (statusData.status === "failed") {
            clearInterval(activePollInterval);
            progressBanner.classList.add("hidden");
            btnStartResearch.disabled = false;
            btnStartResearch.classList.remove("loading");
            btnStartResearch.querySelector(".btn-text").textContent = "Execute Multi-Agent Research";
            alert(`Research pipeline encountered an error: ${statusData.error || statusData.message}`);
          }
        } catch (pollErr) {
          console.error("Polling error", pollErr);
        }
      }, 1200);

    } catch (e) {
      if (activePollInterval) clearInterval(activePollInterval);
      progressBanner.classList.add("hidden");
      btnStartResearch.disabled = false;
      btnStartResearch.classList.remove("loading");
      btnStartResearch.querySelector(".btn-text").textContent = "Execute Multi-Agent Research";
      alert("Research error: " + e.message);
    }
  });

  // Fact-Verification Lab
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
          access_key: accessKeyInput ? accessKeyInput.value.trim() || null : null,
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

  // Copy & Download Report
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

  checkBackendHealth();
  loadPastRuns();
});
