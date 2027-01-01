const $ = (id) => document.getElementById(id);
const state = { base: "http://127.0.0.1:8765", token: "", busy: false, conversationId: null, documentFile: null };

// Instala la caché de la interfaz cuando se sirve en un contexto seguro.
// Nunca se cachean las rutas API ni se persiste el token de conexión.
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js", { scope: "./" })
      .catch(() => { /* La interfaz sigue funcionando aunque el registro offline falle. */ });
  }, { once: true });
}

function setStatus(label, kind = "unknown") {
  $("model-label").textContent = label;
  const dot = $("status-dot");
  dot.style.background = kind === "ready" ? "#5bd4a0" : kind === "error" ? "#e08b78" : "#d5a65a";
  dot.style.boxShadow = kind === "ready" ? "0 0 10px #5bd4a080" : "none";
}
function showConnection() { $("connection-panel").classList.remove("hidden"); }
function hideConnection() { $("connection-panel").classList.add("hidden"); }
function api(path, options = {}) {
  return fetch(state.base.replace(/\/$/, "") + path, {
    ...options,
    headers: { ...(options.headers || {}), Authorization: "Bearer " + state.token }
  });
}

// Visor modal reutilizable para previsualizar archivos locales sin dejar object URLs vivos.
let mediaPreviewDialog = null;
let mediaPreviewUrl = null;
function openMediaPreview(blob, asset) {
  if (!mediaPreviewDialog) {
    const dialog = document.createElement("dialog");
    dialog.className = "media-preview-dialog";
    dialog.setAttribute("aria-label", "Vista previa multimedia");
    const header = document.createElement("div");
    header.className = "media-preview-header";
    const title = document.createElement("strong");
    title.className = "media-preview-title";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "secondary";
    close.textContent = "Cerrar";
    close.addEventListener("click", () => dialog.close());
    const body = document.createElement("div");
    body.className = "media-preview-body";
    header.append(title, close);
    dialog.append(header, body);
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", () => {
      if (mediaPreviewUrl) URL.revokeObjectURL(mediaPreviewUrl);
      mediaPreviewUrl = null;
      body.replaceChildren();
    });
    document.body.append(dialog);
    mediaPreviewDialog = dialog;
  }
  if (mediaPreviewUrl) URL.revokeObjectURL(mediaPreviewUrl);
  mediaPreviewUrl = URL.createObjectURL(blob);
  const title = mediaPreviewDialog.querySelector(".media-preview-title");
  const body = mediaPreviewDialog.querySelector(".media-preview-body");
  title.textContent = asset.filename || "Archivo multimedia";
  body.replaceChildren();
  if (asset.mime_type.startsWith("image/")) {
    const image = document.createElement("img");
    image.src = mediaPreviewUrl;
    image.alt = asset.prompt || "Imagen guardada en la biblioteca";
    body.append(image);
  } else if (asset.mime_type.startsWith("video/")) {
    const video = document.createElement("video");
    video.src = mediaPreviewUrl;
    video.controls = true;
    video.playsInline = true;
    body.append(video);
  }
  const download = document.createElement("a");
  download.href = mediaPreviewUrl;
  download.download = asset.filename || "nexora-media";
  download.className = "media-preview-download";
  download.textContent = "Descargar archivo";
  body.append(download);
  if (!mediaPreviewDialog.open) mediaPreviewDialog.showModal();
}
// Exportar e importar copias JSON de conversaciones. La importación combina sin sobrescribir chats existentes.
$("backup-export").addEventListener("click", async () => {
  if (!state.token) { showConnection(); $("connection-message").textContent = "Conecta NEXORA Core para exportar tus conversaciones."; return; }
  const button = $("backup-export");
  button.disabled = true;
  try {
    const response = await api("/api/v1/conversations/export", { cache: "no-store" });
    if (!response.ok) {
      let detail = "No se pudo crear la copia.";
      try { detail = (await response.json()).error?.message || detail; } catch {}
      throw new Error(detail);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "nexora-conversations-backup.json";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    window.alert("Copia de conversaciones exportada.");
  } catch (error) { window.alert(error.message); }
  finally { button.disabled = false; }
});
$("backup-import").addEventListener("click", () => {
  if (!state.token) { showConnection(); $("connection-message").textContent = "Conecta NEXORA Core para importar una copia."; return; }
  $("backup-file").click();
});
$("backup-file").addEventListener("change", async () => {
  const file = $("backup-file").files?.[0];
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) {
    window.alert("La copia supera el límite de 10 MB.");
    $("backup-file").value = "";
    return;
  }
  if (!window.confirm("Se combinarán las conversaciones de esta copia con las que ya tienes. Las conversaciones existentes no se sobrescribirán. ¿Continuar?")) {
    $("backup-file").value = "";
    return;
  }
  const button = $("backup-import");
  button.disabled = true;
  try {
    const backup = JSON.parse(await file.text());
    const response = await api("/api/v1/conversations/import", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(backup)
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo importar la copia.");
    await loadConversations();
    const result = payload.result || {};
    window.alert("Importación terminada. Conversaciones añadidas: " + result.imported +
      ". Omitidas por existir ya: " + result.skipped + ". Mensajes recuperados: " + result.messages + ".");
  } catch (error) { window.alert(error.message || "El archivo no es una copia JSON válida."); }
  finally { button.disabled = false; $("backup-file").value = ""; }
});
// Búsqueda local del historial: filtra los títulos y las vistas previas ya recibidas.
const historySearch = document.createElement("input");
historySearch.type = "search";
historySearch.id = "history-search";
historySearch.placeholder = "Buscar conversaciones…";
historySearch.setAttribute("aria-label", "Buscar conversaciones");
$("conversation-list").before(historySearch);
historySearch.addEventListener("input", () => {
  const query = historySearch.value.trim().toLocaleLowerCase();
  $("conversation-list").querySelectorAll(".history-row").forEach((row) => {
    const text = (row.querySelector(".history-item")?.textContent || "") + " " +
      (row.querySelector(".history-item")?.title || "");
    row.hidden = !text.toLocaleLowerCase().includes(query);
  });
});
window.nexoraSetDesktopToken = (token) => { state.token = token; checkHealth(); loadConversations(); refreshDesktopModel(); };

async function checkHealth() {
  try {
    const response = await fetch(state.base.replace(/\/$/, "") + "/health", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (data.model?.ready) setStatus("Motor local conectado", "ready");
    else if (data.model?.status === "error") setStatus("Error al cargar el modelo", "error");
    else setStatus("Core activo · Falta configurar modelo", "unknown");
  } catch { setStatus("Motor local desconectado", "error"); }
}
function addMessage(role, text, error = false) {
  $("welcome").classList.add("hidden");
  $("messages").classList.remove("hidden");
  const row = document.createElement("div");
  row.className = "message " + role + (error ? " error" : "");
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = role === "user" ? "T" : "N";
  const body = document.createElement("div");
  body.className = "message-body";
  body.textContent = text;
  row.append(avatar, body);
  $("messages").append(row);
  $("chat-area").scrollTop = $("chat-area").scrollHeight;
  return row;
}
function setBusy(value) {
  state.busy = value;
  $("send-button").disabled = value;
  $("message-input").disabled = value;
  $("document-select").disabled = value;
}
async function loadConversations() {
  if (!state.token) return;
  try {
    const response = await api("/api/v1/conversations");
    if (!response.ok) return;
    const data = await response.json();
    const list = $("conversation-list");
    list.replaceChildren();
    for (const item of data.conversations || []) {
      const row = document.createElement("div");
      row.className = "history-row";
      const button = document.createElement("button");
      button.className = "history-item" + (item.id === state.conversationId ? " selected" : "");
      button.textContent = item.title || "Nuevo chat";
      button.title = item.preview || item.title || "Conversación";
      button.addEventListener("click", () => openConversation(item.id));
      const actions = document.createElement("div");
      actions.className = "history-actions";
      const rename = document.createElement("button");
      rename.type = "button";
      rename.textContent = "✎";
      rename.title = "Cambiar nombre";
      rename.setAttribute("aria-label", "Cambiar nombre");
      rename.addEventListener("click", async () => {
        const title = window.prompt("Nuevo nombre para esta conversación:", item.title || "");
        if (title === null) return;
        if (!title.trim() || title.trim().length > 80) {
          window.alert("El nombre debe tener entre 1 y 80 caracteres.");
          return;
        }
        rename.disabled = true;
        try {
          const result = await api("/api/v1/conversations/" + encodeURIComponent(item.id) + "/rename", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title: title.trim() })
          });
          const payload = await result.json();
          if (!result.ok) throw new Error(payload.error?.message || "No se pudo cambiar el nombre.");
          await loadConversations();
        } catch (error) { window.alert(error.message); }
        finally { rename.disabled = false; }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.title = "Eliminar conversación";
      remove.setAttribute("aria-label", "Eliminar conversación");
      remove.addEventListener("click", async () => {
        if (!window.confirm("¿Eliminar esta conversación y todos sus mensajes? Esta acción no se puede deshacer.")) return;
        remove.disabled = true;
        try {
          const result = await api("/api/v1/conversations/" + encodeURIComponent(item.id), { method: "DELETE" });
          const payload = await result.json();
          if (!result.ok) throw new Error(payload.error?.message || "No se pudo eliminar.");
          if (state.conversationId === item.id) {
            state.conversationId = null;
            $("messages").replaceChildren();
            $("messages").classList.add("hidden");
            $("welcome").classList.remove("hidden");
          }
          await loadConversations();
        } catch (error) { window.alert(error.message); remove.disabled = false; }
      });
      actions.append(rename, remove);
      row.append(button, actions);
      list.append(row);
    }
  } catch { /* The local service may be starting. */ }
}
async function openConversation(id) {
  if (state.busy || !state.token) return;
  try {
    const response = await api("/api/v1/conversations/" + encodeURIComponent(id) + "/messages");
    if (!response.ok) return;
    const data = await response.json();
    state.conversationId = id;
    $("messages").replaceChildren();
    $("messages").classList.remove("hidden");
    $("welcome").classList.add("hidden");
    for (const item of data.messages || []) addMessage(item.role, item.content);
    await loadConversations();
  } catch { addMessage("assistant", "No se pudo cargar esta conversación.", true); }
}
async function sendMessage(raw) {
  const message = raw.trim() || (state.documentFile ? "Resume el documento y destaca sus puntos importantes." : "");
  if (!message || state.busy) return;
  if (!state.token) {
    showConnection();
    $("connection-message").textContent = "Introduce el token local para habilitar el chat.";
    return;
  }
  addMessage("user", message);
  $("message-input").value = "";
  $("message-input").style.height = "auto";
  const waiting = addMessage("assistant", "NEXORA está procesando tu mensaje…");
  waiting.querySelector(".message-body").classList.add("typing");
  setBusy(true);
  try {
    let response;
    if (state.documentFile) {
      const file = state.documentFile;
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let offset = 0; offset < bytes.length; offset += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
      }
      response = await api("/api/v1/documents/analyze", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: file.name, content_base64: btoa(binary), question: message })
      });
    } else {
      response = await api("/api/v1/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, conversation_id: state.conversationId, web_search: Boolean($("web-search-toggle")?.checked) })
      });
    }
    const data = await response.json();
    waiting.remove();
    if (!response.ok) {
      const detail = data.error?.message || "No se pudo completar la solicitud.";
      addMessage("assistant", detail + (data.error?.code ? "\nCódigo: " + data.error.code : ""), true);
      if (response.status === 401 || response.status === 503) showConnection();
    } else if (state.documentFile) {
      addMessage("assistant", (data.answer || "El modelo local no devolvió un análisis.") + (data.truncated ? "\n\nNota: se analizaron los primeros 12,000 caracteres para ajustarse al contexto del modelo local." : ""));
      state.documentFile = null;
      $("document-input").value = "";
      $("document-chip").textContent = "";
      $("document-chip").classList.add("hidden");
    } else {
      state.conversationId = data.conversation_id;
      const reply = addMessage("assistant", data.message || "El modelo local devolvió una respuesta vacía.");
      if (Array.isArray(data.web_sources) && data.web_sources.length) {
        const sources = document.createElement("div");
        sources.className = "web-sources";
        const heading = document.createElement("b"); heading.textContent = "Fuentes consultadas"; sources.append(heading);
        for (const source of data.web_sources) {
          const item = document.createElement("div"); item.className = "web-source-item";
          const link = document.createElement("a"); link.href = source.url; link.target = "_blank"; link.rel = "noopener noreferrer"; link.textContent = source.title || source.url;
          const read = document.createElement("button"); read.type = "button"; read.className = "small"; read.textContent = "Leer con NEXORA";
          read.addEventListener("click", async () => {
            read.disabled = true; read.textContent = "Leyendo…";
            const toggle = $("web-search-toggle"); const previous = Boolean(toggle?.checked);
            try {
              const result = await api("/api/v1/web/read", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: source.url }) });
              const payload = await result.json();
              if (!result.ok) throw new Error(payload.error?.message || "No se pudo leer la página.");
              if (toggle) toggle.checked = false;
              await sendMessage("Lee y resume esta página web. Explica sus ideas principales y señala cualquier limitación. Título: " + payload.page.title + "\nURL: " + payload.page.url + "\nContenido:\n" + payload.page.text);
            } catch (error) { addMessage("assistant", error.message || "No se pudo leer la página.", true); }
            finally { if (toggle) toggle.checked = previous; read.disabled = false; read.textContent = "Leer con NEXORA"; }
          });
          item.append(link, read); sources.append(item);
        }
        reply.querySelector(".message-body").append(sources);
      }
      if (data.performance && !data.error) {
        const stats = data.performance;
        const details = [];
        if (Number.isFinite(stats.tokens_per_second)) details.push(stats.tokens_per_second.toFixed(1) + " tokens/s");
        if (Number.isFinite(stats.elapsed_seconds)) details.push(stats.elapsed_seconds.toFixed(2) + " s");
        if (Number.isFinite(stats.prompt_tokens) && Number.isFinite(stats.completion_tokens)) {
          details.push(stats.prompt_tokens + " entrada · " + stats.completion_tokens + " salida");
        }
        if (Number.isFinite(stats.history_messages)) {
          details.push("contexto: " + stats.history_messages + " mensajes · ventana " + stats.context_window + " tokens");
        }
        if (details.length) {
          const meta = document.createElement("small");
          meta.className = "message-meta";
          meta.textContent = details.join("  ·  ");
          reply.querySelector(".message-body").append(document.createElement("br"), meta);
        }
      }
      await loadConversations();
    }
  } catch {
    waiting.remove();
    addMessage("assistant", "No se pudo conectar con NEXORA Core. Comprueba que el servicio esté iniciado en este equipo.", true);
    setStatus("Motor local desconectado", "error");
  } finally {
    setBusy(false);
    $("message-input").focus();
    $("chat-area").scrollTop = $("chat-area").scrollHeight;
  }
}
async function refreshModelLibrary() {
  const list = $("library-list");
  if (!window.pywebview?.api?.list_models) {
    list.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = "La biblioteca de modelos está disponible en la aplicación de escritorio NEXORA AI para Windows.";
    list.append(note);
    return;
  }
  list.replaceChildren();
  const loading = document.createElement("p");
  loading.className = "empty-memory";
  loading.textContent = "Buscando archivos GGUF…";
  list.append(loading);
  try {
    const result = await window.pywebview.api.list_models();
    list.replaceChildren();
    if (!result.ok) throw new Error(result.error || "No se pudo leer la biblioteca.");
    $("library-folder").textContent = result.folder;
    if (!result.models.length) {
      const empty = document.createElement("p");
      empty.className = "empty-memory";
      empty.textContent = "No hay modelos GGUF todavía. Pulsa Abrir carpeta y copia allí tus archivos .gguf.";
      list.append(empty);
      return;
    }
    for (const model of result.models) {
      const item = document.createElement("div");
      item.className = "library-item";
      const details = document.createElement("div");
      details.className = "library-details";
      const name = document.createElement("b");
      name.textContent = model.name;
      const size = document.createElement("small");
      const bytes = Number(model.size_bytes) || 0;
      size.textContent = bytes >= 1024 ** 3
        ? (bytes / 1024 ** 3).toFixed(2) + " GB"
        : (bytes / 1024 ** 2).toFixed(1) + " MB";
      details.append(name, size);
      item.append(details);
      if (model.active) {
        const active = document.createElement("span");
        active.className = "library-active";
        active.textContent = "En uso";
        item.append(active);
      } else {
        const load = document.createElement("button");
        load.className = "primary small";
        load.type = "button";
        load.textContent = "Cargar";
        load.addEventListener("click", async () => {
          load.disabled = true;
          load.textContent = "Iniciando…";
          try {
            const started = await window.pywebview.api.start_library_model_load(model.name);
            if (!started.ok) throw new Error(started.error || "No se pudo iniciar la carga.");
            load.textContent = "Cargando…";
            const loadStartedAt = Date.now();
            const poll = async () => {
              try {
                if (Date.now() - loadStartedAt > 20 * 60 * 1000) {
                  throw new Error("La carga lleva más de 20 minutos. Comprueba que el archivo GGUF sea compatible y que haya memoria suficiente; después reinicia NEXORA e inténtalo de nuevo.");
                }
                const status = await window.pywebview.api.get_model_load_status();
                if (status.state === "loading") {
                  load.textContent = "Cargando…";
                  window.setTimeout(poll, 1000);
                  return;
                }
                if (status.state === "ready") {
                  addMessage("assistant", "Modelo cargado desde la biblioteca: " + status.name + ".");
                  await refreshDesktopModel();
                  await refreshModelLibrary();
                  return;
                }
                throw new Error(status.error || "No se pudo inicializar el modelo.");
              } catch (error) {
                addMessage("assistant", error.message || "Error al cargar el modelo.", true);
                load.disabled = false;
                load.textContent = "Reintentar";
              }
            };
            window.setTimeout(poll, 300);
          } catch (error) {
            addMessage("assistant", error.message, true);
            load.disabled = false;
            load.textContent = "Cargar";
          }
        });
        item.append(load);
      }
      list.append(item);
    }
  } catch (error) {
    list.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = error.message || "Error al consultar la biblioteca.";
    list.append(note);
  }
}
function formatVisionBytes(value) {
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes <= 0) return "No disponible";
  return (bytes / 1024 ** 3).toFixed(1) + " GB";
}
function renderVisionRuntime(runtime, generationAvailable, note) {
  const set = (id, value) => { const node = $(id); if (node) node.textContent = value; };
  const labels = {
    runtime_missing: "PyTorch no instalado",
    device_check_failed: "Error al consultar GPU",
    cpu_only: "Solo CPU",
    gpu_unavailable: "GPU no disponible",
    unsupported_gpu_backend: "GPU detectada · backend no validado",
    gpu_runtime_ready: "Runtime ROCm detectado"
  };
  set("vision-status", labels[runtime?.status] || "Estado desconocido");
  set("vision-torch", runtime?.torch_installed ? (runtime.torch_version || "Instalado") : "No instalado");
  set("vision-backend", runtime?.backend ? runtime.backend.toUpperCase() +
    (runtime.backend_version ? " " + runtime.backend_version : "") : "—");
  set("vision-device", runtime?.device_name || "No detectado");
  set("vision-vram", formatVisionBytes(runtime?.device_vram_bytes));
  set("vision-generation", generationAvailable ? "Disponible" : "No disponible");
  set("vision-note", note || runtime?.error || "La detección del dispositivo no demuestra que un modelo de imagen pueda cargarse o generar.");
}
function renderVisionBackend(info) {
  const set = (id, value) => { const node = $(id); if (node) node.textContent = value; };
  const states = {
    backend_missing: "No instalado",
    model_missing: "Falta el modelo",
    requires_hardware_test: "Detectado · falta prueba real"
  };
  set("vision-engine-name", info?.backend || "stable-diffusion.cpp");
  set("vision-engine-status", states[info?.status] || "Estado desconocido");
  set("vision-engine-path", info?.backend_executable_relative_path || "No instalado");
  set("vision-model-count", String(info?.model_count || 0));
  set("vision-engine-generation", info?.generation_available ? "Disponible" : "No disponible");
  set("vision-engine-platform", (info?.platform || "—") + " · " + (info?.architecture || "—"));
  set("vision-engine-disk", formatVisionBytes(info?.free_disk_bytes));
  set("vision-engine-next", info?.next_step || "No hay siguiente paso disponible.");
  set("vision-engine-note", info?.note || "No se pudo validar el motor.");
  const list = $("vision-model-list");
  list.replaceChildren();
  if (!info?.models?.length) {
    const empty = document.createElement("p");
    empty.className = "empty-memory";
    empty.textContent = "No hay modelos reconocidos en la biblioteca Vision local.";
    list.append(empty);
    return;
  }
  for (const model of info.models) {
    const item = document.createElement("p");
    item.className = "library-item";
    item.textContent = (model.name || "Modelo sin nombre") + " · " + formatVisionBytes(model.size_bytes);
    list.append(item);
  }
}
function renderVisionJob(job) {
  window.visionJobId = typeof job?.job_id === "string" ? job.job_id : "";
  const status = job?.status || "idle";
  const labels = {
    idle: "Sin tareas activas", queued: "En espera", running: "Generando imagen…",
    completed: "Generación completada", failed: "La generación falló", cancelled: "Generación cancelada"
  };
  $("vision-job-status").textContent = labels[status] || "Estado de tarea desconocido";
  $("vision-job-cancel").disabled = !["queued", "running"].includes(status);
  $("vision-save-result").hidden = !(status === "completed" && job?.result_ready === true);
  $("vision-save-result").disabled = false;
}
async function refreshVisionJob() {
  if (!state.token) return;
  try {
    const response = await api("/api/v1/vision/jobs", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo consultar la tarea.");
    renderVisionJob(payload.job);
    if (["queued", "running"].includes(payload.job?.status)) window.setTimeout(refreshVisionJob, 1500);
  } catch (error) {
    $("vision-job-status").textContent = error.message || "No se pudo consultar la tarea.";
  }
}
async function cancelVisionJob() {
  if (!state.token) return;
  const current = $("vision-job-status").textContent;
  $("vision-job-cancel").disabled = true;
  try {
    const response = await api("/api/v1/vision/jobs/" + encodeURIComponent(window.visionJobId || ""), { method: "DELETE" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo cancelar la tarea.");
    renderVisionJob(payload.job);
  } catch (error) {
    $("vision-job-status").textContent = error.message || current;
  } finally {
    await refreshVisionJob();
  }
}
$("vision-save-result").addEventListener("click", async () => {
  const button = $("vision-save-result");
  const jobId = window.visionJobId;
  if (!state.token || !jobId) return;
  button.disabled = true;
  try {
    const response = await api("/api/v1/vision/jobs/" + encodeURIComponent(jobId) + "/save", { method: "POST" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo guardar la imagen.");
    button.hidden = true;
    await loadMediaLibrary();
    setMessage("Imagen guardada en la biblioteca local de NEXORA.");
    await refreshVisionJob();
  } catch (error) {
    setMessage(error.message || "No se pudo guardar la imagen.");
    button.disabled = false;
  }
});
function renderVisionSetup(setup) {
  const names = { runtime: "Motor", models: "Modelos", cache: "Caché", output: "Salida" };
  const folders = setup?.folders || {};
  $("vision-setup-status").textContent = setup?.ready ? "Carpetas preparadas" : "Preparación pendiente";
  $("vision-setup-folders").replaceChildren();
  for (const [key, label] of Object.entries(names)) {
    const item = document.createElement("p");
    const state = folders[key]?.ready ? "Lista" : folders[key]?.status === "unsafe" ? "Ruta no segura" : "Pendiente";
    item.textContent = label + ": " + state;
    $("vision-setup-folders").append(item);
  }
}
async function probeVisionRuntime() {
  const button = $("vision-probe-runtime");
  if (!state.token) {
    $("vision-probe-message").textContent = "Conecta NEXORA Core para comprobar el motor.";
    return;
  }
  button.disabled = true;
  button.textContent = "Comprobando…";
  $("vision-probe-message").textContent = "Ejecutando únicamente sd-cli.exe --help. No se cargarán modelos ni se generarán imágenes.";
  try {
    const response = await api("/api/v1/vision/backend/probe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}"
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo comprobar el motor.");
    const probe = payload.probe;
    const flags = probe.documented_flags || {};
    const readyFlags = ["model", "prompt", "width", "height"].every((key) => flags[key]);
    $("vision-probe-message").textContent =
      "CLI responde. Parámetros básicos: " + (readyFlags ? "detectados" : "incompletos") +
      ". Semilla: " + (flags.seed ? "sí" : "no") +
      ". DGL: " + (probe.dgl_mode_detected ? "detectado" : "no detectado") +
      ". Vulkan: no confirmado. Generación: desactivada hasta validar todas las opciones y una imagen real.";
  } catch (error) {
    $("vision-probe-message").textContent = error.message || "Falló la comprobación del motor.";
  } finally {
    button.disabled = false;
    button.textContent = "Probar motor";
  }
}
async function prepareVisionFolders() {
  const button = $("vision-prepare-folders");
  if (!state.token) {
    $("vision-setup-message").textContent = "Conecta NEXORA Core para preparar las carpetas.";
    return;
  }
  button.disabled = true;
  button.textContent = "Preparando…";
  $("vision-setup-message").textContent = "Creando y verificando las carpetas locales de Vision…";
  try {
    const response = await api("/api/v1/vision/setup/prepare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}"
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudieron preparar las carpetas.");
    renderVisionSetup(payload.setup);
    $("vision-setup-message").textContent = "Carpetas creadas y verificadas. No se descargó ni ejecutó ningún programa.";
    await refreshVisionRuntime();
  } catch (error) {
    $("vision-setup-message").textContent = error.message || "Falló la preparación de Vision.";
  } finally {
    button.disabled = false;
    button.textContent = "Preparar carpetas";
  }
}
async function refreshVisionRuntime() {
  const button = $("vision-refresh");
  if (!state.token) {
    showConnection();
    $("connection-message").textContent = "Conecta NEXORA Core para comprobar el entorno Vision.";
    $("vision-message").textContent = "Se necesita conexión con el motor local.";
    return;
  }
  button.disabled = true;
  button.textContent = "Comprobando…";
  $("vision-message").textContent = "Consultando runtime y biblioteca local…";
  try {
    const [runtimeResponse, backendResponse, setupResponse] = await Promise.all([
      api("/api/v1/vision/runtime", { cache: "no-store" }),
      api("/api/v1/vision/backend", { cache: "no-store" }),
      api("/api/v1/vision/setup", { cache: "no-store" })
    ]);
    const [runtimePayload, backendPayload, setupPayload] = await Promise.all([
      runtimeResponse.json(), backendResponse.json(), setupResponse.json()
    ]);
    if (!runtimeResponse.ok) throw new Error(runtimePayload.error?.message || "No se pudo consultar Vision.");
    if (!backendResponse.ok) throw new Error(backendPayload.error?.message || "No se pudo consultar el motor administrado.");
    if (!setupResponse.ok) throw new Error(setupPayload.error?.message || "No se pudo consultar la preparación de Vision.");
    renderVisionSetup(setupPayload.setup);
    renderVisionRuntime(runtimePayload.runtime, runtimePayload.generation_available, runtimePayload.note);
    renderVisionBackend(backendPayload.backend);
    const modelSelect = $("vision-model-select");
    modelSelect.replaceChildren();
    const models = backendPayload.backend?.models || [];
    if (models.length) {
      for (const model of models) {
        const option = document.createElement("option");
        option.value = model.relative_path || model.name;
        option.textContent = model.name;
        modelSelect.append(option);
      }
    } else {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No hay modelos instalados";
      modelSelect.append(option);
    }
    // Keep generation disabled until a real Windows/Vulkan acceptance test is recorded.
    $("vision-generate").disabled = true;
    $("vision-prompt").disabled = true;
    modelSelect.disabled = true;
    await refreshVisionJob();
    $("vision-message").textContent = "Diagnóstico actualizado. No se han ejecutado motores ni descargado modelos.";
  } catch (error) {
    $("vision-status").textContent = "No disponible";
    $("vision-note").textContent = error.message || "No se pudo consultar el runtime.";
    $("vision-message").textContent = "Comprueba que NEXORA Core esté iniciado.";
  } finally {
    button.disabled = false;
    button.textContent = "Comprobar entorno";
  }
}
$("vision-toggle").addEventListener("click", () => {
  $("vision-panel").classList.remove("hidden");
  refreshVisionRuntime();
});
$("close-vision").addEventListener("click", () => $("vision-panel").classList.add("hidden"));
$("vision-refresh").addEventListener("click", refreshVisionRuntime);
$("vision-job-refresh").addEventListener("click", refreshVisionJob);
$("vision-prepare-folders").addEventListener("click", prepareVisionFolders);
$("vision-probe-runtime").addEventListener("click", probeVisionRuntime);
$("vision-job-cancel").addEventListener("click", cancelVisionJob);

$("library-toggle").addEventListener("click", () => {
  $("library-panel").classList.remove("hidden");
  refreshModelLibrary();
});
$("close-library").addEventListener("click", () => $("library-panel").classList.add("hidden"));
$("refresh-library").addEventListener("click", refreshModelLibrary);
$("open-library-folder").addEventListener("click", async () => {
  if (!window.pywebview?.api?.open_models_folder) {
    addMessage("assistant", "Abrir la carpeta de modelos está disponible en la aplicación de escritorio.");
    return;
  }
  const result = await window.pywebview.api.open_models_folder();
  if (!result.ok) addMessage("assistant", result.error || "No se pudo abrir la carpeta.", true);
  else $("library-folder").textContent = result.folder;
});
window.addEventListener("pywebviewready", refreshModelLibrary);

function renderModelDiagnostics(info) {
  const set = (id, value) => { const node = $(id); if (node) node.textContent = value; };
  if (!info?.ready) {
    set("diag-model", info?.error ? "Error de carga" : "Sin modelo");
    set("diag-backend", "No disponible");
    set("diag-acceleration", "Inactiva");
    set("diag-layers", "0");
    set("diag-context", "—");
    set("diag-memory", info?.gpu_memory_label || "VRAM dedicada no disponible");
    set("diag-note", info?.error || "Carga un modelo GGUF para consultar el diagnóstico.");
    return;
  }
  const supported = Boolean(info.gpu_offload_supported);
  const layers = Number(info.gpu_layers || 0);
  set("diag-model", info.name || "Modelo local");
  set("diag-backend", supported ? "GPU disponible" : "CPU solamente");
  set("diag-acceleration", !supported ? "No disponible" : info.gpu_layers_requested === -2 && layers === 0 ? "Auto → CPU" : layers === 0 ? "No solicitada" : "Solicitada; falta verificar uso");
  set("diag-layers", layers === -1 ? "Todas (auto)" : String(layers));
  set("diag-context", Number(info.context_size || 0).toLocaleString("es-ES") + " tokens");
  set("diag-memory", info.gpu_memory_label || "VRAM dedicada no disponible");
  set("diag-note", info.gpu_layer_strategy || (supported
    ? "El backend admite offload; confirma la actividad real durante una respuesta."
    : "El runtime actual no informa soporte de offload GPU. NEXORA está en modo CPU."));
}
async function refreshDesktopModel() {
  if (!window.pywebview?.api?.get_model_info) return;
  try {
    const info = await window.pywebview.api.get_model_info();
    if (window.pywebview.api.get_system_metrics) {
      const metrics = await window.pywebview.api.get_system_metrics();
      const memory = metrics?.gpu_memory;
      info.gpu_memory_label = memory?.available
        ? memory.used_gb + " / " + memory.budget_gb + " GB · libres " + memory.available_gb + " GB"
        : "VRAM dedicada no disponible";
    }
    renderModelDiagnostics(info);
    if (info.ready) {
      const gpu = info.gpu_layers === -1 ? "GPU: auto" : info.gpu_layers_requested === -2 && info.gpu_layers === 0 ? "GPU: auto (CPU)" : "GPU: " + (info.gpu_layers || 0) + " capas";
      setStatus("Modelo: " + info.name + " · " + gpu, "ready");
    } else {
      setStatus(info.error ? "Error al cargar el modelo" : "Core activo · Selecciona un modelo", info.error ? "error" : "unknown");
    }
  } catch { /* Desktop bridge may still be initializing. */ }
}

$("model-select").addEventListener("click", async () => {
  if (!window.pywebview?.api?.select_model_async) {
    addMessage("assistant", "Para seleccionar un modelo desde Windows, abre la aplicación de escritorio NEXORA AI. Esta función no está disponible en la versión abierta desde un navegador.");
    return;
  }
  const button = $("model-select");
  const label = button.querySelector("span");
  button.disabled = true;
  label.textContent = "Seleccionando…";
  try {
    const started = await window.pywebview.api.select_model_async();
    if (started.cancelled) {
      button.disabled = false;
      label.textContent = "Elegir modelo";
      return;
    }
    if (!started.ok) throw new Error(started.error || "No se pudo iniciar la carga.");
    label.textContent = "Cargando modelo…";
    setStatus("Cargando " + started.name + "…", "unknown");
    const loadStartedAt = Date.now();
    const poll = async () => {
      try {
        if (Date.now() - loadStartedAt > 20 * 60 * 1000) {
          throw new Error("La carga lleva más de 20 minutos. Comprueba que el archivo GGUF sea compatible y que haya memoria suficiente; después reinicia NEXORA e inténtalo de nuevo.");
        }
        const status = await window.pywebview.api.get_model_load_status();
        if (status.state === "loading") {
          label.textContent = "Cargando modelo…";
          window.setTimeout(poll, 1000);
          return;
        }
        if (status.state === "ready") {
          addMessage("assistant", "Modelo local cargado correctamente: " + status.name + ". Ya puedes conversar con NEXORA.");
          await refreshDesktopModel();
          return;
        }
        throw new Error(status.error || "No se pudo inicializar el modelo.");
      } catch (error) {
        addMessage("assistant", "No se pudo cargar el modelo: " + error.message, true);
        setStatus("Error al cargar el modelo", "error");
        button.disabled = false;
        label.textContent = "Elegir modelo";
      }
    };
    window.setTimeout(poll, 300);
  } catch (error) {
    addMessage("assistant", "No se pudo abrir o cargar el modelo: " + error.message, true);
    button.disabled = false;
    label.textContent = "Elegir modelo";
  }
});

function hideDevices() { $("devices-panel").classList.add("hidden"); }
function showDevices() {
  $("devices-panel").classList.remove("hidden");
  loadDevices();
}
function deviceDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}
async function loadDevices() {
  const host = $("devices-list");
  const message = $("devices-message");
  if (!state.token) {
    host.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = "Primero conecta NEXORA Core en este equipo.";
    host.append(note);
    message.textContent = "Se necesita autenticación local.";
    return;
  }
  message.textContent = "Consultando registro local…";
  try {
    const response = await api("/api/v1/devices", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || "No se pudo consultar el registro.");
    host.replaceChildren();
    const devices = Array.isArray(payload.devices) ? payload.devices : [];
    if (!devices.length) {
      const empty = document.createElement("p");
      empty.className = "empty-memory";
      empty.textContent = "Todavía no hay dispositivos registrados. El emparejamiento seguro aún no está disponible.";
      host.append(empty);
    }
    for (const device of devices) {
      const card = document.createElement("article");
      card.className = "device-card";
      const header = document.createElement("div");
      header.className = "device-card-header";
      const identity = document.createElement("div");
      const name = document.createElement("strong");
      name.textContent = device.label || "Dispositivo sin nombre";
      const fingerprint = document.createElement("small");
      fingerprint.textContent = "Huella de clave: " + String(device.key_fingerprint || "").slice(0, 16) + "…";
      identity.append(name, fingerprint);
      const status = document.createElement("span");
      status.className = "device-status " + (device.status === "active" ? "active" : "revoked");
      status.textContent = device.status === "active" ? "Activo" : "Revocado";
      header.append(identity, status);
      const meta = document.createElement("p");
      meta.textContent = "Registrado: " + deviceDate(device.created_at);
      const permissionLabel = document.createElement("label");
      permissionLabel.className = "device-permission";
      const permission = document.createElement("input");
      permission.type = "checkbox";
      permission.checked = Array.isArray(device.permissions) && device.permissions.includes("chat:read_write");
      permission.disabled = device.status !== "active";
      permissionLabel.append(permission, document.createTextNode(" Permitir chat"));
      const actions = document.createElement("div");
      actions.className = "device-actions";
      const save = document.createElement("button");
      save.type = "button";
      save.className = "secondary small";
      save.textContent = "Guardar permisos";
      save.disabled = device.status !== "active";
      save.addEventListener("click", async () => {
        save.disabled = true;
        try {
          const update = await api("/api/v1/devices/" + encodeURIComponent(device.id) + "/permissions", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ permissions: permission.checked ? ["chat:read_write"] : [] })
          });
          const result = await update.json();
          if (!update.ok) throw new Error(result.error?.message || "No se pudieron guardar los permisos.");
          message.textContent = "Permisos actualizados para " + (device.label || "el dispositivo") + ".";
          await loadDevices();
        } catch (error) {
          message.textContent = error.message || "Error al actualizar permisos.";
          save.disabled = false;
        }
      });
      const revoke = document.createElement("button");
      revoke.type = "button";
      revoke.className = "danger small";
      revoke.textContent = "Revocar";
      revoke.disabled = device.status !== "active";
      revoke.addEventListener("click", async () => {
        if (!window.confirm("¿Revocar este dispositivo? No podrá volver a autorizarse con este registro.")) return;
        revoke.disabled = true;
        try {
          const resultResponse = await api("/api/v1/devices/" + encodeURIComponent(device.id), { method: "DELETE" });
          const result = await resultResponse.json();
          if (!resultResponse.ok) throw new Error(result.error?.message || "No se pudo revocar el dispositivo.");
          message.textContent = "Dispositivo revocado.";
          await loadDevices();
        } catch (error) {
          message.textContent = error.message || "Error al revocar el dispositivo.";
          revoke.disabled = false;
        }
      });
      actions.append(save, revoke);
      card.append(header, meta, permissionLabel, actions);
      host.append(card);
    }
    message.textContent = devices.length + " dispositivo(s) en el registro local. Emparejamiento remoto: desactivado.";
  } catch (error) {
    host.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = error.message || "No se pudo cargar el registro.";
    host.append(note);
    message.textContent = "Error al consultar dispositivos.";
  }
}
$("devices-toggle").addEventListener("click", showDevices);
$("close-devices").addEventListener("click", hideDevices);
$("devices-refresh").addEventListener("click", loadDevices);

$("connection-toggle").addEventListener("click", showConnection);
$("close-panel").addEventListener("click", hideConnection);
$("save-connection").addEventListener("click", async () => {
  const base = $("api-url").value.trim();
  const token = $("api-token").value.trim();
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(base)) {
    $("connection-message").textContent = "Esta versión solo admite localhost en el mismo dispositivo. La conexión segura con una PC desde iPhone aún está en desarrollo.";
    return;
  }
  state.base = base; state.token = token;
  $("connection-message").textContent = "Comprobando conexión…";
  await checkHealth();
  if (!token) $("connection-message").textContent = "Servicio detectado. Falta el token para conversar.";
  else {
    try {
      const response = await api("/api/v1/status", { cache: "no-store" });
      if (response.ok) {
        $("connection-message").textContent = "Conexión autenticada correctamente.";
        hideConnection(); await loadConversations();
      } else $("connection-message").textContent = "No se pudo autenticar. Revisa el token local.";
    } catch { $("connection-message").textContent = "No se pudo conectar con el servicio local."; }
  }
});

$("document-select").addEventListener("click", () => $("document-input").click());
$("document-input").addEventListener("change", () => {
  const file = $("document-input").files?.[0] || null;
  if (!file) return;
  const allowed = /\.(pdf|txt|docx)$/i.test(file.name);
  if (!allowed) {
    addMessage("assistant", "Formato no compatible. Selecciona un archivo PDF, TXT o DOCX.", true);
    $("document-input").value = "";
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    addMessage("assistant", "El archivo supera el límite de 5 MB.", true);
    $("document-input").value = "";
    return;
  }
  state.documentFile = file;
  $("document-chip").textContent = "Adjunto: " + file.name + " · " + (file.size / 1024 / 1024).toFixed(2) + " MB";
  $("document-chip").classList.remove("hidden");
  $("message-input").focus();
});
$("chat-form").addEventListener("submit", (event) => { event.preventDefault(); sendMessage($("message-input").value); });
$("message-input").addEventListener("input", (event) => {
  event.target.style.height = "auto";
  event.target.style.height = Math.min(event.target.scrollHeight, 150) + "px";
});
$("message-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("chat-form").requestSubmit(); }
});
document.querySelectorAll("[data-prompt]").forEach((button) => button.addEventListener("click", () => {
  $("message-input").value = button.dataset.prompt; sendMessage(button.dataset.prompt);
}));
$("new-chat").addEventListener("click", () => {
  state.conversationId = null;
  state.documentFile = null;
  $("document-input").value = "";
  $("document-chip").classList.add("hidden");
  $("messages").replaceChildren();
  $("messages").classList.add("hidden");
  $("welcome").classList.remove("hidden");
  $("message-input").value = "";
  loadConversations();
});
checkHealth();


// Memoria persistente: el usuario decide qué guardar y puede borrar cada nota.
function showMemory() {
  $("memory-panel").classList.remove("hidden");
  loadMemories();
}
function hideMemory() { $("memory-panel").classList.add("hidden"); }
async function loadMemories() {
  const list = $("memory-list");
  if (!state.token) {
    list.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = "Conecta NEXORA Core para administrar tus recuerdos.";
    list.append(note);
    return;
  }
  try {
    const response = await api("/api/v1/memories", { cache: "no-store" });
    if (!response.ok) throw new Error("No se pudieron cargar los recuerdos.");
    const data = await response.json();
    const heading = document.querySelector("#memory-panel .memory-list-heading");
    if (heading) heading.textContent = "RECUERDOS GUARDADOS (" + (data.memories?.length || 0) + ")";
    list.replaceChildren();
    if (!data.memories?.length) {
      const empty = document.createElement("p");
      empty.className = "empty-memory";
      empty.textContent = "Todavía no has guardado recuerdos.";
      list.append(empty);
      return;
    }
    for (const memory of data.memories) {
      const item = document.createElement("div");
      item.className = "memory-item";
      const content = document.createElement("p");
      content.textContent = memory.content;
      const remove = document.createElement("button");
      remove.className = "memory-delete";
      remove.type = "button";
      remove.textContent = "Eliminar";
      remove.setAttribute("aria-label", "Eliminar recuerdo");
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          const result = await api("/api/v1/memories/" + encodeURIComponent(memory.id), { method: "DELETE" });
          if (!result.ok) throw new Error();
          await loadMemories();
        } catch {
          remove.disabled = false;
          $("memory-message").textContent = "No se pudo eliminar. Inténtalo de nuevo.";
        }
      });
      item.append(content, remove);
      list.append(item);
    }
  } catch (error) {
    list.replaceChildren();
    const note = document.createElement("p");
    note.className = "empty-memory";
    note.textContent = error.message || "Error al cargar los recuerdos.";
    list.append(note);
  }
}
$("memory-toggle").addEventListener("click", () => {
  if ($("memory-panel").classList.contains("hidden")) showMemory();
  else hideMemory();
});
$("close-memory").addEventListener("click", hideMemory);
$("memory-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = $("memory-input").value.trim();
  if (!content) {
    $("memory-message").textContent = "Escribe algo antes de guardarlo.";
    return;
  }
  if (!state.token) {
    $("memory-message").textContent = "Primero conecta con NEXORA Core.";
    return;
  }
  const save = event.submitter;
  save.disabled = true;
  $("memory-message").textContent = "Guardando en este equipo…";
  try {
    const response = await api("/api/v1/memories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudo guardar.");
    $("memory-input").value = "";
    $("memory-message").textContent = "Recuerdo guardado localmente.";
    await loadMemories();
  } catch (error) {
    $("memory-message").textContent = error.message;
  } finally {
    save.disabled = false;
  }
});


