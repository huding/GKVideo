const $ = (id) => document.getElementById(id);

let mode = "text2video";
const jobs = new Map();
const pollers = new Map();

// ── Pagination state (khai báo sớm, dùng bởi updateEmpty / upsertJob) ──
const PAGE_SIZE = 20;
let currentPage = 0;   // 0-based
let totalJobs = 0;
let isLoadingPage = false;

const FPS = 24, STEPS = 8, CFG = 1.0;
const ASPECTS = { "16:9": {w:16,h:9}, "9:16": {w:9,h:16}, "1:1": {w:1,h:1}, "4:3": {w:4,h:3} };
const RESOLUTIONS = { "480p": 480, "720p": 704, "1080p": 1024 };
const DURATIONS = { 3: 73, 5: 121, 8: 193 };
const STATUS = { queued: "Chờ xử lý", running: "Đang tạo", done: "Hoàn thành", error: "Lỗi" };

function runningLabel(job) {
  const pct = Math.round((job.progress || 0) * 100);
  if (job.status !== "running") return STATUS[job.status] || job.status;
  if (pct < 14) return `Chuẩn bị · ${pct}%`;
  if (pct < 93) return `Đang tạo · ${pct}%`;
  return `Xuất video · ${pct}%`;
}
const MODE = { text2video: "Văn bản", image2video: "Ảnh" };

let selectedAspect = "16:9";
let selectedResolution = "720p";
let selectedDuration = 5;

// ── Utils ──

function snap32(n) { return Math.round(n / 32) * 32; }

function calcDimensions(aspect, resolution) {
  const { w: aw, h: ah } = ASPECTS[aspect];
  const base = RESOLUTIONS[resolution];
  let width, height;
  if (aw >= ah) { height = base; width = base * aw / ah; }
  else { width = base; height = base * ah / aw; }
  const scale = Math.min(1, 1280 / width, 1280 / height);
  width = snap32(width * scale);
  height = snap32(height * scale);
  return { width: Math.max(256, width), height: Math.max(256, height) };
}

function buildParams() {
  const { width, height } = calcDimensions(selectedAspect, selectedResolution);
  return {
    prompt: $("prompt").value.trim(),
    negative_prompt: $("negative").value.trim(),
    width, height,
    frames: DURATIONS[selectedDuration],
    fps: FPS, steps: STEPS, cfg: CFG,
    seed: $("randomSeed").checked ? 0 : (+$("seed").value || 0),
  };
}

function updateSizePreview() {
  const { width, height } = calcDimensions(selectedAspect, selectedResolution);
  $("sizePreview").textContent = `${width} × ${height} · ${selectedDuration} giây`;
}

function esc(s) {
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function cleanPrompt(s) {
  return String(s).replace(/\r\n/g, " ").replace(/\s+/g, " ").trim();
}

function formatDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch { return ""; }
}

function formatDurationSec(sec) {
  if (sec == null || sec < 0) return "";
  const s = Math.floor(sec);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  if (m < 60) return r ? `${m}m ${r}s` : `${m}m`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm ? `${h}h ${rm}m` : `${h}h`;
}

function elapsedSec(job) {
  if (!job.started_at) return null;
  if (job.elapsed_sec != null && (job.status === "done" || job.status === "error")) {
    return job.elapsed_sec;
  }
  const start = new Date(job.started_at);
  if (job.status === "done" || job.status === "error") {
    if (!job.finished_at) return null;
    return Math.max(0, Math.floor((new Date(job.finished_at) - start) / 1000));
  }
  if (job.status === "running") {
    return Math.max(0, Math.floor((Date.now() - start) / 1000));
  }
  return null;
}

function queueWaitSec(job) {
  if (job.status !== "queued" || !job.created_at) return null;
  return Math.max(0, Math.floor((Date.now() - new Date(job.created_at)) / 1000));
}

function jobSpecs(job) {
  const parts = [];
  if (job.aspect) parts.push(job.aspect);
  if (job.resolution) parts.push(job.resolution);
  if (job.duration_sec) parts.push(`${job.duration_sec}s`);
  if (job.width && job.height) parts.push(`${job.width}×${job.height}`);
  return parts.join(" · ") || "—";
}

