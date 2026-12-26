const state = {
  imageFile: null,
  videoFile: null,
  cameraStream: null,
  cameraTimer: null,
  cameraInFlight: false,
  serverStreamActive: false,
};

const els = {
  healthDot: document.getElementById("health-dot"),
  healthText: document.getElementById("health-text"),
  statTotal: document.getElementById("stat-total"),
  statHigh: document.getElementById("stat-high"),
  statMedium: document.getElementById("stat-medium"),
  statPeak: document.getElementById("stat-peak"),
  confSlider: document.getElementById("conf-slider"),
  confValue: document.getElementById("conf-value"),
  imageDropzone: document.getElementById("image-dropzone"),
  imageInput: document.getElementById("image-input"),
  imageFileName: document.getElementById("image-file-name"),
  runImageBtn: document.getElementById("run-image-btn"),
  videoDropzone: document.getElementById("video-dropzone"),
  videoInput: document.getElementById("video-input"),
  videoFileName: document.getElementById("video-file-name"),
  strideInput: document.getElementById("stride-input"),
  runVideoBtn: document.getElementById("run-video-btn"),
  startCamBtn: document.getElementById("start-browser-cam-btn"),
  stopCamBtn: document.getElementById("stop-browser-cam-btn"),
  serverStreamBtn: document.getElementById("toggle-server-stream-btn"),
  webcamVideo: document.getElementById("webcam-video"),
  serverStreamImg: document.getElementById("server-stream-img"),
  cameraPlaceholder: document.getElementById("camera-placeholder"),
  resultBadge: document.getElementById("result-badge"),
  resultImage: document.getElementById("result-image"),
  resultPlaceholder: document.getElementById("result-placeholder"),
  resultSummary: document.getElementById("result-summary"),
  detectionsList: document.getElementById("detections-list"),
  safetyBox: document.getElementById("safety-box"),
  safetyList: document.getElementById("safety-list"),
  riskFilter: document.getElementById("risk-filter"),
  clearHistoryBtn: document.getElementById("clear-history-btn"),
  historyTbody: document.getElementById("history-tbody"),
};

function getConfidence() {
  return (Number(els.confSlider.value) / 100).toFixed(2);
}

function setBadge(text, risk) {
  els.resultBadge.textContent = text;
  els.resultBadge.className = "badge";
  if (risk === "HIGH RISK") {
    els.resultBadge.classList.add("badge-high");
  } else if (risk === "MEDIUM RISK") {
    els.resultBadge.classList.add("badge-medium");
  } else if (risk === "LOW RISK") {
    els.resultBadge.classList.add("badge-low");
  } else if (risk === "SAFE") {
    els.resultBadge.classList.add("badge-safe");
  } else {
    els.resultBadge.classList.add("badge-neutral");
  }
}

async function refreshHealth() {
  try {
    const res = await fetch("/health");
    if (!res.ok) throw new Error("Health check failed");
    const data = await res.json();
    els.healthDot.className = `status-dot ${data.model_exists ? "ok" : "error"}`;
    els.healthText.textContent = data.model_exists
      ? `Online • v${data.version}`
      : `Model missing (${data.model_path})`;
  } catch {
    els.healthDot.className = "status-dot error";
    els.healthText.textContent = "API Offline";
  }
}

async function refreshStatsAndHistory() {
  try {
    const statsRes = await fetch("/detections/stats");
    if (statsRes.ok) {
      const stats = await statsRes.json();
      els.statTotal.textContent = String(stats.total_detections);
      els.statHigh.textContent = String(stats.high_risk_count);
      els.statMedium.textContent = String(stats.medium_risk_count);
      els.statPeak.textContent = `${Math.round(stats.peak_confidence * 100)}%`;
    }

    const filter = els.riskFilter.value;
    const url = filter
      ? `/detections?risk_level=${encodeURIComponent(filter)}`
      : "/detections";
    const histRes = await fetch(url);
    if (!histRes.ok) return;
    const rows = await histRes.json();

    els.historyTbody.innerHTML = "";
    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.className = "empty-cell";
      td.textContent = "No detections recorded yet.";
      tr.appendChild(td);
      els.historyTbody.appendChild(tr);
      return;
    }

    for (const item of rows) {
      const tr = document.createElement("tr");
      const createdAt = typeof item.created_at === "string" ? item.created_at.replace("T", " ").slice(0, 19) : "—";
      const confidencePct = Number.isFinite(Number(item.confidence)) ? `${Math.round(Number(item.confidence) * 100)}%` : "0%";
      const values = [
        createdAt,
        String(item.source || "—"),
        String(item.risk_level || "SAFE"),
        confidencePct,
        String(Number(item.detections_count) || 0),
        String(item.location || "—"),
      ];
      for (const val of values) {
        const td = document.createElement("td");
        td.textContent = val;
        tr.appendChild(td);
      }
      const snapTd = document.createElement("td");
      if (item.snapshot_path) {
        const filename = item.snapshot_path.split(/[\\/]/).pop();
        const link = document.createElement("a");
        link.href = `/snapshots/${encodeURIComponent(filename)}`;
        link.target = "_blank";
        link.rel = "noopener";
        link.textContent = "View";
        snapTd.appendChild(link);
      } else {
        snapTd.textContent = "—";
      }
      tr.appendChild(snapTd);
      els.historyTbody.appendChild(tr);
    }
  } catch {
    // Keep existing UI state if refresh fails transiently
  }
}

