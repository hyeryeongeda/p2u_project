// ==============================================================
// P&ID Experiments GUI — vanilla JS SPA
// 3 tabs: Run / Jobs / Leaderboards
// ==============================================================

const state = {
  activeTab: "run",
  modules: [],
  currentModule: null,        // module_type string
  // Per-module persistent state — survives module switching and refresh.
  // mt -> { selectedModels: Set<string>, data: string }
  runStateByModule: {},
  // Train tab
  trainConfigs: [],
  currentTrainConfig: null,   // config_path string
  trainStateByConfig: {},     // config_path -> { epochs, batch, device, noRegister }
  jobs: [],
  currentJob: null,
  jobStream: null,
  leaderboards: [],
  currentLeaderboard: null,
};

// Get or lazily initialize per-module run state.
// First visit: pre-check all available models, fill default eval dataset.
// Subsequent visits: return stored state untouched.
function getOrInitModuleState(m) {
  let ms = state.runStateByModule[m.module_type];
  if (!ms) {
    ms = {
      selectedModels: new Set(
        m.models.filter(mm => mm.available).map(mm => mm.display)
      ),
      data: m.default_eval_dataset || "data/eval_set",
    };
    state.runStateByModule[m.module_type] = ms;
  }
  return ms;
}

// ---------- helpers ----------
async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = await r.json();
      msg = j.error || JSON.stringify(j);
    } catch {}
    throw new Error(msg);
  }
  return r.json();
}

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k === "style") Object.assign(el.style, v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "html") el.innerHTML = v;
    else if (typeof v === "boolean") {
      // HTML boolean attributes (disabled, checked, readonly...) are
      // present-or-absent, not value-based. setAttribute("disabled","false")
      // still disables the element, so we omit them entirely when false.
      if (v) el.setAttribute(k, "");
    }
    else if (v !== null && v !== undefined) el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null) continue;
    el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return el;
}

function setStatus(msg, kind = "info") {
  const bar = document.getElementById("status-bar");
  bar.textContent = msg || "";
  bar.style.color = kind === "error" ? "var(--err)" : kind === "success" ? "var(--success)" : "var(--fg-2)";
  if (msg) setTimeout(() => { if (bar.textContent === msg) bar.textContent = ""; }, 4000);
}

// ---------- tabs ----------
document.querySelectorAll("#tabs button").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    state.activeTab = btn.dataset.tab;
    if (btn.dataset.tab === "jobs") loadJobs(state.currentJob);
    else if (btn.dataset.tab === "leaderboards") loadLeaderboards();
    else if (btn.dataset.tab === "run") loadModules();
    else if (btn.dataset.tab === "train") loadTrainingConfigs();
  });
});

// ==============================================================
// Run tab — M-stage one-click launcher
// ==============================================================
async function loadModules() {
  try {
    const res = await api("/api/modules");
    state.modules = res.modules || [];
    renderModuleList();
    // Re-render currently selected module if any (in case data changed)
    if (state.currentModule) {
      const m = state.modules.find(x => x.module_type === state.currentModule);
      if (m) renderRunPanel(m);
    }
  } catch (e) {
    document.getElementById("module-buttons").textContent = `failed: ${e.message}`;
  }
}

function renderModuleList() {
  const container = document.getElementById("module-buttons");
  container.innerHTML = "";
  if (state.modules.length === 0) {
    container.appendChild(h("p", { class: "muted" }, "No grid configs found."));
    return;
  }
  for (const m of state.modules) {
    const item = h("div", {
      class: "module-item" + (state.currentModule === m.module_type ? " active" : ""),
      onClick: () => selectModule(m.module_type),
    },
      h("div", { class: "mod-label" }, m.label),
      h("div", { class: "mod-meta" },
        `${m.models.length} model${m.models.length !== 1 ? "s" : ""}`,
        " · ",
        `${m.combinations_per_model} combo/model`,
      ),
    );
    container.appendChild(item);
  }
}

function selectModule(moduleType) {
  state.currentModule = moduleType;
  const m = state.modules.find(x => x.module_type === moduleType);
  if (!m) return;
  // Lazy init only — preserves selections from previous visit
  getOrInitModuleState(m);
  renderModuleList();
  renderRunPanel(m);
}