// Ajustes persistentes de personalidad y generación del modelo.
function showSettings() {
  $("settings-panel").classList.remove("hidden");
  loadSettings();
}
function hideSettings() { $("settings-panel").classList.add("hidden"); }
async function loadSettings() {
  if (!state.token) {
    $("settings-message").textContent = "Conecta NEXORA Core para cargar los ajustes.";
    return;
  }
  try {
    const response = await api("/api/v1/settings", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron cargar los ajustes.");
    $("personality-input").value = data.settings.system_prompt;
    $("temperature-input").value = data.settings.temperature;
    $("temperature-value").textContent = data.settings.temperature;
    $("tokens-input").value = data.settings.max_tokens;
    $("context-input").value = data.settings.context_size || 4096;
    $("gpu-layers-input").value = String(data.settings.gpu_layers ?? 0);
    $("settings-message").textContent = "Ajustes cargados desde este equipo.";
  } catch (error) {
    $("settings-message").textContent = error.message;
  }
}
$("settings-toggle").addEventListener("click", showSettings);
$("close-settings").addEventListener("click", hideSettings);
$("temperature-input").addEventListener("input", (event) => {
  $("temperature-value").textContent = Number(event.target.value).toFixed(1);
});
$("settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.token) {
    $("settings-message").textContent = "Primero conecta NEXORA Core.";
    return;
  }
  const save = event.submitter;
  save.disabled = true;
  $("settings-message").textContent = "Guardando ajustes…";
  try {
    const response = await api("/api/v1/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        system_prompt: $("personality-input").value,
        temperature: Number($("temperature-input").value),
        max_tokens: Number($("tokens-input").value),
        context_size: Number($("context-input").value),
        gpu_layers: Number($("gpu-layers-input").value)
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron guardar los ajustes.");
    $("settings-message").textContent = "Ajustes guardados. Contexto y GPU se aplicarán al volver a cargar el modelo.";
  } catch (error) {
    $("settings-message").textContent = error.message;
  } finally {
    save.disabled = false;
  }
});


