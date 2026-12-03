(() => {
  "use strict";

  const STAGES = window.LEADPILOT_STAGES || ["New", "Contacted", "Qualified", "Converted", "Lost"];

  const state = {
    leads: [],
    analytics: null,
    logs: [],
    activeLeadId: null,
    charts: { temp: null, pipeline: null, trend: null },
  };

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function showToast(message) {
    const toast = document.getElementById("toastBanner");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.add("hidden"), 2800);
  }

  // Sidebar Mobile Toggle & Tab Switching
  const sidebar = document.getElementById("adminSidebar");
  const sidebarOpenBtn = document.getElementById("sidebarOpenBtn");
  const sidebarCloseBtn = document.getElementById("sidebarCloseBtn");
  const viewTitle = document.getElementById("viewTitle");

  if (sidebarOpenBtn && sidebar) {
    sidebarOpenBtn.addEventListener("click", () => sidebar.classList.add("open"));
  }
  if (sidebarCloseBtn && sidebar) {
    sidebarCloseBtn.addEventListener("click", () => sidebar.classList.remove("open"));
  }

  const tabTitles = {
    overview: "Overview & Analytics",
    leads: "Lead Management & Search",
    pipeline: "Sales Pipeline Board",
    logs: "Automation Activity Logs",
  };

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.getAttribute("data-tab");
      document.querySelectorAll(".nav-tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      const panel = document.getElementById(`tab-${tab}`);
      if (panel) panel.classList.add("active");
      if (viewTitle && tabTitles[tab]) viewTitle.textContent = tabTitles[tab];
      if (sidebar) sidebar.classList.remove("open");

      if (tab === "logs") fetchLogs();
    });
  });

  // Filters & Export URL sync
  const searchInput = document.getElementById("leadSearchInput");
  const tempSelect = document.getElementById("filterTempSelect");
  const stageSelect = document.getElementById("filterStageSelect");
  const sortSelect = document.getElementById("sortLeadsSelect");
  const clearFiltersBtn = document.getElementById("clearFiltersBtn");
  const exportCsvBtn = document.getElementById("exportCsvBtn");
  const logTypeFilter = document.getElementById("logTypeFilter");
  const refreshAllBtn = document.getElementById("refreshAllBtn");

  function buildFilterQuery() {
    const params = new URLSearchParams();
    if (searchInput && searchInput.value.trim()) params.set("q", searchInput.value.trim());
    if (tempSelect && tempSelect.value) params.set("temperature", tempSelect.value);
    if (stageSelect && stageSelect.value) params.set("stage", stageSelect.value);
    if (sortSelect && sortSelect.value) params.set("sort", sortSelect.value);
    return params.toString();
  }

  function updateExportHref() {
    if (!exportCsvBtn) return;
    const qs = buildFilterQuery();
    exportCsvBtn.href = qs ? `/admin/export.csv?${qs}` : "/admin/export.csv";
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, options);
    if (res.status === 401) {
      window.location.href = "/admin/login";
      throw new Error("Unauthorized");
    }
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Request failed");
    }
    return data;
  }

  // Load Analytics & Render Charts
  async function fetchAnalytics() {
    const data = await apiJson("/api/admin/analytics");
    state.analytics = data;
    const k = data.kpis;
    document.getElementById("kpiTotalLeads").textContent = k.total_leads;
    document.getElementById("kpiHotLeads").textContent = k.hot_leads;
    document.getElementById("kpiAvgScore").textContent = `${k.avg_score}`;
    document.getElementById("kpiConversionRate").textContent = `${k.conversion_rate}%`;
    document.getElementById("kpiConvertedCount").textContent = `${k.converted_leads} converted`;
    document.getElementById("kpiAutomationRuns").textContent = k.automation_runs;

    renderCharts(data);
  }

  function renderCharts(data) {
    if (typeof Chart === "undefined") return;

    const tempCtx = document.getElementById("tempChart");
    const pipeCtx = document.getElementById("pipelineChart");
    const trendCtx = document.getElementById("trendChart");

    const t = data.temperature_breakdown;
    if (tempCtx) {
      if (state.charts.temp) state.charts.temp.destroy();
      state.charts.temp = new Chart(tempCtx, {
        type: "doughnut",
        data: {
          labels: ["HOT (75-100)", "WARM (45-74)", "COLD (0-44)"],
          datasets: [{
            data: [t.HOT || 0, t.WARM || 0, t.COLD || 0],
            backgroundColor: ["#ef4444", "#f59e0b", "#3b82f6"],
            borderWidth: 2,
            borderColor: "#ffffff",
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
        },
      });
    }

    const p = data.pipeline_breakdown;
    if (pipeCtx) {
      if (state.charts.pipeline) state.charts.pipeline.destroy();
      state.charts.pipeline = new Chart(pipeCtx, {
        type: "bar",
        data: {
          labels: STAGES,
          datasets: [{
            label: "Leads",
            data: STAGES.map((s) => p[s] || 0),
            backgroundColor: ["#6366f1", "#0ea5e9", "#8b5cf6", "#10b981", "#94a3b8"],
            borderRadius: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
      });
    }

    const trend = data.daily_trend || [];
    if (trendCtx) {
      if (state.charts.trend) state.charts.trend.destroy();
      state.charts.trend = new Chart(trendCtx, {
        type: "line",
        data: {
          labels: trend.map((d) => d.label),
          datasets: [{
            label: "Leads Captured",
            data: trend.map((d) => d.count),
            borderColor: "#4f46e5",
            backgroundColor: "rgba(79, 70, 229, 0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 4,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
      });
    }
  }

  // Load Leads (Table + Kanban)
  async function fetchLeads() {
    updateExportHref();
    const qs = buildFilterQuery();
    const data = await apiJson(qs ? `/api/admin/leads?${qs}` : "/api/admin/leads");
    state.leads = data.leads || [];
    renderLeadsTable(state.leads);
    renderKanbanBoard(state.leads);
  }

  function stageOptionsHtml(currentStage) {
    return STAGES.map(
      (s) => `<option value="${escapeHtml(s)}" ${s === currentStage ? "selected" : ""}>${escapeHtml(s)}</option>`
    ).join("");
  }

  function renderLeadsTable(leads) {
    const tbody = document.getElementById("leadsTableBody");
    const countLabel = document.getElementById("leadsCountLabel");
    if (countLabel) countLabel.textContent = `Showing ${leads.length} lead(s)`;
    if (!tbody) return;

    if (leads.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-cell">No leads match your current filters.</td></tr>';
      return;
    }

    tbody.innerHTML = leads
      .map((lead) => {
        const createdShort = escapeHtml((lead.created_at || "").slice(0, 16));
        return `
          <tr data-lead-id="${lead.id}">
            <td>
              <div class="lead-primary">${escapeHtml(lead.name)}</div>
              <div class="lead-secondary">${escapeHtml(lead.company || "Individual")} &bull; ${escapeHtml(lead.email)}</div>
            </td>
            <td>
              <div class="score-inline">
                <strong>${lead.ai_score}</strong>
                <div class="score-mini-bar">
                  <div class="score-mini-fill" style="width:${lead.ai_score}%"></div>
                </div>
              </div>
            </td>
            <td><span class="badge badge-${escapeHtml(lead.temperature)}">${escapeHtml(lead.temperature)}</span></td>
            <td>
              <select class="stage-select-inline" data-stage-select="${lead.id}" aria-label="Change stage for ${escapeHtml(lead.name)}">
                ${stageOptionsHtml(lead.pipeline_stage)}
              </select>
            </td>
            <td>
              <div class="lead-primary">${escapeHtml(lead.service_interest || "AI Automation")}</div>
              <div class="lead-secondary">${escapeHtml(lead.budget || "Budget N/A")} &bull; ${escapeHtml(lead.timeline || "Timeline N/A")}</div>
            </td>
            <td><span class="lead-secondary">${createdShort}</span></td>
            <td>
              <button type="button" class="btn btn-outline btn-sm" data-inspect-lead="${lead.id}">Inspect</button>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("[data-stage-select]").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const id = Number(e.target.getAttribute("data-stage-select"));
        await updateLeadStage(id, e.target.value);
      });
    });

    tbody.querySelectorAll("[data-inspect-lead]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = Number(btn.getAttribute("data-inspect-lead"));
        openLeadModal(id);
      });
    });
  }

  function renderKanbanBoard(leads) {
    STAGES.forEach((stage) => {
      const zone = document.querySelector(`[data-dropzone="${stage}"]`);
      const counter = document.querySelector(`[data-count-for="${stage}"]`);
      const items = leads.filter((l) => l.pipeline_stage === stage);
      if (counter) counter.textContent = String(items.length);
      if (!zone) return;

      zone.innerHTML = items
        .map(
          (lead) => `
          <div class="kanban-card" draggable="true" data-card-id="${lead.id}">
            <div class="kanban-card-top">
              <span class="badge badge-${escapeHtml(lead.temperature)}">${escapeHtml(lead.temperature)}</span>
              <strong>${lead.ai_score}/100</strong>
            </div>
            <h4>${escapeHtml(lead.name)}</h4>
            <p>${escapeHtml(lead.company || lead.email)}</p>
            <div class="kanban-card-actions">
              <select data-kanban-move="${lead.id}" aria-label="Move ${escapeHtml(lead.name)}">
                ${stageOptionsHtml(lead.pipeline_stage)}
              </select>
              <button type="button" class="btn btn-outline btn-sm" data-kanban-inspect="${lead.id}">View</button>
            </div>
          </div>
        `
        )
        .join("");

      zone.querySelectorAll(".kanban-card").forEach((card) => {
        card.addEventListener("dragstart", (e) => {
          e.dataTransfer.setData("text/plain", card.getAttribute("data-card-id"));
        });
      });

      zone.querySelectorAll("[data-kanban-move]").forEach((sel) => {
        sel.addEventListener("change", async (e) => {
          const id = Number(e.target.getAttribute("data-kanban-move"));
          await updateLeadStage(id, e.target.value);
        });
      });

      zone.querySelectorAll("[data-kanban-inspect]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = Number(btn.getAttribute("data-kanban-inspect"));
          openLeadModal(id);
        });
      });
    });
  }

  // Setup Kanban Dropzones once
  document.querySelectorAll("[data-dropzone]").forEach((zone) => {
    zone.addEventListener("dragover", (e) => {
      e.preventDefault();
      zone.classList.add("drag-over");
    });
    zone.addEventListener("dragleave", () => zone.classList.remove("drag-over"));
    zone.addEventListener("drop", async (e) => {
      e.preventDefault();
      zone.classList.remove("drag-over");
      const leadId = Number(e.dataTransfer.getData("text/plain"));
      const targetStage = zone.getAttribute("data-dropzone");
      if (leadId && targetStage) {
        await updateLeadStage(leadId, targetStage);
      }
    });
  });

  async function updateLeadStage(leadId, newStage) {
    try {
      await apiJson(`/api/admin/leads/${leadId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pipeline_stage: newStage }),
      });
      showToast(`Pipeline updated → ${newStage}`);
      await refreshDashboardData();
    } catch (err) {
      showToast(err.message);
      await fetchLeads();
    }
  }

  // Automation Logs
  async function fetchLogs() {
    const eventType = logTypeFilter ? logTypeFilter.value : "";
    const qs = eventType ? `?event_type=${encodeURIComponent(eventType)}` : "";
    const data = await apiJson(`/api/admin/logs${qs}`);
    state.logs = data.logs || [];
    renderLogsTable(state.logs);
  }

  function renderLogsTable(logs) {
    const tbody = document.getElementById("logsTableBody");
    if (!tbody) return;
    if (logs.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" class="empty-cell">No automation activity recorded yet.</td></tr>';
      return;
    }

    tbody.innerHTML = logs
      .map((log) => {
        const leadLabel = log.lead_name
          ? `${escapeHtml(log.lead_name)}${log.lead_company ? ` (${escapeHtml(log.lead_company)})` : ""}`
          : "System";
        return `
          <tr>
            <td><span class="lead-secondary">${escapeHtml(log.created_at)}</span></td>
            <td><span class="event-code">${escapeHtml(log.event_type)}</span></td>
            <td><span class="badge badge-${escapeHtml(log.status)}">${escapeHtml(log.status)}</span></td>
            <td>${leadLabel}</td>
            <td>${escapeHtml(log.details)}</td>
          </tr>
        `;
      })
      .join("");
  }

  // Lead Inspector Modal
  const modalBackdrop = document.getElementById("leadModalBackdrop");
  const modalCloseBtn = document.getElementById("modalCloseBtn");
  const mSaveBtn = document.getElementById("mSaveBtn");
  const mDeleteBtn = document.getElementById("mDeleteBtn");
  const mRequalifyBtn = document.getElementById("mRequalifyBtn");
  const modalFeedback = document.getElementById("modalFeedback");

  function populateModal(lead) {
    state.activeLeadId = lead.id;
    document.getElementById("modalLeadMeta").textContent = `Lead #${lead.id} • Created ${lead.created_at} UTC`;
    document.getElementById("modalLeadTitle").textContent = lead.name;
    document.getElementById("mEmail").textContent = lead.email || "—";
    document.getElementById("mCompany").textContent = lead.company || "—";
    document.getElementById("mPhone").textContent = lead.phone || "—";
    document.getElementById("mRole").textContent = lead.role || "—";
    document.getElementById("mSize").textContent = lead.company_size || "—";
    document.getElementById("mBudget").textContent = lead.budget || "—";
    document.getElementById("mTimeline").textContent = lead.timeline || "—";
    document.getElementById("mSource").textContent = lead.source || "Lead Form";
    document.getElementById("mMessage").textContent = lead.message || "";

    const scoreBadge = document.getElementById("mScoreBadge");
    scoreBadge.textContent = `${lead.temperature} • ${lead.ai_score}/100`;
    scoreBadge.className = `badge badge-${lead.temperature}`;

    document.getElementById("mReasoning").textContent = lead.ai_reasoning || "";
    document.getElementById("mNextAction").textContent = lead.ai_next_action || "";
    document.getElementById("mEngine").textContent = lead.qualification_engine || "";
    document.getElementById("mReplySubject").textContent = lead.auto_reply_subject || "";
    document.getElementById("mReplyBody").textContent = lead.auto_reply_body || "";
    document.getElementById("mStageSelect").value = lead.pipeline_stage;
    document.getElementById("mNotesInput").value = lead.notes || "";
  }

  async function openLeadModal(leadId) {
    try {
      if (modalFeedback) modalFeedback.classList.add("hidden");
      const data = await apiJson(`/api/admin/leads/${leadId}`);
      populateModal(data.lead);
      modalBackdrop.classList.remove("hidden");
    } catch (err) {
      showToast(err.message);
    }
  }

  function closeLeadModal() {
    if (modalBackdrop) modalBackdrop.classList.add("hidden");
    state.activeLeadId = null;
  }

  if (modalCloseBtn) modalCloseBtn.addEventListener("click", closeLeadModal);
  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) closeLeadModal();
    });
  }

  if (mSaveBtn) {
    mSaveBtn.addEventListener("click", async () => {
      if (!state.activeLeadId) return;
      const stage = document.getElementById("mStageSelect").value;
      const notes = document.getElementById("mNotesInput").value;
      try {
        const data = await apiJson(`/api/admin/leads/${state.activeLeadId}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pipeline_stage: stage, notes }),
        });
        populateModal(data.lead);
        if (modalFeedback) {
          modalFeedback.textContent = "Changes saved and logged.";
          modalFeedback.classList.remove("hidden");
        }
        await refreshDashboardData();
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  if (mRequalifyBtn) {
    mRequalifyBtn.addEventListener("click", async () => {
      if (!state.activeLeadId) return;
      mRequalifyBtn.disabled = true;
      mRequalifyBtn.textContent = "Re-qualifying...";
      try {
        const data = await apiJson(`/api/admin/leads/${state.activeLeadId}/requalify`, {
          method: "POST",
        });
        populateModal(data.lead);
        if (modalFeedback) {
          modalFeedback.textContent = "AI Qualification & personalized reply refreshed.";
          modalFeedback.classList.remove("hidden");
        }
        await refreshDashboardData();
      } catch (err) {
        showToast(err.message);
      } finally {
        mRequalifyBtn.disabled = false;
        mRequalifyBtn.textContent = "Re-run AI Qualification";
      }
    });
  }

  if (mDeleteBtn) {
    mDeleteBtn.addEventListener("click", async () => {
      if (!state.activeLeadId) return;
      if (!window.confirm("Delete this lead permanently? This action cannot be undone.")) return;
      try {
        await apiJson(`/api/admin/leads/${state.activeLeadId}`, { method: "DELETE" });
        closeLeadModal();
        showToast("Lead deleted.");
        await refreshDashboardData();
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  // Event listeners for search & filters
  let searchTimer = null;
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(fetchLeads, 250);
    });
  }

  [tempSelect, stageSelect, sortSelect].forEach((sel) => {
    if (sel) sel.addEventListener("change", fetchLeads);
  });

  if (clearFiltersBtn) {
    clearFiltersBtn.addEventListener("click", () => {
      if (searchInput) searchInput.value = "";
      if (tempSelect) tempSelect.value = "";
      if (stageSelect) stageSelect.value = "";
      if (sortSelect) sortSelect.value = "newest";
      fetchLeads();
    });
  }

  if (logTypeFilter) logTypeFilter.addEventListener("change", fetchLogs);

  async function refreshDashboardData() {
    await Promise.all([fetchAnalytics(), fetchLeads(), fetchLogs()]);
  }

  if (refreshAllBtn) {
    refreshAllBtn.addEventListener("click", async () => {
      await refreshDashboardData();
      showToast("Dashboard refreshed.");
    });
  }

  // Initial load
  refreshDashboardData().catch((err) => showToast(err.message));
})();