function renderRunPanel(m) {
  document.getElementById("run-empty").classList.add("hidden");
  document.getElementById("run-body").classList.remove("hidden");

  document.getElementById("run-title").textContent = m.label;
  document.getElementById("run-description").textContent = m.description || "(no description)";
  document.getElementById("run-config-path").textContent = m.config_path;
  document.getElementById("run-experiment-name").textContent = m.experiment_name;

  const ms = getOrInitModuleState(m);

  // Always reflect per-module data override (not "if empty")
  document.getElementById("opt-data").value = ms.data;

  // Models list with checkboxes
  const modelsBody = document.getElementById("run-models");
  modelsBody.innerHTML = "";
  if (m.models.length === 0) {
    modelsBody.appendChild(h("p", { class: "muted" }, "No models defined in this grid config."));
  } else {
    for (const mm of m.models) {
      const id = `mdl-${m.module_type}-${mm.display}`;
      const cb = h("input", {
        type: "checkbox",
        id,
        disabled: !mm.available,
        onChange: e => {
          if (e.target.checked) ms.selectedModels.add(mm.display);
          else ms.selectedModels.delete(mm.display);
          updateRunSummary(m);
          // Re-paint row highlight (`:has()` works without this, but in older
          // browsers it's a no-op so we leave a class fallback in CSS)
        },
      });
      if (ms.selectedModels.has(mm.display)) cb.checked = true;
      const row = h("div", { class: "model-row" + (mm.available ? "" : " unavailable") },
        cb,
        h("label", { for: id, class: "mdl-label" },
          h("span", { class: "mdl-name" }, mm.display),
          h("span", { class: "mdl-meta" }, mm.name),
        ),
        h("span", { class: "mdl-status" + (mm.available ? " ok" : " missing") },
          mm.available ? "installed" : (mm.hint ? `not installed: ${mm.hint}` : "not installed")),
      );
      modelsBody.appendChild(row);
    }
  }

  updateRunSummary(m);
}

function updateRunSummary(m) {
  const ms = getOrInitModuleState(m);
  const numSelected = ms.selectedModels.size;
  const total = numSelected * m.combinations_per_model;
  const limitVal = parseInt(document.getElementById("opt-limit").value || "0");
  const effective = limitVal > 0 ? Math.min(limitVal, total) : total;
  document.getElementById("run-summary").textContent =
    `${numSelected} model(s) × ${m.combinations_per_model} combo(s) = ${total} run(s)`
    + (limitVal > 0 ? ` → limited to ${effective}` : "");
}

document.getElementById("refresh-modules").addEventListener("click", loadModules);

// React to limit input changes
document.getElementById("opt-limit").addEventListener("input", () => {
  const m = state.modules.find(x => x.module_type === state.currentModule);
  if (m) updateRunSummary(m);
});

// Persist eval-dataset edits back to per-module state
document.getElementById("opt-data").addEventListener("input", e => {
  if (!state.currentModule) return;
  const m = state.modules.find(x => x.module_type === state.currentModule);
  if (!m) return;
  const ms = getOrInitModuleState(m);
  ms.data = e.target.value;
});