const unloadButton = document.createElement("button");
unloadButton.type = "button";
unloadButton.className = "settings-button";
unloadButton.textContent = "Descargar modelo";
unloadButton.title = "Descargar el modelo y quitarlo del inicio automático";
unloadButton.addEventListener("click", async () => {
  if (!window.pywebview?.api?.unload_model) {
    addMessage("assistant", "Descargar el modelo está disponible en la aplicación de escritorio.");
    return;
  }
  unloadButton.disabled = true;
  try {
    const result = await window.pywebview.api.unload_model();
    if (!result.ok) throw new Error(result.error || "No se pudo descargar el modelo.");
    addMessage("assistant", "Modelo descargado. Para conversar, selecciona un archivo GGUF.");
    await refreshDesktopModel();
  } catch (error) {
    addMessage("assistant", error.message, true);
  } finally { unloadButton.disabled = false; }
});
$("model-select").insertAdjacentElement("afterend", unloadButton);

async function refreshHardwareMetrics() {
  const bridge = window.pywebview?.api;
  if (!bridge?.get_system_metrics) return;
  try {
    const metrics = await bridge.get_system_metrics();
    $("diag-cpu").textContent = metrics.cpu_percent == null ? "Midiendo…" : metrics.cpu_percent + "%";
    $("diag-ram").textContent = metrics.ram_used_gb == null ? "No disponible" : metrics.ram_used_gb + " / " + metrics.ram_total_gb + " GB";
    $("diag-gpu").textContent = metrics.gpu_percent == null ? "No disponible" : metrics.gpu_percent + "%";
    $("diag-memory").textContent = metrics.ram_used_gb == null ? "No disponible" : metrics.ram_used_gb + " / " + metrics.ram_total_gb + " GB RAM";
    $("diag-note").textContent = metrics.note || "Lecturas locales del sistema.";
  } catch {
    $("diag-cpu").textContent = "No disponible";
    $("diag-ram").textContent = "No disponible";
    $("diag-gpu").textContent = "No disponible";
  }
}
window.addEventListener("pywebviewready", () => {
  refreshDesktopModel();
  refreshHardwareMetrics();
  window.setInterval(refreshHardwareMetrics, 2500);
});



