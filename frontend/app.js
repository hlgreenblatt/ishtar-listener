// Vanilla JS only. No build step. Drives the intake form and the companion's
// state via the body[data-state] attribute (see style.css for animations).

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const state = {
  pendingClip: null,   // Analysis from the most recent /api/listen
  pets: [],
};

function setMode(mode) {
  document.body.dataset.state = mode;
  const caption = $("#companion-caption");
  caption.textContent = {
    idle: "listening room is quiet",
    listening: "ears are perked",
    thinking: "thinking it over",
    reporting: "here is what she heard",
    error: "something went sideways",
  }[mode] || "";
}

function showError(msg) {
  setMode("error");
  const el = $("#intake-error");
  el.textContent = msg;
  el.hidden = false;
}

function clearError() {
  $("#intake-error").hidden = true;
}

// --- tab switching ---
$$(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    $$(".tab").forEach((b) => b.classList.remove("active"));
    $$(".intake-form").forEach((f) => f.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.mode === "upload" ? "#upload-form" : "#url-form";
    $(target).classList.add("active");
  });
});

// --- drag/drop on the drop zone ---
const dropZone = $(".drop-zone");
const fileInput = $("#file-input");
const fileName = $("#file-name");
["dragenter", "dragover"].forEach((evt) =>
  dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropZone.classList.add("drag");
  })
);
["dragleave", "drop"].forEach((evt) =>
  dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag");
  })
);
dropZone.addEventListener("drop", (e) => {
  if (e.dataTransfer.files.length) {
    fileInput.files = e.dataTransfer.files;
    fileName.textContent = fileInput.files[0].name;
  }
});
fileInput.addEventListener("change", () => {
  fileName.textContent = fileInput.files[0]?.name || "";
});

// --- submit handlers ---
$("#upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  clearError();
  if (!fileInput.files.length) {
    showError("Pick a file first.");
    return;
  }
  const fd = new FormData();
  fd.append("file", fileInput.files[0]);
  await submitListen(fd);
});

$("#url-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  clearError();
  const url = $("#url-input").value.trim();
  if (!url) {
    showError("Paste a URL.");
    return;
  }
  const fd = new FormData();
  fd.append("url", url);
  await submitListen(fd);
});

async function submitListen(formData) {
  setMode("listening");
  await new Promise((r) => setTimeout(r, 250)); // let the animation land
  setMode("thinking");
  try {
    const resp = await fetch("/api/listen", { method: "POST", body: formData });
    if (!resp.ok) {
      const detail = await resp.json().catch(() => ({ detail: resp.statusText }));
      throw new Error(detail.detail || "analysis failed");
    }
    const data = await resp.json();
    state.pendingClip = data;
    renderResult(data);
    setMode("reporting");
  } catch (err) {
    showError(err.message);
  }
}

function renderResult(a) {
  $("#result").hidden = false;
  $("#observed").textContent = a.observed;
  $("#pattern").textContent = a.pattern;
  $("#conf-fill").style.width = `${Math.round(a.confidence * 100)}%`;
  $("#conf-num").textContent = `${(a.confidence * 100).toFixed(0)}%`;
  $("#maybe").textContent = a.maybe;
  $("#raw-obs").textContent = JSON.stringify(a.observation, null, 2);
  $("#claim-status").textContent = "";
}

// --- pet management ---
async function refreshPets() {
  const resp = await fetch("/api/pets");
  state.pets = resp.ok ? await resp.json() : [];
  renderPets();
}

function renderPets() {
  const sel = $("#pet-select");
  sel.innerHTML = '<option value="">— choose a pet —</option>';
  state.pets.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.pet_id;
    opt.textContent = `${p.name}${p.species_hint ? ` (${p.species_hint})` : ""}`;
    sel.appendChild(opt);
  });

  const list = $("#pets-list");
  list.innerHTML = "";
  state.pets.forEach((p) => {
    const li = document.createElement("li");
    li.innerHTML = `
      <span><strong>${escapeHtml(p.name)}</strong>
        <small> — ${p.clip_ids.length} clip${p.clip_ids.length === 1 ? "" : "s"}</small></span>
      <button data-pet="${p.pet_id}" type="button">View history</button>`;
    list.appendChild(li);
  });
  list.querySelectorAll("button[data-pet]").forEach((b) =>
    b.addEventListener("click", () => viewPetHistory(b.dataset.pet))
  );
}

$("#new-pet-btn").addEventListener("click", () => {
  $("#new-pet-form").hidden = false;
});
$("#cancel-new-pet").addEventListener("click", () => {
  $("#new-pet-form").hidden = true;
});
$("#new-pet-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("#new-pet-name").value.trim();
  const species = $("#new-pet-species").value.trim();
  if (!name) return;
  const resp = await fetch("/api/pets", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ name, species_hint: species || null }),
  });
  if (!resp.ok) {
    $("#claim-status").textContent = "could not create pet";
    return;
  }
  const pet = await resp.json();
  $("#new-pet-name").value = "";
  $("#new-pet-species").value = "";
  $("#new-pet-form").hidden = true;
  await refreshPets();
  $("#pet-select").value = pet.pet_id;
});

$("#claim-btn").addEventListener("click", async () => {
  const petId = $("#pet-select").value;
  if (!petId || !state.pendingClip) {
    $("#claim-status").textContent = "pick a pet first";
    return;
  }
  const resp = await fetch(`/api/pets/${encodeURIComponent(petId)}/claim-clip`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ clip_id: state.pendingClip.clip_id }),
  });
  if (!resp.ok) {
    $("#claim-status").textContent = "could not save clip";
    return;
  }
  $("#claim-status").textContent = "saved to history";
  await refreshPets();
});

async function viewPetHistory(petId) {
  const resp = await fetch(`/api/pets/${encodeURIComponent(petId)}`);
  if (!resp.ok) return;
  const h = await resp.json();
  $("#pet-history").hidden = false;
  $("#pet-history-title").textContent = `${h.profile.name}'s history`;
  const summaryParts = Object.entries(h.pattern_summary).map(
    ([k, v]) => `${k}: ${v}`
  );
  $("#pet-history-summary").textContent = summaryParts.length
    ? `${h.clips.length} clips · ${summaryParts.join(" · ")} · avg confidence ${(h.avg_confidence * 100).toFixed(0)}%`
    : "no clips yet";
  const ol = $("#pet-history-clips");
  ol.innerHTML = "";
  h.clips.forEach((a) => {
    const li = document.createElement("li");
    const when = new Date(a.created_at).toLocaleString();
    li.innerHTML = `<strong>${a.pattern}</strong> <small>${when}</small><br>${escapeHtml(a.observed)}<br><em>${escapeHtml(a.maybe)}</em>`;
    ol.appendChild(li);
  });
}

$("#close-history").addEventListener("click", () => {
  $("#pet-history").hidden = true;
});

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// --- boot ---
setMode("idle");
refreshPets();