document.getElementById("run-go").addEventListener("click", async () => {
  if (!state.currentModule) return;
  const m = state.modules.find(x => x.module_type === state.currentModule);
  if (!m) return;
  const ms = getOrInitModuleState(m);

  if (ms.selectedModels.size === 0) {
    setStatus("pick at least one model", "error");
    return;
  }

  const payload = {
    config_path: m.config_path,
    only_models: Array.from(ms.selectedModels),
    data: (ms.data || "").trim() || undefined,
    device: document.getElementById("opt-device").value,
    skip_existing: document.getElementById("opt-skip").checked,
  };
  const lim = parseInt(document.getElementById("opt-limit").value || "0");
  if (lim > 0) payload.limit = lim;

  try {
    const res = await api("/api/grid/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setStatus(`started ${res.job_id}`, "success");
    // Auto-switch to Jobs tab
    document.querySelector('#tabs button[data-tab="jobs"]').click();
    setTimeout(() => loadJobs(res.job_id), 200);
  } catch (e) {
    setStatus(`run failed: ${e.message}`, "error");
  }
});

document.getElementById("run-dry").addEventListener("click", async () => {
  if (!state.currentModule) return;
  const m = state.modules.find(x => x.module_type === state.currentModule);
  if (!m) return;
  const ms = getOrInitModuleState(m);

  if (ms.selectedModels.size === 0) {
    setStatus("pick at least one model", "error");
    return;
  }
  try {
    const res = await api("/api/grid/dry-run", {
      method: "POST",
      body: JSON.stringify({
        config_path: m.config_path,
        only_models: Array.from(ms.selectedModels),
      }),
    });
    showDryRunModal(res);
  } catch (e) {
    setStatus(`dry-run failed: ${e.message}`, "error");
  }
});

function showDryRunModal(res) {
  const lines = [
    `${res.num_combinations} combinations`,
    `experiment: ${res.experiment_name}`,
    `module_type: ${res.module_type}`,
    "",
    ...res.combinations.slice(0, 50).map(c =>
      `${c.run_id}  ${c.model_display}  ${JSON.stringify(c.params)}`
    ),
  ];
  if (res.combinations.length > 50) lines.push(`… (${res.combinations.length - 50} more)`);
  alert(lines.join("\n"));
}

// ==============================================================
// Train tab — fine-tune models with training/ infra
// ==============================================================

function getOrInitTrainState(cfg) {
  let ts = state.trainStateByConfig[cfg.config_path];
  if (!ts) {
    ts = { name: "", epochs: "", batch: "", device: "", noRegister: false };
    state.trainStateByConfig[cfg.config_path] = ts;
  }
  return ts;
}

function suggestRunName(cfg) {
  const base = cfg.experiment_name || cfg.name || "training_run";
  const now = new Date();
  const pad = n => String(n).padStart(2, "0");
  const ts =
    now.getFullYear().toString() +
    pad(now.getMonth() + 1) +
    pad(now.getDate()) +
    "_" +
    pad(now.getHours()) +
    pad(now.getMinutes()) +
    pad(now.getSeconds());
  return `${base}_${ts}`;
}

async function loadTrainingConfigs() {
  try {
    const res = await api("/api/training/configs");
    state.trainConfigs = res.configs || [];
    renderTrainList();
    if (state.currentTrainConfig) {
      const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
      if (cfg) renderTrainPanel(cfg);
    }
  } catch (e) {
    document.getElementById("train-buttons").textContent = `failed: ${e.message}`;
  }
}

function renderTrainList() {
  const container = document.getElementById("train-buttons");
  container.innerHTML = "";
  if (state.trainConfigs.length === 0) {
    container.appendChild(h("p", { class: "muted" }, "No training configs found."));
    return;
  }
  for (const cfg of state.trainConfigs) {
    const item = h("div", {
      class: "module-item" + (state.currentTrainConfig === cfg.config_path ? " active" : ""),
      onClick: () => selectTrainingConfig(cfg.config_path),
    },
      h("div", { class: "mod-label" }, cfg.experiment_name || cfg.name),
      h("div", { class: "mod-meta" },
        cfg.trainer || "?",
        " · ",
        cfg.available ? "available" : "not installed",
      ),
    );
    container.appendChild(item);
  }
}

function selectTrainingConfig(configPath) {
  state.currentTrainConfig = configPath;
  const cfg = state.trainConfigs.find(c => c.config_path === configPath);
  if (!cfg) return;
  getOrInitTrainState(cfg);
  renderTrainList();
  renderTrainPanel(cfg);
}

function renderTrainPanel(cfg) {
  document.getElementById("train-empty").classList.add("hidden");
  document.getElementById("train-body").classList.remove("hidden");

  document.getElementById("train-title").textContent = cfg.experiment_name || cfg.name;
  document.getElementById("train-description").textContent = cfg.description || "(no description)";
  document.getElementById("train-config-path").textContent = cfg.config_path;
  document.getElementById("train-experiment-name").textContent = cfg.experiment_name || "?";

  document.getElementById("train-trainer-name").textContent = cfg.trainer || "?";
  const status = document.getElementById("train-trainer-status");
  status.textContent = cfg.available ? "available" : "not installed";
  status.className = "mdl-status " + (cfg.available ? "ok" : "missing");

  document.getElementById("train-base-model").textContent = cfg.base_model || "?";
  document.getElementById("train-module-type").textContent = cfg.module_type || "?";

  const hint = document.getElementById("train-hint");
  if (cfg.hint) {
    hint.textContent = cfg.hint;
    hint.classList.remove("hidden");
  } else {
    hint.classList.add("hidden");
  }

  // Fill in option inputs from per-config state
  const ts = getOrInitTrainState(cfg);
  // First visit to this config: pre-fill the suggested name as a placeholder
  // (the user can clear/change it; persisted state remembers their choice)
  const nameInput = document.getElementById("t-name");
  nameInput.value = ts.name;
  nameInput.placeholder = suggestRunName(cfg);
  updateTrainSavePath(cfg);

  document.getElementById("t-epochs").value = ts.epochs;
  document.getElementById("t-batch").value = ts.batch;
  document.getElementById("t-device").value = ts.device;
  document.getElementById("t-no-register").checked = ts.noRegister;

  // Disable Run button if not installed
  document.getElementById("train-go").disabled = !cfg.available;
}

function updateTrainSavePath(cfg) {
  const ts = getOrInitTrainState(cfg);
  const name = ts.name || suggestRunName(cfg);
  document.getElementById("t-save-path").textContent = `training/runs/${name}/`;
}

document.getElementById("refresh-train").addEventListener("click", loadTrainingConfigs);

// Persist option edits — name updates the save-path preview live
document.getElementById("t-name").addEventListener("input", e => {
  if (!state.currentTrainConfig) return;
  const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
  if (!cfg) return;
  const ts = getOrInitTrainState(cfg);
  ts.name = e.target.value;
  updateTrainSavePath(cfg);
});
["t-epochs", "t-batch", "t-device"].forEach(id => {
  document.getElementById(id).addEventListener("input", e => {
    if (!state.currentTrainConfig) return;
    const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
    if (!cfg) return;
    const ts = getOrInitTrainState(cfg);
    const key = id.replace("t-", "");
    ts[key === "epochs" ? "epochs" : key === "batch" ? "batch" : "device"] = e.target.value;
  });
});
document.getElementById("t-no-register").addEventListener("change", e => {
  if (!state.currentTrainConfig) return;
  const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
  if (!cfg) return;
  const ts = getOrInitTrainState(cfg);
  ts.noRegister = e.target.checked;
});

document.getElementById("train-go").addEventListener("click", async () => {
  if (!state.currentTrainConfig) return;
  const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
  if (!cfg || !cfg.available) {
    setStatus("trainer not installed", "error");
    return;
  }
  const ts = getOrInitTrainState(cfg);
  const payload = { config_path: cfg.config_path };
  if (ts.name) payload.name = ts.name.trim();
  if (ts.epochs) payload.epochs = parseInt(ts.epochs);
  if (ts.batch) payload.batch = parseInt(ts.batch);
  if (ts.device) payload.device = ts.device;
  if (ts.noRegister) payload.no_register = true;

  try {
    const res = await api("/api/training/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setStatus(`started ${res.job_id}`, "success");
    document.querySelector('#tabs button[data-tab="jobs"]').click();
    setTimeout(() => loadJobs(res.job_id), 200);
  } catch (e) {
    setStatus(`train failed: ${e.message}`, "error");
  }
});

document.getElementById("train-dry").addEventListener("click", async () => {
  if (!state.currentTrainConfig) return;
  const cfg = state.trainConfigs.find(c => c.config_path === state.currentTrainConfig);
  if (!cfg) return;
  const ts = getOrInitTrainState(cfg);
  const payload = { config_path: cfg.config_path };
  if (ts.name) payload.name = ts.name.trim();
  try {
    const res = await api("/api/training/dry-run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const lines = [
      `returncode: ${res.returncode}`,
      "",
      "--- stdout ---",
      res.stdout || "(empty)",
    ];
    if (res.stderr) {
      lines.push("", "--- stderr ---", res.stderr);
    }
    alert(lines.join("\n"));
  } catch (e) {
    setStatus(`dry-run failed: ${e.message}`, "error");
  }
});

// ==============================================================
// Jobs tab
// ==============================================================
async function loadJobs(selectJobId = null) {
  try {
    const res = await api("/api/jobs");
    state.jobs = res.jobs;
    renderJobsList();
    if (selectJobId) selectJob(selectJobId);
  } catch (e) {
    document.getElementById("jobs-list").textContent = `failed: ${e.message}`;
  }
}

function renderJobsList() {
  const container = document.getElementById("jobs-list");
  container.innerHTML = "";
  if (state.jobs.length === 0) {
    container.appendChild(h("p", { class: "muted" }, "No jobs yet."));
    return;
  }
  for (const j of state.jobs) {
    const item = h("div", {
      class: "job-item" + (state.currentJob === j.job_id ? " active" : ""),
      onClick: () => selectJob(j.job_id),
    },
      h("div", { class: "job-label" }, j.label),
      h("div", { class: "job-meta" },
        h("span", { class: `job-status-${j.status}` }, j.status),
        " · ",
        j.job_id,
      ),
    );
    container.appendChild(item);
  }
}

async function selectJob(jobId) {
  state.currentJob = jobId;
  renderJobsList();
  // Stop previous stream
  if (state.jobStream) {
    state.jobStream.close();
    state.jobStream = null;
  }
  const detail = document.getElementById("job-detail");
  detail.innerHTML = "";
  try {
    const res = await api(`/api/jobs/${jobId}`);
    const header = h("div", { id: "job-detail-header" },
      h("div", {},
        h("strong", {}, res.label),
        " ",
        h("span", { class: `job-status-${res.status}` }, res.status),
      ),
      h("button", {
        class: "danger" + (res.status !== "running" ? " hidden" : ""),
        onClick: async () => {
          await api(`/api/jobs/${jobId}/cancel`, { method: "POST" });
          setStatus("cancel signal sent", "success");
        },
      }, "cancel"),
      h("button", { class: "ghost", onClick: () => loadJobs(jobId) }, "refresh"),
    );
    const log = h("div", { id: "job-log" });
    for (const ev of res.events) {
      log.appendChild(renderLogLine(ev));
    }
    detail.appendChild(header);
    detail.appendChild(log);
    log.scrollTop = log.scrollHeight;

    // Open SSE stream for live updates if running
    if (res.status === "running") {
      const lastSeq = res.events.length ? res.events[res.events.length - 1].seq : 0;
      const sse = new EventSource(`/api/jobs/${jobId}/stream?since=${lastSeq}`);
      state.jobStream = sse;
      sse.onmessage = (e) => {
        let payload;
        try { payload = JSON.parse(e.data); } catch { return; }
        if (payload.kind === "terminal") {
          sse.close();
          state.jobStream = null;
          loadJobs(jobId);
          return;
        }
        log.appendChild(renderLogLine(payload));
        log.scrollTop = log.scrollHeight;
      };
      sse.onerror = () => {
        sse.close();
        state.jobStream = null;
      };
    }
  } catch (e) {
    detail.textContent = `failed: ${e.message}`;
  }
}

function renderLogLine(ev) {
  return h("div", { class: `log-${ev.kind}` }, ev.text);
}

document.getElementById("refresh-jobs").addEventListener("click", () => loadJobs(state.currentJob));

// ==============================================================
// Leaderboards tab
// ==============================================================
async function loadLeaderboards() {
  try {
    const res = await api("/api/leaderboards");
    state.leaderboards = res.experiments;
    renderLbList();
  } catch (e) {
    document.getElementById("lb-list").textContent = `failed: ${e.message}`;
  }
}

function renderLbList() {
  const container = document.getElementById("lb-list");
  container.innerHTML = "";
  if (state.leaderboards.length === 0) {
    container.appendChild(h("p", { class: "muted" }, "No experiments with leaderboards yet."));
    return;
  }
  for (const lb of state.leaderboards) {
    container.appendChild(h("div", {
      class: "lb-item" + (state.currentLeaderboard === lb.name ? " active" : ""),
      onClick: () => selectLeaderboard(lb.name),
    },
      h("div", { class: "lb-name" }, lb.name),
      h("div", { class: "lb-meta" }, `${lb.num_runs} runs${lb.has_report ? " · report" : ""}`),
    ));
  }
}

async function selectLeaderboard(name) {
  state.currentLeaderboard = name;
  renderLbList();
  const detail = document.getElementById("lb-detail");
  detail.innerHTML = "loading…";
  try {
    const res = await api(`/api/leaderboards/${encodeURIComponent(name)}`);
    const rows = res.rows;
    detail.innerHTML = "";
    detail.appendChild(h("div", { class: "panel-header", style: { padding: "0 0 10px" } },
      h("h3", {}, name),
      h("button", {
        onClick: async () => {
          try {
            await api(`/api/leaderboards/${encodeURIComponent(name)}/regenerate-report`, { method: "POST" });
            setStatus("report regenerated", "success");
            selectLeaderboard(name);
          } catch (e) { setStatus(`report failed: ${e.message}`, "error"); }
        }
      }, "Regenerate report"),
    ));
    if (rows.length > 0) {
      const cols = Object.keys(rows[0]);
      const hidden = new Set(["params_json", "error", "weights"]);
      const visible = cols.filter(c => !hidden.has(c));
      const table = h("table", { class: "lb-table" },
        h("thead", {}, h("tr", {}, ...visible.map(c => h("th", {}, c)))),
        h("tbody", {}, ...rows.map(r => h("tr", {}, ...visible.map(c => h("td", {}, r[c] != null ? String(r[c]) : "")))))
      );
      detail.appendChild(table);
    } else {
      detail.appendChild(h("p", { class: "muted" }, "leaderboard is empty"));
    }
    // Markdown report (auto-generated by grid run)
    try {
      const rep = await api(`/api/leaderboards/${encodeURIComponent(name)}/report`);
      detail.appendChild(h("pre", { class: "report-md" }, rep.markdown));
    } catch {}
  } catch (e) {
    detail.textContent = `failed: ${e.message}`;
  }
}

document.getElementById("refresh-leaderboards").addEventListener("click", loadLeaderboards);

// ==============================================================
// Init
// ==============================================================
loadModules();