// Estudio multimedia local: el usuario aporta el workflow API de ComfyUI.
(function setupMediaStudio() {
  const button = $("media-generate");
  if (!button) return;
  const message = $("media-message");
  const setMessage = (value) => { message.textContent = value; };
  let activeWorkflow = null;
  let profiles = [];
  const profileSelect = $("media-profile-select");
  const historyHost = $("media-job-history");
  const libraryHost = $("media-library-items");
  const librarySearch = $("media-library-search");
  const libraryKind = $("media-library-kind");
  function addLibraryImportButton(card, jobId, index) {
    const save = document.createElement("button");
    save.type = "button";
    save.className = "secondary";
    save.textContent = "Guardar en biblioteca";
    save.addEventListener("click", async () => {
      save.disabled = true;
      try {
        const response = await api("/api/v1/media/jobs/" + encodeURIComponent(jobId) + "/import", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ output_index: index })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error?.message || "No se pudo guardar el archivo.");
        save.textContent = "Guardado en biblioteca";
        setMessage("Archivo copiado a la biblioteca local de NEXORA.");
        await loadMediaLibrary();
      } catch (error) {
        setMessage(error.message || "No se pudo guardar el archivo.");
        save.disabled = false;
      }
    });
    card.append(save);
  }
  let mediaCollections = [];
  async function loadMediaCollections() {
    if (!state.token) return;
    const response = await api("/api/v1/media/collections", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron cargar las colecciones.");
    mediaCollections = data.collections || [];
    const filter = $("media-library-collection-filter");
    if (filter) {
      const selected = filter.value;
      filter.replaceChildren(new Option("Todas las colecciones", ""));
      for (const collection of mediaCollections) {
        filter.add(new Option(collection.name + " (" + collection.asset_count + ")", collection.id));
      }
      filter.value = mediaCollections.some(item => item.id === selected) ? selected : "";
    }
    const host = $("media-library-collections");
    if (host) {
      host.replaceChildren();
      for (const collection of mediaCollections) {
        const chip = document.createElement("span");
        chip.className = "media-library-collection-chip";
        chip.textContent = collection.name + " · " + collection.asset_count;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.setAttribute("aria-label", "Eliminar colección " + collection.name);
        remove.addEventListener("click", async () => {
          if (!window.confirm("¿Eliminar la colección " + collection.name + "? Los archivos no se borrarán.")) return;
          try {
            const deleted = await api("/api/v1/media/collections/" + encodeURIComponent(collection.id), { method: "DELETE" });
            const result = await deleted.json();
            if (!deleted.ok) throw new Error(result.error?.message || "No se pudo eliminar la colección.");
            await loadMediaLibrary();
          } catch (error) { setMessage(error.message || "No se pudo eliminar la colección."); }
        });
        chip.append(remove);
        host.append(chip);
      }
    }
    return mediaCollections;
  }
  async function saveMediaAssetMetadata(assetId, isFavorite, tags, collectionIds) {
    const response = await api("/api/v1/media/library/" + encodeURIComponent(assetId) + "/metadata", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_favorite: isFavorite, tags, collection_ids: collectionIds })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron guardar los cambios.");
    return data.asset;
  }
  async function loadMediaLibrary() {
    if (!libraryHost || !state.token) return;
    await loadMediaCollections();
    const params = new URLSearchParams();
    if (libraryKind?.value) params.set("kind", libraryKind.value);
    if (librarySearch?.value.trim()) params.set("q", librarySearch.value.trim());
    const collectionFilter = $("media-library-collection-filter")?.value;
    const tagFilter = $("media-library-tag-filter")?.value;
    if (collectionFilter) params.set("collection_id", collectionFilter);
    if (tagFilter) params.set("tag", tagFilter);
    if ($("media-library-favorites-only")?.checked) params.set("favorite", "true");
    params.set("limit", "50");
    const response = await api("/api/v1/media/library?" + params.toString(), { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudo cargar la biblioteca.");
    libraryHost.replaceChildren();
    const assets = data.assets || [];
    const tagFilterSelect = $("media-library-tag-filter");
    if (tagFilterSelect) {
      const selectedTag = tagFilterSelect.value;
      const allTags = [...new Set(assets.flatMap(asset => asset.tags || []))].sort((a,b) => a.localeCompare(b));
      tagFilterSelect.replaceChildren(new Option("Todas las etiquetas", ""));
      for (const tag of allTags) tagFilterSelect.add(new Option(tag, tag));
      tagFilterSelect.value = allTags.includes(selectedTag) ? selectedTag : "";
    }
    if (!assets.length) {
      libraryHost.textContent = "No hay archivos guardados que coincidan con los filtros.";
      return;
    }
    for (const asset of assets) {
      const card = document.createElement("article");
      card.className = "media-library-card";
      const prompt = document.createElement("p");
      prompt.textContent = asset.prompt;
      const meta = document.createElement("small");
      meta.textContent = (asset.kind === "video" ? "Vídeo" : "Imagen") + " · " +
        (asset.size / (1024 * 1024)).toFixed(2) + " MB · " +
        new Date(asset.created_at).toLocaleString();
      const previewButton = document.createElement("button");
      previewButton.type = "button";
      previewButton.className = "secondary";
      previewButton.textContent = "Abrir vista previa";
      previewButton.addEventListener("click", async () => {
        previewButton.disabled = true;
        try {
          const fileResponse = await api("/api/v1/media/library/" + encodeURIComponent(asset.id) + "/file", { cache: "no-store" });
          if (!fileResponse.ok) throw new Error("El archivo no está disponible en el disco.");
          const blob = await fileResponse.blob();
          if (!blob.type.startsWith("image/") && !blob.type.startsWith("video/")) {
            throw new Error("El archivo recibido no es un formato multimedia compatible.");
          }
          openMediaPreview(blob, asset);
        } catch (error) {
          setMessage(error.message || "No se pudo cargar el archivo.");
        } finally {
          previewButton.disabled = false;
        }
      });
      if (asset.kind === "image") {
        const editor = document.createElement("div");
        editor.className = "media-image-editor";
        const widthInput = document.createElement("input");
        widthInput.type = "number"; widthInput.min = "64"; widthInput.max = "4096";
        widthInput.placeholder = "Ancho máx. (px)"; widthInput.setAttribute("aria-label", "Ancho máximo de salida");
        const heightInput = document.createElement("input");
        heightInput.type = "number"; heightInput.min = "64"; heightInput.max = "4096";
        heightInput.placeholder = "Alto máx. (px)"; heightInput.setAttribute("aria-label", "Alto máximo de salida");
        const rotation = document.createElement("select");
        rotation.setAttribute("aria-label", "Rotación");
        for (const [value, label] of [["0","Sin giro"],["90","Girar 90°"],["180","Girar 180°"],["270","Girar 270°"]]) rotation.add(new Option(label, value));
        const format = document.createElement("select");
        format.setAttribute("aria-label", "Formato de salida");
        for (const value of ["png","jpeg","webp"]) format.add(new Option(value.toUpperCase(), value));
        const edit = document.createElement("button");
        edit.type = "button"; edit.className = "secondary"; edit.textContent = "Crear copia editada";
        edit.addEventListener("click", async () => {
          const width = widthInput.value ? Number(widthInput.value) : null;
          const height = heightInput.value ? Number(heightInput.value) : null;
          if ((width !== null && (!Number.isInteger(width) || width < 64 || width > 4096)) ||
              (height !== null && (!Number.isInteger(height) || height < 64 || height > 4096))) {
            setMessage("Las dimensiones deben estar entre 64 y 4096 píxeles."); return;
          }
          edit.disabled = true;
          try {
            const response = await api("/api/v1/media/library/" + encodeURIComponent(asset.id) + "/edit", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ width, height, rotation: Number(rotation.value), format: format.value, quality: 90 })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error?.message || "No se pudo editar la imagen.");
            setMessage("Copia editada guardada. La imagen original se conservó.");
            await loadMediaLibrary();
          } catch (error) {
            setMessage(error.message || "No se pudo editar la imagen.");
            edit.disabled = false;
          }
        });
        editor.append(widthInput, heightInput, rotation, format, edit);
        card.append(editor);
      }
      const favorite = document.createElement("button");
      favorite.type = "button";
      favorite.className = "secondary";
      favorite.textContent = asset.is_favorite ? "★ Quitar de favoritos" : "☆ Añadir a favoritos";
      favorite.setAttribute("aria-pressed", String(asset.is_favorite));
      favorite.addEventListener("click", async () => {
        favorite.disabled = true;
        try {
          await saveMediaAssetMetadata(asset.id, !asset.is_favorite, asset.tags || [], (asset.collections || []).map(item => item.id));
          await loadMediaLibrary();
        } catch (error) { setMessage(error.message || "No se pudo actualizar el favorito."); favorite.disabled = false; }
      });
      const tagsInput = document.createElement("input");
      tagsInput.type = "text";
      tagsInput.maxLength = 620;
      tagsInput.placeholder = "Etiquetas separadas por comas";
      tagsInput.value = (asset.tags || []).join(", ");
      tagsInput.setAttribute("aria-label", "Etiquetas del archivo");
      const collectionSelect = document.createElement("select");
      collectionSelect.multiple = true;
      collectionSelect.size = Math.min(3, Math.max(2, mediaCollections.length));
      collectionSelect.setAttribute("aria-label", "Colecciones del archivo");
      for (const collection of mediaCollections) {
        const option = new Option(collection.name, collection.id);
        option.selected = (asset.collections || []).some(item => item.id === collection.id);
        collectionSelect.add(option);
      }
      const saveMetadata = document.createElement("button");
      saveMetadata.type = "button";
      saveMetadata.className = "secondary";
      saveMetadata.textContent = "Guardar etiquetas y colecciones";
      saveMetadata.addEventListener("click", async () => {
        const tags = tagsInput.value.split(",").map(value => value.trim()).filter(Boolean);
        const collectionIds = [...collectionSelect.selectedOptions].map(option => option.value);
        saveMetadata.disabled = true;
        try {
          await saveMediaAssetMetadata(asset.id, asset.is_favorite, tags, collectionIds);
          await loadMediaLibrary();
          setMessage("Organización del archivo guardada.");
        } catch (error) { setMessage(error.message || "No se pudieron guardar los cambios."); saveMetadata.disabled = false; }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary";
      remove.textContent = "Eliminar archivo";
      remove.addEventListener("click", async () => {
        if (!window.confirm("¿Eliminar permanentemente este archivo de la biblioteca local?")) return;
        remove.disabled = true;
        try {
          const deleted = await api("/api/v1/media/library/" + encodeURIComponent(asset.id), { method: "DELETE" });
          const result = await deleted.json();
          if (!deleted.ok) throw new Error(result.error?.message || "No se pudo eliminar el archivo.");
          await loadMediaLibrary();
        } catch (error) { setMessage(error.message || "No se pudo eliminar el archivo."); remove.disabled = false; }
      });
      const tagsLabel = document.createElement("small");
      tagsLabel.textContent = (asset.tags || []).length ? "Etiquetas: " + asset.tags.join(", ") : "Sin etiquetas";
      card.append(previewButton, prompt, meta, favorite, tagsLabel, tagsInput, collectionSelect, saveMetadata, remove);
      libraryHost.append(card);
    }
  }
  function mediaOutputCard(jobId, output, index, blob) {
    const objectUrl = URL.createObjectURL(blob);
    const card = document.createElement("div");
    card.className = "media-result-card";
    if (blob.type.startsWith("image/")) {
      const preview = document.createElement("img");
      preview.src = objectUrl;
      preview.alt = output.filename || "Imagen generada";
      card.append(preview);
    } else if (blob.type.startsWith("video/")) {
      const preview = document.createElement("video");
      preview.src = objectUrl;
      preview.controls = true;
      preview.playsInline = true;
      card.append(preview);
    }
    const download = document.createElement("a");
    download.href = objectUrl;
    download.download = output.filename || "nexora-media";
    download.textContent = "Descargar " + (output.filename || "archivo generado");
    card.append(download);
    addLibraryImportButton(card, jobId, index);
    return card;
  }
  async function loadMediaHistory() {
    if (!historyHost || !state.token) return;
    const response = await api("/api/v1/media/jobs", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudo cargar el historial.");
    historyHost.replaceChildren();
    const jobs = data.jobs || [];
    if (!jobs.length) {
      historyHost.textContent = "Todavía no hay generaciones guardadas.";
      return;
    }
    for (const job of jobs) {
      const row = document.createElement("div");
      row.className = "media-history-item";
      const info = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = (job.kind === "video" ? "Vídeo" : "Imagen") + " · " + job.status;
      const prompt = document.createElement("p");
      prompt.textContent = job.prompt;
      const date = document.createElement("small");
      date.textContent = new Date(job.created_at).toLocaleString();
      info.append(title, prompt, date);
      const actions = document.createElement("div");
      actions.className = "workflow-profile-actions";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "secondary";
      const visionJob = (job.outputs || []).some(item => item?.source === "vision");
      const visionAsset = (job.outputs || []).find(item => item?.source === "vision" && typeof item.asset_id === "string");
      open.textContent = visionAsset ? "Abrir imagen guardada" : visionJob ? "Imagen pendiente de guardar" : job.status === "completed" ? "Ver resultado" : "Actualizar estado";
      open.disabled = visionJob && !visionAsset;
      open.addEventListener("click", async () => {
        open.disabled = true;
        try {
          if (visionAsset) {
            const fileResponse = await api("/api/v1/media/library/" + encodeURIComponent(visionAsset.asset_id) + "/file", { cache: "no-store" });
            if (!fileResponse.ok) throw new Error("La imagen guardada ya no está disponible en la biblioteca.");
            const blob = await fileResponse.blob();
            openMediaPreview(blob, { filename: visionAsset.filename, mime_type: visionAsset.mime_type, prompt: job.prompt });
            setMessage("Imagen recuperada desde el historial local de NEXORA.");
            return;
          }
          const statusResponse = await api("/api/v1/media/jobs/" + encodeURIComponent(job.job_id), { cache: "no-store" });
          const statusData = await statusResponse.json();
          if (!statusResponse.ok) throw new Error(statusData.error?.message || "No se pudo actualizar la tarea.");
          const current = statusData.job;
          setMessage(current.status_note || ("Tarea " + current.job_id + ": " + current.status + "."));
          $("media-results").replaceChildren();
          if (current.status === "completed") {
            for (let index = 0; index < (current.outputs || []).length; index++) {
              const outputResponse = await api("/api/v1/media/jobs/" + encodeURIComponent(job.job_id) + "/outputs/" + index);
              if (!outputResponse.ok) continue;
              const blob = await outputResponse.blob();
              $("media-results").append(mediaOutputCard(job.job_id, current.outputs[index], index, blob));
            }
          }
          await loadMediaHistory();
        } catch (error) { setMessage(error.message || "No se pudo recuperar la tarea."); }
        finally { open.disabled = false; }
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary";
      remove.textContent = "Quitar del historial";
      remove.addEventListener("click", async () => {
        if (!window.confirm("¿Quitar este registro del historial local? No elimina archivos de ComfyUI.")) return;
        remove.disabled = true;
        try {
          const deleteResponse = await api("/api/v1/media/jobs/" + encodeURIComponent(job.job_id), { method: "DELETE" });
          if (!deleteResponse.ok) throw new Error("No se pudo quitar el registro.");
          await loadMediaHistory();
        } catch (error) { setMessage(error.message); remove.disabled = false; }
      });
      actions.append(open, remove);
      row.append(info, actions);
      historyHost.append(row);
    }
  }

  async function refreshProfiles() {
    const response = await api("/api/v1/media/workflows", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron cargar los perfiles.");
    profiles = data.workflows || [];
    const selected = profileSelect.value;
    profileSelect.replaceChildren();
    const filtered = profiles.filter(item => item.kind === $("media-kind").value);
    if (!filtered.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No hay perfiles para este tipo";
      profileSelect.append(option);
    } else {
      for (const profile of filtered) {
        const option = document.createElement("option");
        option.value = profile.id;
        option.textContent = profile.name;
        profileSelect.append(option);
      }
      if (filtered.some(item => item.id === selected)) profileSelect.value = selected;
    }
  }
  function selectedProfile() {
    return profiles.find(item => item.id === profileSelect.value) || null;
  }
  const mappingFields = [
    ["aspect_ratio", "Relación de aspecto", "text"],
    ["width", "Ancho", "number"], ["height", "Alto", "number"],
    ["steps", "Steps", "number"], ["cfg", "CFG", "number"],
    ["sampler", "Sampler", "text"], ["seed", "Seed", "number"],
    ["frames", "Frames", "number"]
  ];
  function currentNodeMapping() {
    try {
      const parsed = JSON.parse($("media-node-mapping").value || "{}");
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch { return {}; }
  }
  function renderMappingEditor(workflow, preferredMapping = currentNodeMapping()) {
    const host = $("media-mapping-controls");
    const fields = mappingFields.filter(([key]) => key !== "frames" || $("media-kind").value === "video");
    const nodes = Object.entries(workflow || {}).filter(([, node]) =>
      node && typeof node === "object" && node.inputs && typeof node.inputs === "object" && !Array.isArray(node.inputs));
    host.replaceChildren();
    if (!nodes.length) {
      host.textContent = "Carga un workflow para crear las vinculaciones.";
      $("media-mapping-count").textContent = "0 vinculados";
      return;
    }
    for (const [field, label, expected] of fields) {
      const row = document.createElement("label");
      row.className = "node-mapping-row";
      const caption = document.createElement("span");
      caption.textContent = label;
      const select = document.createElement("select");
      select.dataset.mappingField = field;
      const none = document.createElement("option");
      none.value = "";
      none.textContent = "Sin asignar";
      select.append(none);
      for (const [nodeId, node] of nodes) {
        for (const [inputName, inputValue] of Object.entries(node.inputs)) {
          const compatible = expected === "number"
            ? typeof inputValue === "number" && Number.isFinite(inputValue)
            : typeof inputValue === "string";
          if (!compatible) continue;
          const option = document.createElement("option");
          option.value = JSON.stringify({node_id: String(nodeId), input: inputName});
          option.textContent = nodeId + " · " + (node.class_type || "Nodo") + " → " + inputName;
          select.append(option);
        }
      }
      const current = preferredMapping[field];
      if (current && typeof current.node_id === "string" && typeof current.input === "string") {
        const encoded = JSON.stringify(current);
        if ([...select.options].some(option => option.value === encoded)) select.value = encoded;
      }
      select.addEventListener("change", syncVisualMapping);
      row.append(caption, select);
      if (select.options.length === 1) {
        select.disabled = true;
        const hint = document.createElement("small");
        hint.textContent = "No hay entradas compatibles";
        row.append(hint);
      }
      host.append(row);
    }
    const count = Object.keys(preferredMapping || {}).length;
    $("media-mapping-count").textContent = count + " vinculados";
    renderMappingPreview(workflow);
  }
  function inspectNodeMapping(workflow, mapping) {
    const errors = [];
    const rows = [];
    const targets = new Map();
    const allowed = new Map(mappingFields.map(([key, , type]) => [key, type]));
    for (const [field, target] of Object.entries(mapping || {})) {
      if (!allowed.has(field)) { errors.push("Parámetro no admitido: " + field); continue; }
      if (!target || typeof target !== "object" || Array.isArray(target) ||
          typeof target.node_id !== "string" || typeof target.input !== "string") {
        errors.push(field + ": destino incompleto."); continue;
      }
      const node = workflow?.[target.node_id];
      if (!node || !node.inputs || !Object.prototype.hasOwnProperty.call(node.inputs, target.input)) {
        errors.push(field + ": no existe el nodo " + target.node_id + " o la entrada " + target.input + ".");
        continue;
      }
      const expected = allowed.get(field);
      const value = node.inputs[target.input];
      const compatible = expected === "number"
        ? typeof value === "number" && Number.isFinite(value)
        : typeof value === "string";
      if (!compatible) {
        errors.push(field + ": el tipo actual de " + target.node_id + "." + target.input + " no es compatible.");
        continue;
      }
      const key = target.node_id + "::" + target.input;
      if (targets.has(key)) errors.push(field + " y " + targets.get(key) + " apuntan a la misma entrada (" + target.node_id + "." + target.input + ").");
      else targets.set(key, field);
      const valueInputIds = {
        aspect_ratio: "media-aspect", width: "media-width", height: "media-height",
        steps: "media-steps", cfg: "media-cfg", sampler: "media-sampler",
        seed: "media-seed", frames: "media-frames"
      };
      const requested = $(valueInputIds[field])?.value;
      if (requested === undefined || requested === "" || (expected === "number" && !Number.isFinite(Number(requested)))) {
        errors.push(field + ": el valor solicitado no es válido.");
        continue;
      }
      rows.push({field,target,node,currentValue:value,requestedValue:expected === "number" ? Number(requested) : requested});
    }
    return {errors,rows};
  }
  function renderMappingPreview(workflow = activeWorkflow) {
    const host = $("media-mapping-preview");
    if (!host) return;
    host.replaceChildren();
    if (!workflow) { host.textContent = "La revisión aparecerá cuando cargues un workflow."; return; }
    let mapping;
    try {
      const raw = $("media-node-mapping").value.trim();
      mapping = raw ? JSON.parse(raw) : {};
      if (!mapping || typeof mapping !== "object" || Array.isArray(mapping)) throw new Error("El mapa debe ser un objeto.");
    } catch {
      host.textContent = "JSON inválido: corrige el mapa avanzado antes de continuar.";
      host.dataset.invalid = "true";
      return;
    }
    const result = inspectNodeMapping(workflow, mapping);
    if ($("media-kind").value !== "video" && Object.prototype.hasOwnProperty.call(mapping, "frames")) {
      result.errors.push("Frames solo puede vincularse en workflows de vídeo.");
    }
    host.dataset.invalid = result.errors.length ? "true" : "false";
    if (result.errors.length) {
      const title = document.createElement("strong");
      title.textContent = "Hay " + result.errors.length + " problema(s)";
      host.append(title);
      for (const error of result.errors) {
        const item = document.createElement("p");
        item.className = "mapping-error";
        item.textContent = "• " + error;
        host.append(item);
      }
    } else {
      const title = document.createElement("strong");
      title.textContent = result.rows.length ? "Vinculaciones válidas" : "Sin vinculaciones";
      host.append(title);
      for (const row of result.rows) {
        const item = document.createElement("p");
        item.className = "mapping-preview-row";
        item.textContent = row.field + " → nodo " + row.target.node_id + " · " +
          (row.node.class_type || "Nodo") + " / " + row.target.input + " · actual: " +
          JSON.stringify(row.currentValue) + " → nuevo: " + JSON.stringify(row.requestedValue);
        host.append(item);
      }
    }
  }
  function syncVisualMapping() {
    const host = $("media-mapping-controls");
    const mapping = {};
    for (const control of host.querySelectorAll("select[data-mapping-field]")) {
      if (!control.value) continue;
      mapping[control.dataset.mappingField] = JSON.parse(control.value);
    }
    $("media-node-mapping").value = JSON.stringify(mapping, null, 2);
    $("media-mapping-count").textContent = Object.keys(mapping).length + " vinculados";
    renderMappingPreview();
  }
  function renderNodeCatalog(workflow) {
    const lines = Object.entries(workflow || {}).map(([id, node]) => {
      const type = typeof node?.class_type === "string" ? node.class_type : "Nodo";
      const inputs = node?.inputs && typeof node.inputs === "object" ? Object.keys(node.inputs) : [];
      return id + " · " + type + " → " + (inputs.length ? inputs.join(", ") : "sin entradas");
    });
    $("media-node-catalog").textContent = lines.length ? lines.join("\n") : "No se encontraron nodos.";
    renderMappingEditor(workflow);
  }
  async function refreshStarterCheckpoints() {
    if (!state.token) { showConnection(); setMessage("Conecta primero NEXORA Core."); return; }
    const refresh = $("media-starter-refresh");
    const select = $("media-starter-checkpoint");
    const status = $("media-starter-status");
    refresh.disabled = true;
    status.textContent = "Consultando el catálogo local de ComfyUI…";
    try {
      const response = await api("/api/v1/media/checkpoints", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo consultar el catálogo.");
      const previous = select.value;
      select.replaceChildren(new Option(data.checkpoints.length
        ? "Selecciona un modelo instalado…" : "No hay checkpoints instalados", ""));
      for (const name of data.checkpoints) select.add(new Option(name, name));
      if (data.checkpoints.includes(previous)) select.value = previous;
      status.textContent = data.count
        ? data.count + " checkpoint(s) detectados en ComfyUI local."
        : "ComfyUI respondió, pero no hay checkpoints instalados en su catálogo.";
      setMessage(status.textContent);
    } catch (error) {
      select.replaceChildren(new Option("No se pudo cargar el catálogo", ""));
      status.textContent = error.message || "No se pudo consultar ComfyUI.";
      setMessage(status.textContent);
    } finally { refresh.disabled = false; }
  }
  $("media-starter-refresh").addEventListener("click", refreshStarterCheckpoints);
  $("media-starter-create").addEventListener("click", async () => {
    if (!state.token) { showConnection(); setMessage("Conecta primero NEXORA Core."); return; }
    const checkpoint = $("media-starter-checkpoint").value;
    if (!checkpoint) { setMessage("Escribe el nombre exacto de un checkpoint instalado."); return; }
    const create = $("media-starter-create");
    create.disabled = true;
    try {
      const response = await api("/api/v1/media/workflows/starter?checkpoint=" + encodeURIComponent(checkpoint), { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo crear el workflow inicial.");
      activeWorkflow = data.workflow;
      $("media-kind").value = "image";
      $("media-workflow").value = "";
      $("media-node-mapping").value = JSON.stringify(data.node_mapping || {}, null, 2);
      $("media-width").value = "1024";
      $("media-height").value = "1024";
      $("media-steps").value = "30";
      $("media-cfg").value = "7";
      $("media-sampler").value = "euler";
      $("media-seed").value = "-1";
      renderNodeCatalog(activeWorkflow);
      renderMappingEditor(activeWorkflow, data.node_mapping || {});
      setMessage("Workflow inicial creado con " + checkpoint + ". Analiza compatibilidad y ejecuta primero una prueba pequeña.");
    } catch (error) { setMessage(error.message || "No se pudo crear el workflow inicial."); }
    finally { create.disabled = false; }
  });
  async function readSelectedWorkflow() {
    if (activeWorkflow) return activeWorkflow;
    const file = $("media-workflow").files?.[0];
    if (!file) throw new Error("Selecciona un workflow JSON o carga un perfil guardado.");
    if (file.size > 2 * 1024 * 1024) throw new Error("El workflow supera el límite de 2 MB.");
    const workflow = JSON.parse(await file.text());
    if (!workflow || typeof workflow !== "object" || Array.isArray(workflow)) throw new Error("El JSON debe contener un grafo API de ComfyUI.");
    renderNodeCatalog(workflow);
    return workflow;
  }
  $("media-profile-save").addEventListener("click", async () => {
    if (!state.token) { showConnection(); setMessage("Conecta primero NEXORA Core."); return; }
    const name = $("media-profile-name").value.trim();
    if (!name) { setMessage("Escribe un nombre para el perfil."); return; }
    const save = $("media-profile-save");
    save.disabled = true;
    try {
      const workflow = await readSelectedWorkflow();
      const response = await api("/api/v1/media/workflows", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, kind: $("media-kind").value, workflow })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo guardar el perfil.");
      activeWorkflow = data.workflow.workflow;
      $("media-profile-name").value = data.workflow.name;
      await refreshProfiles();
      profileSelect.value = data.workflow.id;
      setMessage("Perfil guardado localmente: " + data.workflow.name);
    } catch (error) { setMessage(error.message || "No se pudo guardar el perfil."); }
    finally { save.disabled = false; }
  });
  $("media-profile-load").addEventListener("click", () => {
    const profile = selectedProfile();
    if (!profile) { setMessage("Selecciona un perfil guardado."); return; }
    activeWorkflow = profile.workflow;
    renderNodeCatalog(activeWorkflow);
    $("media-kind").value = profile.kind;
    renderMappingEditor(activeWorkflow);
    $("media-profile-name").value = profile.name;
    $("media-workflow").value = "";
    setMessage("Perfil cargado: " + profile.name + " · " + Object.keys(profile.workflow).length + " nodos.");
  });
  $("media-profile-delete").addEventListener("click", async () => {
    const profile = selectedProfile();
    if (!profile) { setMessage("Selecciona un perfil para eliminar."); return; }
    if (!window.confirm("¿Eliminar el perfil \"" + profile.name + "\" de este equipo?")) return;
    const remove = $("media-profile-delete");
    remove.disabled = true;
    try {
      const response = await api("/api/v1/media/workflows/" + encodeURIComponent(profile.id), { method: "DELETE" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo eliminar el perfil.");
      activeWorkflow = null;
      await refreshProfiles();
      setMessage("Perfil eliminado de la biblioteca local.");
    } catch (error) { setMessage(error.message); }
    finally { remove.disabled = false; }
  });
  const mediaTemplates = {
    image_portrait: {kind:"image",name:"Retrato detallado",settings:{aspect_ratio:"9:16",width:1024,height:1536,steps:32,cfg:6.5,sampler:"euler",seed:-1}},
    image_landscape: {kind:"image",name:"Paisaje cinematográfico",settings:{aspect_ratio:"16:9",width:1536,height:896,steps:30,cfg:7,sampler:"euler",seed:-1}},
    image_fast: {kind:"image",name:"Borrador rápido",settings:{aspect_ratio:"1:1",width:768,height:768,steps:18,cfg:6,sampler:"euler",seed:-1}},
    video_cinematic: {kind:"video",name:"Vídeo cinemático",settings:{aspect_ratio:"16:9",width:1024,height:576,steps:28,cfg:6.5,sampler:"euler",seed:-1,frames:49}},
    video_vertical: {kind:"video",name:"Vídeo vertical corto",settings:{aspect_ratio:"9:16",width:576,height:1024,steps:24,cfg:6,sampler:"euler",seed:-1,frames:65}}
  };
  $("media-template-apply").addEventListener("click", () => {
    const key = $("media-template-select").value;
    const template = mediaTemplates[key];
    if (!template) { setMessage("Selecciona una plantilla rápida."); return; }
    if (template.kind !== $("media-kind").value) {
      $("media-kind").value = template.kind;
      activeWorkflow = null;
      refreshProfiles().catch(error => setMessage(error.message));
      refreshPresets().catch(error => setMessage(error.message));
    }
    applyPresetSettings(template.settings);
    $("media-preset-name").value = template.name;
    renderMappingPreview();
    setMessage("Plantilla aplicada: " + template.name + ". Revisa los valores y las vinculaciones del workflow antes de generar.");
  });
  let presets = [];
  const presetSelect = $("media-preset-select");
  function readPresetSettings() {
    const settings = {
      aspect_ratio: $("media-aspect").value,
      width: Number($("media-width").value),
      height: Number($("media-height").value),
      steps: Number($("media-steps").value),
      cfg: Number($("media-cfg").value),
      sampler: $("media-sampler").value.trim(),
      seed: Number($("media-seed").value)
    };
    if ($("media-kind").value === "video") settings.frames = Number($("media-frames").value);
    try {
      const mappingText = $("media-node-mapping").value.trim();
      settings.node_mapping = mappingText ? JSON.parse(mappingText) : {};
    } catch { throw new Error("El mapa de nodos debe ser un JSON válido."); }
    if (!settings.node_mapping || typeof settings.node_mapping !== "object" || Array.isArray(settings.node_mapping)) {
      throw new Error("El mapa de nodos debe ser un objeto JSON.");
    }
    return settings;
  }
  function applyPresetSettings(settings) {
    $("media-aspect").value = settings.aspect_ratio ?? "16:9";
    $("media-width").value = settings.width ?? 1024;
    $("media-height").value = settings.height ?? 1024;
    $("media-steps").value = settings.steps ?? 30;
    $("media-cfg").value = settings.cfg ?? 7;
    $("media-sampler").value = settings.sampler ?? "euler";
    $("media-seed").value = settings.seed ?? -1;
    $("media-frames").value = settings.frames ?? 49;
    $("media-node-mapping").value = JSON.stringify(settings.node_mapping ?? {}, null, 2);
    if (activeWorkflow) renderMappingEditor(activeWorkflow, settings.node_mapping ?? {});
  }
  $("media-node-mapping").addEventListener("input", renderMappingPreview);
  ["media-aspect","media-width","media-height","media-steps","media-cfg","media-sampler","media-seed","media-frames"].forEach(id => {
    $(id).addEventListener("input", () => renderMappingPreview());
    $(id).addEventListener("change", () => renderMappingPreview());
  });
  $("media-node-mapping").addEventListener("change", () => {
    if (activeWorkflow) renderMappingEditor(activeWorkflow, currentNodeMapping());
  });
  async function refreshPresets() {
    const response = await api("/api/v1/media/presets", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || "No se pudieron cargar los presets.");
    presets = data.presets || [];
    const selected = presetSelect.value;
    presetSelect.replaceChildren();
    const filtered = presets.filter(item => item.kind === $("media-kind").value);
    if (!filtered.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No hay presets para este tipo";
      presetSelect.append(option);
    } else {
      for (const preset of filtered) {
        const option = document.createElement("option");
        option.value = preset.id;
        option.textContent = preset.name;
        presetSelect.append(option);
      }
      if (filtered.some(item => item.id === selected)) presetSelect.value = selected;
    }
  }
  function selectedPreset() {
    return presets.find(item => item.id === presetSelect.value) || null;
  }
  $("media-preset-save").addEventListener("click", async () => {
    if (!state.token) { showConnection(); setMessage("Conecta primero NEXORA Core."); return; }
    const name = $("media-preset-name").value.trim();
    if (!name) { setMessage("Escribe un nombre para la configuración."); return; }
    const save = $("media-preset-save");
    save.disabled = true;
    try {
      const response = await api("/api/v1/media/presets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, kind: $("media-kind").value, settings: readPresetSettings() })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo guardar el preset.");
      $("media-preset-name").value = data.preset.name;
      await refreshPresets();
      presetSelect.value = data.preset.id;
      setMessage("Configuración guardada localmente: " + data.preset.name);
    } catch (error) { setMessage(error.message); }
    finally { save.disabled = false; }
  });
  $("media-preset-load").addEventListener("click", () => {
    const preset = selectedPreset();
    if (!preset) { setMessage("Selecciona un preset guardado."); return; }
    applyPresetSettings(preset.settings);
    $("media-preset-name").value = preset.name;
    setMessage("Preferencias cargadas al formulario. Comprueba que tu workflow use esos parámetros.");
  });
  $("media-preset-delete").addEventListener("click", async () => {
    const preset = selectedPreset();
    if (!preset) { setMessage("Selecciona un preset para eliminar."); return; }
    if (!window.confirm("¿Eliminar la configuración \"" + preset.name + "\" de este equipo?")) return;
    const remove = $("media-preset-delete");
    remove.disabled = true;
    try {
      const response = await api("/api/v1/media/presets/" + encodeURIComponent(preset.id), { method: "DELETE" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo eliminar el preset.");
      await refreshPresets();
      setMessage("Preset eliminado de la biblioteca local.");
    } catch (error) { setMessage(error.message); }
    finally { remove.disabled = false; }
  });
  $("media-kind").addEventListener("change", async () => {
    activeWorkflow = null;
    $("media-workflow-report").textContent = "Carga un workflow del tipo seleccionado y analiza su compatibilidad.";
    try { await refreshProfiles(); await refreshPresets(); } catch (error) { setMessage(error.message); }
  });
  $("media-workflow-catalog").addEventListener("click", async () => {
    const button = $("media-workflow-catalog");
    const host = $("media-workflow-report");
    button.disabled = true;
    host.textContent = "Cargando biblioteca de workflows…";
    try {
      const kind = $("media-kind").value;
      const response = await api("/api/v1/media/workflow-catalog?kind=" + encodeURIComponent(kind));
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo cargar la biblioteca.");
      host.replaceChildren();
      const heading = document.createElement("strong");
      heading.textContent = "Biblioteca de plantillas · " + (kind === "image" ? "Imagen" : "Vídeo");
      host.append(heading);
      for (const blueprint of data.blueprints || []) {
        const section = document.createElement("section");
        const title = document.createElement("h4");
        title.textContent = blueprint.title;
        const description = document.createElement("p");
        description.textContent = blueprint.description;
        const family = document.createElement("p");
        family.textContent = "Familia de modelo: " + blueprint.model_family + " · Resolución/ajuste: " + blueprint.typical_resolution;
        const nodes = document.createElement("p");
        nodes.textContent = "Familias de nodos: " + blueprint.node_families.join(", ");
        const requirements = document.createElement("p");
        requirements.textContent = "Requisitos: " + blueprint.requirements.join("; ");
        const hardware = document.createElement("p");
        hardware.textContent = "Hardware: " + blueprint.hardware_notes;
        const note = document.createElement("p");
        note.textContent = "Plantilla orientativa: no incluye workflow ejecutable ni confirma compatibilidad. Carga un JSON API real de ComfyUI y ejecuta el análisis local antes de generar.";
        section.append(title, description, family, nodes, requirements, hardware, note);
        host.append(section);
      }
      if (!(data.blueprints || []).length) host.append(document.createTextNode("No hay plantillas para este tipo."));
      setMessage("Biblioteca cargada. Las plantillas son guías, no workflows probados.");
    } catch (error) {
      host.textContent = error.message || "No se pudo cargar la biblioteca.";
      setMessage(error.message || "Error al cargar la biblioteca.");
    } finally { button.disabled = false; }
  });
  $("media-workflow-inspect").addEventListener("click", async () => {
    const inspectButton = $("media-workflow-inspect");
    const reportHost = $("media-workflow-report");
    inspectButton.disabled = true;
    reportHost.textContent = "Analizando estructura del workflow…";
    try {
      const workflow = await readSelectedWorkflow();
      const response = await api("/api/v1/media/workflows/inspect", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: $("media-kind").value, workflow })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo analizar el workflow.");
      const report = data.inspection;
      reportHost.replaceChildren();
      const heading = document.createElement("strong");
      heading.textContent = "Análisis estructural completado · " + report.node_count + " nodos";
      reportHost.append(heading);
      const addSection = (title, items, emptyText) => {
        const section = document.createElement("div");
        const label = document.createElement("strong");
        label.textContent = title;
        section.append(label);
        const list = document.createElement("ul");
        for (const item of (items || []).slice(0, 40)) {
          const entry = document.createElement("li");
          entry.textContent = typeof item === "string" ? item :
            item.node_id + " · " + item.input + " → " + item.value;
          list.append(entry);
        }
        if (!list.childElementCount) {
          const entry = document.createElement("li");
          entry.textContent = emptyText;
          list.append(entry);
        }
        section.append(list);
        reportHost.append(section);
      };
      addSection("Referencias de modelos detectadas (no verifican instalación)", report.model_references,
        "No se detectaron nombres de modelos en las entradas.");
      addSection("Posibles nodos externos / custom nodes", report.custom_node_candidates,
        "No se detectaron candidatos por heurística.");
      for (const [role, items] of Object.entries(report.possible_components || {})) {
        const labels = {
          checkpoint_loaders: "Posibles cargadores de checkpoint",
          samplers: "Posibles samplers",
          latent_or_image_inputs: "Posibles entradas de imagen/latent",
          video_nodes: "Posibles nodos de vídeo",
          output_nodes: "Posibles nodos de salida"
        };
        addSection(labels[role] || role, items, "No se identificaron nodos de esta categoría.");
      }
      const summary = document.createElement("p");
      summary.textContent = "Tipos de nodo: " + (report.node_types || []).join(", ") +
        ". Entradas conectadas detectadas: " + report.linked_inputs + ".";
      reportHost.append(summary);
      addSection("Límites del análisis", report.limitations, "");
      setMessage("Análisis terminado. Revisa las dependencias antes de enviar el workflow a ComfyUI.");
    } catch (error) {
      reportHost.textContent = error.message || "No se pudo analizar el workflow.";
      setMessage(error.message || "No se pudo analizar el workflow.");
    } finally { inspectButton.disabled = false; }
  });
  $("media-dependencies-check").addEventListener("click", async () => {
    const checkButton = $("media-dependencies-check");
    const reportHost = $("media-workflow-report");
    checkButton.disabled = true;
    reportHost.textContent = "Consultando catálogos locales de ComfyUI…";
    try {
      const workflow = await readSelectedWorkflow();
      const response = await api("/api/v1/media/dependencies/check", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: $("media-kind").value, workflow })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudieron comprobar las dependencias.");
      const result = data.dependencies;
      reportHost.replaceChildren();
      const heading = document.createElement("strong");
      heading.textContent = result.available
        ? "Inventario local consultado"
        : "ComfyUI no está disponible";
      reportHost.append(heading);
      if (result.summary) {
        const summary = document.createElement("p");
        summary.textContent = "Modelos encontrados: " + result.summary.models_found +
          " · Modelos sin confirmar: " + result.summary.models_unverified +
          " · Tipos de nodo encontrados: " + result.summary.nodes_found +
          " · Tipos de nodo sin confirmar: " + result.summary.nodes_unverified +
          " · Nodos con entradas obligatorias faltantes: " + (result.summary.nodes_incompatible || 0) +
          " · Esquemas de nodo sin confirmar: " + (result.summary.nodes_schema_unverified || 0);
        reportHost.append(summary);
      }
      const addList = (title, items, renderItem) => {
        const section = document.createElement("section");
        const label = document.createElement("strong");
        label.textContent = title;
        section.append(label);
        const list = document.createElement("ul");
        for (const item of (items || []).slice(0, 100)) {
          const entry = document.createElement("li");
          entry.textContent = renderItem(item);
          list.append(entry);
        }
        if (!list.childElementCount) {
          const entry = document.createElement("li");
          entry.textContent = "No hay elementos para mostrar.";
          list.append(entry);
        }
        section.append(list);
        reportHost.append(section);
      };
      addList("Modelos", result.models, item =>
        item.value + " · " + (item.status === "available" ? "Encontrado" :
          item.status === "missing_or_unverified" ? "No encontrado / sin confirmar" : "Revisión manual necesaria") +
        (item.detail ? " — " + item.detail : ""));
      addList("Nodos de ComfyUI", result.nodes, item =>
        item.class_type + " · " + (item.status === "available" ? "Disponible en el catálogo" : "No confirmado") +
        (item.compatibility === "incompatible"
          ? " · Faltan entradas en " + Object.entries(item.missing_by_node || {})
              .map(([nodeId, names]) => "nodo " + nodeId + ": " + names.join(", ")).join("; ")
          : item.compatibility === "compatible" ? " · Entradas obligatorias presentes" : "") +
        (item.detail ? " — " + item.detail : ""));
      addList("Advertencias", result.limitations || [], item => item);
      const note = document.createElement("p");
      note.textContent = result.message ||
        "La comprobación solo consulta catálogos locales. No instala, descarga ni modifica modelos o extensiones.";
      reportHost.append(note);
      setMessage(result.available
        ? "Comprobación local terminada. Revisa los elementos sin confirmar."
        : "No se pudo comprobar el inventario porque ComfyUI no está iniciado.");
    } catch (error) {
      reportHost.textContent = error.message || "No se pudo comprobar el inventario local.";
      setMessage(error.message || "No se pudo comprobar el inventario local.");
    } finally { checkButton.disabled = false; }
  });
  $("media-setup-plan").addEventListener("click", async () => {
    const planButton = $("media-setup-plan");
    const reportHost = $("media-workflow-report");
    planButton.disabled = true;
    reportHost.textContent = "Preparando el plan de instalación local…";
    try {
      const workflow = await readSelectedWorkflow();
      const response = await api("/api/v1/media/setup/plan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: $("media-kind").value, workflow })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo preparar el plan.");
      const plan = data.setup_plan;
      reportHost.replaceChildren();
      const heading = document.createElement("strong");
      heading.textContent = plan.status === "ready_to_test"
        ? "Preparación básica completada · listo para prueba"
        : "Plan de preparación · requiere revisiones";
      reportHost.append(heading);
      const summary = document.createElement("p");
      const counts = plan.dependency_summary || {};
      summary.textContent = "Modelos confirmados: " + (counts.models_found ?? 0) +
        " · Modelos por revisar: " + (counts.models_unverified ?? 0) +
        " · Nodos confirmados: " + (counts.nodes_found ?? 0) +
        " · Nodos por revisar: " + (counts.nodes_unverified ?? 0);
      reportHost.append(summary);
      const list = document.createElement("ol");
      for (const step of (plan.steps || [])) {
        const item = document.createElement("li");
        const title = document.createElement("strong");
        title.textContent = step.title + " · " + (
          step.status === "complete" ? "Completado" :
          step.status === "required" ? "Requerido" :
          step.status === "manual_review" ? "Revisión manual" : "Siguiente paso"
        );
        const detail = document.createElement("p");
        detail.textContent = step.detail;
        item.append(title, detail);
        list.append(item);
      }
      reportHost.append(list);
      const note = document.createElement("p");
      note.textContent = "Modo de solo lectura: NEXORA no instaló, descargó ni modificó nada. Revisa las fuentes oficiales y vuelve a ejecutar el diagnóstico después de preparar el equipo.";
      reportHost.append(note);
      setMessage("Plan preparado. No se ejecutó ninguna instalación.");
    } catch (error) {
      reportHost.textContent = error.message || "No se pudo preparar el plan.";
      setMessage(error.message || "No se pudo preparar el plan.");
    } finally { planButton.disabled = false; }
  });
  $("media-install-assistant").addEventListener("click", async () => {
    const setupButton = $("media-install-assistant");
    const reportHost = $("media-workflow-report");
    if (!window.pywebview?.api?.launch_media_setup) {
      reportHost.textContent = "El asistente de Windows está incluido en la aplicación de escritorio NEXORA AI. Abre NEXORA en Windows para ejecutar el diagnóstico local.";
      setMessage("El asistente de instalación requiere la aplicación de escritorio Windows.");
      return;
    }
    if (!window.confirm("NEXORA abrirá PowerShell para ejecutar un diagnóstico de solo lectura. No instalará ni descargará nada. ¿Continuar?")) return;
    setupButton.disabled = true;
    try {
      const result = await window.pywebview.api.launch_media_setup();
      if (!result?.ok) throw new Error(result?.error || "No se pudo abrir el asistente.");
      reportHost.textContent = "Asistente abierto en una ventana de PowerShell. Sigue las instrucciones y revisa la página oficial antes de descargar o instalar ComfyUI.";
      setMessage("Asistente de Windows abierto. No se han realizado instalaciones.");
    } catch (error) {
      reportHost.textContent = error.message || "No se pudo abrir el asistente.";
      setMessage(error.message || "No se pudo abrir el asistente.");
    } finally { setupButton.disabled = false; }
  });
  $("media-diagnostics").addEventListener("click", async () => {
    const diagnosticsButton = $("media-diagnostics");
    const reportHost = $("media-workflow-report");
    if (!state.token) {
      showConnection();
      setMessage("Conecta NEXORA Core para consultar el inventario local.");
      return;
    }
    diagnosticsButton.disabled = true;
    reportHost.replaceChildren();
    setMessage("Consultando GPU y catálogos de modelos de ComfyUI…");
    try {
      const response = await api("/api/v1/media/diagnostics", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo consultar el diagnóstico.");
      const report = data.diagnostics || {};
      const addLine = (text, strong = false) => {
        const line = document.createElement(strong ? "strong" : "p");
        if (!strong) line.className = "mapping-preview-row";
        line.textContent = text;
        reportHost.append(line);
      };
      addLine("Diagnóstico local de ComfyUI", true);
      if (!report.available) {
        addLine("Motor no disponible: " + (report.error || "Inicia ComfyUI en este equipo."));
      } else {
        const version = report.system?.comfyui_version;
        if (version) addLine("ComfyUI: " + version);
        const devices = Array.isArray(report.devices) ? report.devices : [];
        addLine(devices.length ? "Dispositivos detectados:" : "ComfyUI no reportó dispositivos gráficos.");
        for (const device of devices) {
          let line = "• " + (device.name || "Dispositivo sin nombre");
          if (Number.isFinite(device.vram_total_bytes)) {
            line += " · VRAM total " + (device.vram_total_bytes / (1024 ** 3)).toFixed(1) + " GB";
          }
          if (Number.isFinite(device.vram_free_bytes)) {
            line += " · libre " + (device.vram_free_bytes / (1024 ** 3)).toFixed(1) + " GB";
          }
          addLine(line);
        }
        addLine("Catálogos de modelos:", true);
        for (const model of (Array.isArray(report.models) ? report.models : [])) {
          const count = Number.isInteger(model.count) ? model.count + " archivo(s)" : "no disponible";
          addLine("• " + model.label + ": " + count);
          if (Array.isArray(model.examples) && model.examples.length) {
            addLine("  Ejemplos: " + model.examples.join(", "));
          }
        }
      }
      for (const limitation of (Array.isArray(report.limitations) ? report.limitations : [])) {
        addLine("Nota: " + limitation);
      }
      setMessage(report.available
        ? "Diagnóstico terminado. La presencia de modelos no sustituye una prueba de generación."
        : "ComfyUI no está iniciado o no responde. No se modificó el equipo.");
    } catch (error) {
      reportHost.textContent = error.message || "No se pudo completar el diagnóstico.";
      setMessage(error.message || "No se pudo completar el diagnóstico.");
    } finally {
      diagnosticsButton.disabled = false;
    }
  });
  const panel = button.closest("details");
  panel?.addEventListener("toggle", async () => {
    if (!panel.open || !state.token) return;
    try { await refreshProfiles(); await refreshPresets(); } catch (error) { setMessage(error.message); }
    setMessage("Comprobando motor multimedia local…");
    try {
      const response = await api("/api/v1/media/status", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo consultar el motor.");
      const media = data.media;
      setMessage(media.available
        ? "ComfyUI está disponible en este equipo. Selecciona un workflow API compatible."
        : "ComfyUI no está disponible. " + (media.error || "Inicia el motor local."));
    } catch (error) { setMessage(error.message); }
  });
  $("media-workflow").addEventListener("change", () => {
    activeWorkflow = null;
    const file = $("media-workflow").files?.[0];
    if (file && file.size > 2 * 1024 * 1024) {
      $("media-workflow").value = "";
      setMessage("El workflow supera el límite de 2 MB.");
    } else if (file) {
      setMessage("Workflow seleccionado: " + file.name + " · leyendo nodos…");
      file.text().then(raw => {
        const workflow = JSON.parse(raw);
        if (!workflow || typeof workflow !== "object" || Array.isArray(workflow)) throw new Error("JSON de workflow no válido.");
        activeWorkflow = workflow;
        renderNodeCatalog(workflow);
        setMessage("Workflow listo. Ya puedes vincular visualmente los parámetros compatibles.");
      }).catch(error => setMessage(error.message || "No se pudo leer el workflow."));
    }
  });
  $("media-test-generate").addEventListener("click", () => {
    if (!activeWorkflow) {
      setMessage("Primero busca un checkpoint instalado y crea el workflow inicial de imagen.");
      return;
    }
    if ($( "media-kind" ).value !== "image") $("media-kind").value = "image";
    const testPrompt = "Cinematic photorealistic concept art of a futuristic coastal city at golden hour, detailed modern architecture, atmospheric ocean reflections, dramatic volumetric sunlight, realistic materials, professional film still, crisp fine details, balanced composition";
    if (!window.confirm("NEXORA enviará una generación de prueba a tu ComfyUI local. Puede consumir tiempo y memoria GPU. ¿Continuar?")) return;
    $("media-prompt").value = testPrompt;
    button.click();
  });
  button.addEventListener("click", async () => {
    if (!state.token) { showConnection(); setMessage("Conecta primero NEXORA Core."); return; }
    const prompt = $("media-prompt").value.trim();
    if (!prompt) { setMessage("Escribe una descripción para la creación."); return; }
    button.disabled = true;
    setMessage("Leyendo workflow y conectando con ComfyUI local…");
    try {
      const workflow = await readSelectedWorkflow();
      const presetSettings = readPresetSettings();
      const mappingCheck = inspectNodeMapping(workflow, presetSettings.node_mapping);
      if (mappingCheck.errors.length) {
        renderMappingPreview(workflow);
        throw new Error("Corrige los conflictos del mapa antes de enviar: " + mappingCheck.errors.join(" "));
      }
      renderMappingPreview(workflow);
      const response = await api("/api/v1/media/jobs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: $("media-kind").value, prompt, workflow,
          preset_settings: presetSettings, node_mapping: presetSettings.node_mapping })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo enviar la tarea.");
      const jobId = data.job.job_id;
      setMessage("Tarea enviada a ComfyUI. ID: " + jobId + ". Consultando resultado…");
      await loadMediaHistory();
      const started = Date.now();
      $("media-results").replaceChildren();
      const poll = async () => {
        try {
          if (Date.now() - started > 10 * 60 * 1000) {
            setMessage("La tarea sigue sin confirmación tras 10 minutos. Comprueba la cola y el historial de ComfyUI.");
            button.disabled = false;
            return;
          }
          const statusResponse = await api("/api/v1/media/jobs/" + encodeURIComponent(jobId), { cache: "no-store" });
          const statusData = await statusResponse.json();
          if (!statusResponse.ok) throw new Error(statusData.error?.message || "No se pudo consultar la tarea.");
          const job = statusData.job;
          if (job.status === "queued") {
            const position = Number.isInteger(job.queue_position) && job.queue_position > 0
              ? " Posición en cola: " + job.queue_position + "."
              : "";
            const total = Number.isInteger(job.queue_total) ? " Tareas en cola/ejecución: " + job.queue_total + "." : "";
            setMessage("Esperando turno en ComfyUI." + position + total);
          } else if (job.status === "running") {
            setMessage("ComfyUI está procesando la generación. El motor no ofrece un porcentaje fiable en esta consulta.");
          }
          if (job.status === "completed") {
            const names = (job.outputs || []).map(item => item.filename).filter(Boolean);
            setMessage(names.length ? "Generación terminada. Cargando resultados…" : "ComfyUI marcó la tarea como terminada, pero no devolvió archivos para mostrar.");
            for (let index = 0; index < (job.outputs || []).length; index++) {
              const output = job.outputs[index];
              const outputResponse = await api("/api/v1/media/jobs/" + encodeURIComponent(jobId) + "/outputs/" + index);
              if (!outputResponse.ok) continue;
              const blob = await outputResponse.blob();
              const objectUrl = URL.createObjectURL(blob);
              const card = document.createElement("div");
              card.className = "media-result-card";
              if (blob.type.startsWith("image/")) {
                const preview = document.createElement("img");
                preview.src = objectUrl;
                preview.alt = output.filename || "Imagen generada";
                card.append(preview);
              } else if (blob.type.startsWith("video/")) {
                const preview = document.createElement("video");
                preview.src = objectUrl;
                preview.controls = true;
                preview.playsInline = true;
                card.append(preview);
              }
              const download = document.createElement("a");
              download.href = objectUrl;
              download.download = output.filename || "nexora-media";
              download.textContent = "Descargar " + (output.filename || "archivo generado");
              card.append(download);
              addLibraryImportButton(card, jobId, index);
              $("media-results").append(card);
            }
            setMessage("Resultados listos. Puedes verlos y descargarlos aquí.");
            await loadMediaHistory();
            button.disabled = false;
            return;
          }
          if (job.status === "error" || job.status === "failed") {
            setMessage("ComfyUI informó un error. Revisa el registro de esa tarea en ComfyUI.");
            await loadMediaHistory();
            button.disabled = false;
            return;
          }
          window.setTimeout(poll, 2500);
        } catch (error) { setMessage(error.message); button.disabled = false; }
      };
      window.setTimeout(poll, 1500);
    } catch (error) {
      setMessage(error.message || "No se pudo procesar el workflow.");
      button.disabled = false;
    }
  });
  $("media-library-create-collection").addEventListener("click", async () => {
    const input = $("media-library-new-collection");
    const name = input.value.trim();
    if (!name) { setMessage("Escribe un nombre para la colección."); return; }
    try {
      const response = await api("/api/v1/media/collections", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "No se pudo crear la colección.");
      input.value = "";
      await loadMediaLibrary();
      setMessage("Colección creada.");
    } catch (error) { setMessage(error.message || "No se pudo crear la colección."); }
  });
  $("media-library-collection-filter")?.addEventListener("change", () => loadMediaLibrary().catch(error => setMessage(error.message)));
  $("media-library-tag-filter")?.addEventListener("change", () => loadMediaLibrary().catch(error => setMessage(error.message)));
  $("media-library-favorites-only")?.addEventListener("change", () => loadMediaLibrary().catch(error => setMessage(error.message)));
  $("media-library-refresh").addEventListener("click", async () => {
    const refresh = $("media-library-refresh");
    refresh.disabled = true;
    try { await loadMediaLibrary(); setMessage("Biblioteca actualizada."); }
    catch (error) { setMessage(error.message || "No se pudo actualizar la biblioteca."); }
    finally { refresh.disabled = false; }
  });
  librarySearch?.addEventListener("input", () => {
    window.clearTimeout(librarySearch._nexoraTimer);
    librarySearch._nexoraTimer = window.setTimeout(() => {
      loadMediaLibrary().catch(error => { libraryHost.textContent = error.message; });
    }, 250);
  });
  libraryKind?.addEventListener("change", () => {
    loadMediaLibrary().catch(error => { libraryHost.textContent = error.message; });
  });
  $("media-history-refresh").addEventListener("click", async () => {
    const refresh = $("media-history-refresh");
    refresh.disabled = true;
    try { await loadMediaHistory(); setMessage("Historial actualizado."); }
    catch (error) { setMessage(error.message || "No se pudo actualizar el historial."); }
    finally { refresh.disabled = false; }
  });
  loadMediaLibrary().catch(() => { if (libraryHost) libraryHost.textContent = "Conecta NEXORA Core para consultar la biblioteca local."; });
  loadMediaHistory().catch(() => {
    if (historyHost) historyHost.textContent = "Conecta NEXORA Core para consultar el historial local.";
  });
})();