function renderImageResult(data) {
  if (data.annotated_image_base64) {
    els.resultImage.src = `data:image/jpeg;base64,${data.annotated_image_base64}`;
    els.resultImage.hidden = false;
    els.resultPlaceholder.hidden = true;
  }

  setBadge(
    data.snake_detected ? `${data.risk_level} (${Math.round(data.highest_confidence * 100)}%)` : "No Snake Detected",
    data.snake_detected ? data.risk_level : "SAFE",
  );

  els.resultSummary.innerHTML = "";
  const metrics = [
    ["Detections", String(data.detections_count)],
    ["Peak Confidence", `${Math.round(data.highest_confidence * 100)}%`],
    ["Latency", `${data.processing_time_ms} ms`],
    ["Resolution", `${data.image_width}x${data.image_height}`],
  ];
  for (const [label, val] of metrics) {
    const div = document.createElement("div");
    div.className = "summary-item";
    div.textContent = `${label}: ${val}`;
    els.resultSummary.appendChild(div);
  }
  els.resultSummary.hidden = false;

  els.detectionsList.innerHTML = "";
  for (const det of (Array.isArray(data.detections) ? data.detections : [])) {
    const li = document.createElement("li");
    const cls = String(det.class_name || "snake").toUpperCase();
    const pct = Number.isFinite(Number(det.confidence)) ? Math.round(Number(det.confidence) * 100) : 0;
    const bbox = Array.isArray(det.bbox) ? det.bbox.join(", ") : "";
    li.textContent = `${cls} • ${pct}% • ${det.risk_level || "UNKNOWN"} • Box [${bbox}]`;
    els.detectionsList.appendChild(li);
  }

  els.safetyList.innerHTML = "";
  if (data.safety_instructions && data.safety_instructions.length) {
    for (const tip of data.safety_instructions) {
      const li = document.createElement("li");
      li.textContent = tip;
      els.safetyList.appendChild(li);
    }
    els.safetyBox.hidden = false;
  } else {
    els.safetyBox.hidden = true;
  }
}

function renderVideoResult(data) {
  els.resultImage.hidden = true;
  els.resultPlaceholder.hidden = false;
  els.resultPlaceholder.textContent = `Video analysis complete: ${data.frames_processed} frames scanned.`;

  setBadge(
    data.detections_found > 0 ? `${data.risk_level} (${data.detections_found} hits)` : "No Snakes Found",
    data.detections_found > 0 ? data.risk_level : "SAFE",
  );

  els.resultSummary.innerHTML = "";
  const metrics = [
    ["Frames Scanned", String(data.frames_processed)],
    ["Detections Found", String(data.detections_found)],
    ["Peak Confidence", `${Math.round(data.peak_confidence * 100)}%`],
    ["Latency", `${data.processing_time_ms} ms`],
  ];
  for (const [label, val] of metrics) {
    const div = document.createElement("div");
    div.className = "summary-item";
    div.textContent = `${label}: ${val}`;
    els.resultSummary.appendChild(div);
  }
  els.resultSummary.hidden = false;

  els.detectionsList.innerHTML = "";
  const frameList = Array.isArray(data.frame_detections) ? data.frame_detections : [];
  for (const frameItem of frameList.slice(0, 15)) {
    const li = document.createElement("li");
    const detCount = Array.isArray(frameItem.detections) ? frameItem.detections.length : 0;
    li.textContent = `Frame #${frameItem.frame_index}: ${detCount} detection(s)`;
    els.detectionsList.appendChild(li);
  }
  els.safetyBox.hidden = true;
}

function wireDropzone(dropzone, input, onFile) {
  dropzone.addEventListener("click", () => input.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      input.click();
    }
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]);
  });
  input.addEventListener("change", () => {
    if (input.files[0]) onFile(input.files[0]);
  });
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => {
      t.classList.remove("active");
      t.setAttribute("aria-selected", "false");
    });
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    tab.classList.add("active");
    tab.setAttribute("aria-selected", "true");
    document.getElementById(`panel-${tab.dataset.tab}`).classList.add("active");
  });
});

els.confSlider.addEventListener("input", () => {
  els.confValue.textContent = `${els.confSlider.value}%`;
});

wireDropzone(els.imageDropzone, els.imageInput, (file) => {
  state.imageFile = file;
  els.imageFileName.textContent = file.name;
  els.runImageBtn.disabled = false;
});

wireDropzone(els.videoDropzone, els.videoInput, (file) => {
  state.videoFile = file;
  els.videoFileName.textContent = file.name;
  els.runVideoBtn.disabled = false;
});