function jobTiming(job) {
  const elapsed = formatDurationSec(elapsedSec(job));
  if (job.status === "queued") {
    const wait = formatDurationSec(queueWaitSec(job));
    return wait ? `Chờ ${wait}` : "Chờ xử lý";
  }
  if (job.status === "running") {
    return elapsed ? `Đã chạy ${elapsed} · ${runningLabel(job)}` : runningLabel(job);
  }
  if (job.status === "done") {
    const doneAt = job.finished_at ? formatDate(job.finished_at) : "";
    const total = elapsed ? ` (${elapsed})` : "";
    return doneAt ? `Hoàn thành ${doneAt}${total}` : (elapsed ? `Hoàn thành · ${elapsed}` : "Hoàn thành");
  }
  if (job.status === "error") {
    const doneAt = job.finished_at ? formatDate(job.finished_at) : "";
    return doneAt ? `Lỗi lúc ${doneAt}` : "Lỗi";
  }
  return "";
}

let toastTimer;
function toast(msg, type = "") {
  const el = $("toast");
  el.textContent = msg;
  el.className = "toast" + (type ? " " + type : "");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
}

let confirmResolve;
function confirmDialog(title, msg, okLabel = "Xóa") {
  return new Promise((resolve) => {
    confirmResolve = resolve;
    $("confirmTitle").textContent = title;
    $("confirmMsg").textContent = msg;
    $("confirmOk").textContent = okLabel;
    $("confirmModal").hidden = false;
  });
}

$("confirmModal").addEventListener("click", (e) => {
  if (e.target.dataset.dismiss !== undefined) {
    $("confirmModal").hidden = true;
    confirmResolve?.(false);
  }
});
$("confirmOk").addEventListener("click", () => {
  $("confirmModal").hidden = true;
  confirmResolve?.(true);
});

function updateEmpty() {
  $("galleryEmpty").hidden = totalJobs > 0;
  $("jobCount").textContent = `${totalJobs} video`;
  const hasFinished = [...jobs.values()].some((j) => j.status === "done" || j.status === "error");
  $("cleanupBtn").hidden = !hasFinished;
}

// ── Option groups ──

function initOptions(groupId, attr, initial, onPick) {
  const group = $(groupId);
  group.querySelectorAll(".option").forEach((btn) => {
    btn.addEventListener("click", () => {
      group.querySelectorAll(".option").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      onPick(btn.dataset[attr]);
    });
  });
  onPick(initial);
}

function applyProfileLimits(cfg) {
  const res = cfg.allowed_resolutions || ["480p", "720p", "1080p"];
  const dur = (cfg.allowed_durations || [3, 5, 8]).map(Number);

  document.querySelectorAll("#resolutionGroup .option").forEach((btn) => {
    const ok = res.includes(btn.dataset.resolution);
    btn.disabled = !ok;
    btn.classList.toggle("disabled", !ok);
  });
  if (!res.includes(selectedResolution)) {
    selectedResolution = res.includes("720p") ? "720p" : res[0];
    document.querySelectorAll("#resolutionGroup .option").forEach((b) => {
      b.classList.toggle("active", b.dataset.resolution === selectedResolution);
    });
  }

  document.querySelectorAll("#durationGroup .option").forEach((btn) => {
    const d = +btn.dataset.duration;
    const ok = dur.includes(d);
    btn.disabled = !ok;
    btn.classList.toggle("disabled", !ok);
  });
  if (!dur.includes(selectedDuration)) {
    selectedDuration = dur.includes(5) ? 5 : dur[0];
    document.querySelectorAll("#durationGroup .option").forEach((b) => {
      b.classList.toggle("active", +b.dataset.duration === selectedDuration);
    });
  }

  if (cfg.vram_profile === "max-gpu") {
    $("sizePreview").title = "Profile max-gpu: tối đa 720p · 8s (1080p bị khóa để tránh OOM)";
  }
  updateSizePreview();
}

async function loadUiConfig() {
  try {
    const cfg = await (await fetch("/ui/config")).json();
    applyProfileLimits(cfg);
  } catch { /* ignore */ }
}

initOptions("aspectGroup", "aspect", selectedAspect, (v) => { selectedAspect = v; updateSizePreview(); });
initOptions("resolutionGroup", "resolution", selectedResolution, (v) => { selectedResolution = v; updateSizePreview(); });
initOptions("durationGroup", "duration", String(selectedDuration), (v) => { selectedDuration = +v; updateSizePreview(); });
updateSizePreview();
loadUiConfig();

// ── Mode ──

document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    mode = btn.dataset.mode;
    const show = mode === "image2video";
    document.querySelector(".image-only").hidden = !show;
    $("image").required = show;
  });
});

$("prompt").addEventListener("input", () => { $("promptCount").textContent = $("prompt").value.length; });
$("randomSeed").addEventListener("change", () => { $("seed").disabled = $("randomSeed").checked; });

// ── Image picker (chỉ dùng ở chế độ Ảnh → Video) ──

const imagePicker = $("imagePicker");
const imageInput = $("image");
const preview = $("preview");
let previewUrl = null;

function setImage(file) {
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  if (!file) {
    preview.src = "";
    $("uploadEmpty").hidden = false;
    $("uploadFilled").hidden = true;
    imageInput.value = "";
    return;
  }
  previewUrl = URL.createObjectURL(file);
  preview.src = previewUrl;
  $("imageName").textContent = file.name;
  $("uploadEmpty").hidden = true;
  $("uploadFilled").hidden = false;
}

function pickImageFile(file) {
  if (!file?.type.startsWith("image/")) {
    toast("Vui lòng chọn file ảnh", "err");
    return;
  }
  const dt = new DataTransfer();
  dt.items.add(file);
  imageInput.files = dt.files;
  setImage(file);
}

imageInput.addEventListener("change", (e) => setImage(e.target.files[0] || null));
$("changeImage").addEventListener("click", () => imageInput.click());
$("clearImage").addEventListener("click", (e) => { e.preventDefault(); setImage(null); });

imagePicker.addEventListener("dragover", (e) => { e.preventDefault(); imagePicker.classList.add("dragover"); });
imagePicker.addEventListener("dragleave", () => imagePicker.classList.remove("dragover"));
imagePicker.addEventListener("drop", (e) => {
  e.preventDefault();
  imagePicker.classList.remove("dragover");
  if (mode !== "image2video") return;
  pickImageFile(e.dataTransfer.files[0]);
});

// ── Health ──

async function pollHealth() {
  const el = $("comfyStatus");
  try {
    const d = await (await fetch("/health")).json();
    el.className = "status-pill " + (d.comfyui ? "ok" : "err");
    el.querySelector(".status-text").textContent = d.comfyui ? "Sẵn sàng" : "ComfyUI chưa chạy";
  } catch {
    el.className = "status-pill err";
    el.querySelector(".status-text").textContent = "Mất kết nối";
  }
}
pollHealth();
setInterval(pollHealth, 5000);

// ── Submit ──

$("genForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("submitBtn");
  btn.disabled = true;
  try {
    const body = buildParams();
    if (!body.prompt) { toast("Vui lòng nhập mô tả video", "err"); return; }

    let r, job;
    if (mode === "text2video") {
      r = await fetch("/ui/text-to-video", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } else {
      if (!imageInput.files[0]) { toast("Vui lòng chọn ảnh bắt đầu", "err"); return; }
      const fd = new FormData();
      Object.entries(body).forEach(([k, v]) => fd.append(k, v));
      fd.append("image", imageInput.files[0]);
      r = await fetch("/ui/image-to-video", { method: "POST", body: fd });
    }
    job = await r.json();
    if (!r.ok) throw new Error(job.detail || "Lỗi tạo job");
    if (job.id) { upsertJob(job); trackJob(job.id); toast("Đã thêm vào hàng đợi", "ok"); }
  } catch (err) { toast(err.message || "Lỗi tạo job", "err"); }
  finally { btn.disabled = false; }
});

// ── Gallery ──

function renderPlaceholder(job, { error = false } = {}) {
  const pct = Math.round((job.progress || 0) * 100);
  const ref = job.ref_image_url || "";
  const refBg = ref
    ? `<img class="card-ref-bg" src="${ref}" alt="" loading="lazy" />`
    : "";
  const overlayClass = error ? "card-placeholder-overlay is-error" : "card-placeholder-overlay";
  const inner = error
    ? `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg><span>Tạo thất bại</span>`
    : `<div class="spinner"></div><span>${runningLabel(job)}</span><div class="prog-bar"><i style="width:${pct}%"></i></div>`;
  return `<div class="card-placeholder${ref ? " has-ref" : ""}">${refBg}<div class="${overlayClass}">${inner}</div></div>`;
}

function renderMedia(job) {
  if (job.video_url) {
    const poster = job.thumb_url || job.ref_image_url || "";
    const posterAttr = poster ? ` poster="${poster}"` : "";
    return `<video class="card-video" src="${job.video_url}"${posterAttr} controls preload="metadata" playsinline></video>`;
  }

  if (job.status === "error") {
    return renderPlaceholder(job, { error: true });
  }

  if (job.thumb_url && !job.ref_image_url) {
    return `<img class="card-thumb" src="${job.thumb_url}" alt="" loading="lazy" />`;
  }

  return renderPlaceholder(job);
}