els.runImageBtn.addEventListener("click", async () => {
  if (!state.imageFile) return;
  els.runImageBtn.disabled = true;
  setBadge("Analyzing...", "");
  try {
    const form = new FormData();
    form.append("file", state.imageFile);
    const res = await fetch(`/detect?conf=${getConfidence()}`, {
      method: "POST",
      body: form,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Detection failed");
    renderImageResult(data);
    await refreshStatsAndHistory();
  } catch (err) {
    setBadge(err.message, "HIGH RISK");
  } finally {
    els.runImageBtn.disabled = false;
  }
});

els.runVideoBtn.addEventListener("click", async () => {
  if (!state.videoFile) return;
  els.runVideoBtn.disabled = true;
  setBadge("Scanning Video...", "");
  try {
    const form = new FormData();
    form.append("file", state.videoFile);
    const stride = Math.max(1, Number(els.strideInput.value) || 5);
    const res = await fetch(`/detect-video?conf=${getConfidence()}&stride=${stride}`, {
      method: "POST",
      body: form,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Video scan failed");
    renderVideoResult(data);
    await refreshStatsAndHistory();
  } catch (err) {
    setBadge(err.message, "HIGH RISK");
  } finally {
    els.runVideoBtn.disabled = false;
  }
});

function stopBrowserCamera() {
  if (state.cameraTimer) {
    clearInterval(state.cameraTimer);
    state.cameraTimer = null;
  }
  state.cameraInFlight = false;
  if (state.cameraStream) {
    state.cameraStream.getTracks().forEach((t) => t.stop());
    state.cameraStream = null;
  }
  els.webcamVideo.srcObject = null;
  els.webcamVideo.hidden = true;
  els.startCamBtn.disabled = false;
  els.stopCamBtn.disabled = true;
  if (!state.serverStreamActive) {
    els.cameraPlaceholder.hidden = false;
  }
}

els.startCamBtn.addEventListener("click", async () => {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setBadge("Browser camera unsupported", "MEDIUM RISK");
    return;
  }
  state.serverStreamActive = false;
  els.serverStreamImg.hidden = true;
  els.serverStreamImg.src = "";

  try {
    state.cameraStream = await navigator.mediaDevices.getUserMedia({ video: true });
    els.webcamVideo.srcObject = state.cameraStream;
    els.webcamVideo.hidden = false;
    els.cameraPlaceholder.hidden = true;
    els.startCamBtn.disabled = true;
    els.stopCamBtn.disabled = false;

    const canvas = document.createElement("canvas");
    state.cameraTimer = setInterval(() => {
      if (!els.webcamVideo.videoWidth || state.cameraInFlight || !state.cameraStream) return;
      canvas.width = els.webcamVideo.videoWidth;
      canvas.height = els.webcamVideo.videoHeight;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(els.webcamVideo, 0, 0);
      state.cameraInFlight = true;
      canvas.toBlob(async (blob) => {
        if (!blob || !state.cameraStream) {
          state.cameraInFlight = false;
          return;
        }
        const form = new FormData();
        form.append("file", blob, "frame.jpg");
        try {
          const res = await fetch(`/detect?conf=${getConfidence()}&save_snapshot=false`, {
            method: "POST",
            body: form,
          });
          if (res.ok && state.cameraStream) {
            const data = await res.json();
            renderImageResult(data);
            if (data.snake_detected) await refreshStatsAndHistory();
          }
        } catch {
          // Ignore transient frame failure
        } finally {
          state.cameraInFlight = false;
        }
      }, "image/jpeg", 0.85);
    }, 1500);
  } catch (err) {
    setBadge(`Camera error: ${err.message}`, "HIGH RISK");
  }
});

els.stopCamBtn.addEventListener("click", stopBrowserCamera);

els.serverStreamBtn.addEventListener("click", () => {
  stopBrowserCamera();
  state.serverStreamActive = !state.serverStreamActive;
  if (state.serverStreamActive) {
    els.serverStreamImg.src = `/webcam?conf=${getConfidence()}`;
    els.serverStreamImg.hidden = false;
    els.cameraPlaceholder.hidden = true;
    els.serverStreamBtn.textContent = "Stop Server Stream";
  } else {
    els.serverStreamImg.src = "";
    els.serverStreamImg.hidden = true;
    els.cameraPlaceholder.hidden = false;
    els.serverStreamBtn.textContent = "Use Server /webcam Stream";
  }
});

els.riskFilter.addEventListener("change", refreshStatsAndHistory);

els.clearHistoryBtn.addEventListener("click", async () => {
  els.clearHistoryBtn.disabled = true;
  try {
    const res = await fetch("/detections", { method: "DELETE" });
    if (!res.ok) {
      throw new Error("Failed to clear history");
    }
    await refreshStatsAndHistory();
  } catch (err) {
    setBadge(err.message || "Clear history failed", "HIGH RISK");
  } finally {
    els.clearHistoryBtn.disabled = false;
  }
});

refreshHealth();
refreshStatsAndHistory();