function renderCard(job) {
  const pct = Math.round((job.progress || 0) * 100);
  const canRetry = job.status === "done" || job.status === "error";
  const canDelete = job.status !== "running";
  const deleteLabel = job.status === "queued" ? "Hủy" : "Xóa";
  const prompt = cleanPrompt(job.prompt);

  const err = job.error ? `<div class="card-error" title="${esc(job.error)}">${esc(job.error)}</div>` : "";

  const dl = job.video_url
    ? `<a class="btn-sm download" href="${job.video_url}" download><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 21h16"/></svg>Tải</a>`
    : "";

  const retryClass = job.status === "error" ? " retry primary" : " retry";

  return `
    <div class="card-media">${renderMedia(job)}</div>
    <div class="card-body">
      <div class="card-top">
        <p class="card-prompt" title="${esc(prompt)}">${esc(prompt)}</p>
        <span class="badge ${job.status}">${STATUS[job.status] || job.status}</span>
      </div>
      <div class="card-specs">${esc(jobSpecs(job))}</div>
      <div class="card-meta">${MODE[job.mode] || job.mode} · Tạo ${formatDate(job.created_at)}</div>
      <div class="card-timing" data-job-id="${job.id}">${esc(jobTiming(job))}</div>
      ${err}
      <div class="card-actions">
        ${dl}
        <button type="button" class="btn-sm${retryClass}" data-action="retry" data-id="${job.id}" ${canRetry ? "" : "disabled"}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 4v6h6M23 20v-6h-6"/><path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 0 1 3.51 15"/></svg>
          Thử lại
        </button>
        <button type="button" class="btn-sm danger" data-action="delete" data-id="${job.id}" ${canDelete ? "" : "disabled"}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>
          ${deleteLabel}
        </button>
      </div>
    </div>`;
}

function upsertJob(job) {
  jobs.set(job.id, job);
  let card = document.getElementById("card-" + job.id);
  if (!card) {
    // New job submitted — if we're not on page 0, jump there so user sees it.
    if (currentPage !== 0) {
      loadPage(0);
      return;
    }
    // On page 0: inject at top, evict last card if over PAGE_SIZE.
    card = document.createElement("article");
    card.className = "card";
    card.id = "card-" + job.id;
    const gallery = $("gallery");
    const empty = $("galleryEmpty");
    if (empty && !empty.hidden) {
      gallery.appendChild(card);
    } else {
      gallery.prepend(card);
    }
    totalJobs = Math.max(totalJobs, jobs.size);
    // Drop overflowing card from DOM (it lives on next page)
    const cards = gallery.querySelectorAll(".card");
    if (cards.length > PAGE_SIZE) cards[cards.length - 1].remove();
  } else {
    card.innerHTML = renderCard(job);
    updateEmpty();
    updatePager();
    return;
  }
  card.innerHTML = renderCard(job);
  updateEmpty();
  updatePager();
}

function removeJob(id) {
  jobs.delete(id);
  document.getElementById("card-" + id)?.remove();
  const t = pollers.get(id);
  if (t) { clearTimeout(t); pollers.delete(id); }
  totalJobs = Math.max(0, totalJobs - 1);
  // Reload current page to backfill the gap from next page
  loadPage(Math.min(currentPage, Math.max(0, totalPages() - 1)));
}

function trackJob(id) {
  const tick = async () => {
    try {
      const r = await fetch("/ui/jobs/" + id);
      if (r.status === 404) {
        removeJob(id);
        return;
      }
      const job = await r.json();
      if (!r.ok) return;
      upsertJob(job);
      if (job.status === "done" || job.status === "error") {
        pollers.delete(id);
        if (job.status === "done") toast("Video hoàn thành!", "ok");
        return;
      }
    } catch { /* retry */ }
    pollers.set(id, setTimeout(tick, 2000));
  };
  tick();
}

// ── Card actions ──

$("gallery").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-action]");
  if (!btn || btn.disabled) return;
  const id = btn.dataset.id;
  const action = btn.dataset.action;

  if (action === "retry") {
    btn.disabled = true;
    try {
      const r = await fetch("/ui/jobs/" + id + "/retry", { method: "POST" });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || "Lỗi thử lại");
      upsertJob(data);
      trackJob(data.id);
      toast("Đã tạo job mới", "ok");
    } catch (err) { toast(err.message, "err"); btn.disabled = false; }
  }

  if (action === "delete") {
    const job = jobs.get(id);
    const isQueued = job?.status === "queued";
    const ok = await confirmDialog(
      isQueued ? "Hủy job đang chờ?" : "Xóa video?",
      isQueued
        ? "Job sẽ bị xóa khỏi hàng chờ và không được tạo video."
        : "Video và file đính kèm sẽ bị xóa vĩnh viễn."
    );
    if (!ok) return;
    btn.disabled = true;
    try {
      const r = await fetch("/ui/jobs/" + id, { method: "DELETE" });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || (isQueued ? "Lỗi hủy" : "Lỗi xóa"));
      removeJob(id);
      toast(isQueued ? "Đã hủy" : "Đã xóa", "ok");
    } catch (err) { toast(err.message, "err"); btn.disabled = false; }
  }
});

$("cleanupBtn").addEventListener("click", async () => {
  const finished = [...jobs.values()].filter((j) => j.status === "done" || j.status === "error");
  if (!finished.length) return;
  const ok = await confirmDialog(
    "Xóa job cũ?",
    `Xóa ${finished.length} video đã hoàn thành hoặc lỗi. Job đang chạy sẽ được giữ lại.`,
    "Xóa tất cả"
  );
  if (!ok) return;
  const btn = $("cleanupBtn");
  btn.disabled = true;
  try {
    const r = await fetch("/ui/jobs", { method: "DELETE" });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || "Lỗi dọn dẹp");
    toast(`Đã xóa ${data.deleted || finished.length} job`, "ok");
    // Stop pollers for deleted jobs, then reload current page cleanly
    finished.forEach((j) => {
      const t = pollers.get(j.id);
      if (t) { clearTimeout(t); pollers.delete(j.id); }
    });
    await loadPage(0);
  } catch (err) { toast(err.message, "err"); }
  finally { btn.disabled = false; }
});

// ── Pagination ──

function totalPages() { return Math.max(1, Math.ceil(totalJobs / PAGE_SIZE)); }

function updatePager() {
  const pages = totalPages();
  const pager = $("pager");
  pager.hidden = totalJobs <= PAGE_SIZE;
  $("pageInfo").textContent = `${currentPage + 1} / ${pages}`;
  $("prevPage").disabled = currentPage === 0;
  $("nextPage").disabled = currentPage >= pages - 1;
}

async function loadPage(page) {
  if (isLoadingPage) return;
  isLoadingPage = true;
  currentPage = page;
  try {
    const offset = page * PAGE_SIZE;
    const [countD, list] = await Promise.all([
      fetch("/ui/jobs/count").then(r => r.json()),
      fetch(`/ui/jobs?limit=${PAGE_SIZE}&offset=${offset}`).then(r => r.json()),
    ]);
    totalJobs = countD.total || 0;

    // Stop polling jobs that are no longer on this page
    const currentIds = new Set(list.map(j => j.id));
    for (const [id, t] of pollers.entries()) {
      if (!currentIds.has(id)) { clearTimeout(t); pollers.delete(id); }
    }

    // Clear gallery, repopulate in display order (newest first)
    const gallery = $("gallery");
    gallery.querySelectorAll(".card").forEach(c => c.remove());
    jobs.clear();

    list.forEach(j => {
      jobs.set(j.id, j);
      const card = document.createElement("article");
      card.className = "card";
      card.id = "card-" + j.id;
      card.innerHTML = renderCard(j);
      gallery.appendChild(card);
      if (j.status === "queued" || j.status === "running") trackJob(j.id);
    });

    updateEmpty();
    updatePager();
  } catch { /* ignore */ }
  finally { isLoadingPage = false; }
}

$("prevPage").addEventListener("click", () => { if (currentPage > 0) loadPage(currentPage - 1); });
$("nextPage").addEventListener("click", () => { if (currentPage < totalPages() - 1) loadPage(currentPage + 1); });

// ── Load history ──

async function loadHistory() {
  await loadPage(0);
}
loadHistory();

function applyVideoFullscreenFit() {
  const fs = document.fullscreenElement || document.webkitFullscreenElement;
  document.querySelectorAll("video.card-video").forEach((v) => {
    v.style.objectFit = v === fs ? "contain" : "";
  });
}
document.addEventListener("fullscreenchange", applyVideoFullscreenFit);
document.addEventListener("webkitfullscreenchange", applyVideoFullscreenFit);

setInterval(() => {
  for (const job of jobs.values()) {
    if (job.status !== "queued" && job.status !== "running") continue;
    const el = document.querySelector(`.card-timing[data-job-id="${job.id}"]`);
    if (el) el.textContent = jobTiming(job);
  }
}, 1000);