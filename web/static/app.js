const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const convertBtn = document.getElementById("convert-btn");
const copyBtn = document.getElementById("copy-btn");
const downloadBtn = document.getElementById("download-btn");
const outputText = document.getElementById("output-text");
const outputPlaceholder = document.getElementById("output-placeholder");
const fileMeta = document.getElementById("file-meta");
const fileList = document.getElementById("file-list");
const fileCount = document.getElementById("file-count");
const clearFilesBtn = document.getElementById("clear-files");
const statusEl = document.getElementById("status");
const charCount = document.getElementById("char-count");

let selectedFiles = [];
let currentMarkdown = "";

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setStatus(message, type = "loading") {
  statusEl.textContent = message;
  statusEl.className = `status is-visible status-${type}`;
  if (type === "loading") {
    statusEl.innerHTML = `<span class="spinner"></span>${message}`;
  }
}

function clearStatus() {
  statusEl.className = "status";
  statusEl.textContent = "";
}

function fileKey(file) {
  return `${file.name}|${file.size}|${file.lastModified}`;
}

function addFiles(fileListLike) {
  const incoming = Array.from(fileListLike || []);
  if (incoming.length === 0) return;

  const seen = new Set(selectedFiles.map(fileKey));
  for (const file of incoming) {
    const key = fileKey(file);
    if (!seen.has(key)) {
      selectedFiles.push(file);
      seen.add(key);
    }
  }
  renderFileList();
  resetOutput();
  clearStatus();
}

function removeFile(index) {
  selectedFiles.splice(index, 1);
  renderFileList();
  resetOutput();
  clearStatus();
}

function renderFileList() {
  fileList.innerHTML = "";

  if (selectedFiles.length === 0) {
    fileMeta.classList.remove("is-visible");
    convertBtn.disabled = true;
    convertBtn.textContent = "Convert to Markdown";
    return;
  }

  fileMeta.classList.add("is-visible");
  fileCount.textContent =
    selectedFiles.length === 1 ? "1 file" : `${selectedFiles.length} files`;
  clearFilesBtn.style.display = selectedFiles.length > 1 ? "" : "none";

  selectedFiles.forEach((file, index) => {
    const row = document.createElement("li");
    row.className = "file-row";
    row.innerHTML = `
      <div class="file-row-info">
        <div class="file-row-name" title="${file.name}"></div>
        <div class="file-row-size"></div>
      </div>
      <span class="file-row-status" data-status></span>
      <button type="button" class="file-remove" aria-label="Remove file">&times;</button>
    `;
    row.querySelector(".file-row-name").textContent = file.name;
    row.querySelector(".file-row-size").textContent = formatBytes(file.size);
    row.querySelector(".file-remove").addEventListener("click", () =>
      removeFile(index),
    );
    fileList.appendChild(row);
  });

  convertBtn.disabled = false;
  convertBtn.textContent =
    selectedFiles.length === 1
      ? "Convert to Markdown"
      : `Convert ${selectedFiles.length} files`;
}

function setRowStatus(index, text, kind) {
  const rows = fileList.querySelectorAll(".file-row");
  const el = rows[index]?.querySelector("[data-status]");
  if (!el) return;
  el.textContent = text;
  el.className = "file-row-status" + (kind ? ` is-${kind}` : "");
}

function resetOutput() {
  currentMarkdown = "";
  outputText.value = "";
  outputText.classList.remove("is-visible");
  outputPlaceholder.classList.remove("is-hidden");
  copyBtn.disabled = true;
  downloadBtn.disabled = true;
  charCount.textContent = "";
}

dropzone.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", (event) => {
  addFiles(event.target.files);
  fileInput.value = "";
});

clearFilesBtn.addEventListener("click", () => {
  selectedFiles = [];
  renderFileList();
  resetOutput();
  clearStatus();
});

["dragenter", "dragover"].forEach((eventName) => {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.add("is-dragover");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  dropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropzone.classList.remove("is-dragover");
  });
});

dropzone.addEventListener("drop", (event) => {
  addFiles(event.dataTransfer.files);
});

async function convertOne(file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch("/api/convert", {
    method: "POST",
    body: formData,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Conversion failed.");
  }
  return data.markdown;
}

convertBtn.addEventListener("click", async () => {
  if (selectedFiles.length === 0) return;

  convertBtn.disabled = true;
  clearFilesBtn.disabled = true;
  const multi = selectedFiles.length > 1;
  const sections = [];
  let failures = 0;

  for (let i = 0; i < selectedFiles.length; i++) {
    const file = selectedFiles[i];
    setStatus(
      multi
        ? `Converting ${i + 1} of ${selectedFiles.length}…`
        : "Converting…",
      "loading",
    );
    setRowStatus(i, "Converting…", null);

    try {
      const markdown = await convertOne(file);
      setRowStatus(i, "Done", "ok");
      sections.push(
        multi ? `# ${file.name}\n\n${markdown}` : markdown,
      );
    } catch (error) {
      failures += 1;
      setRowStatus(i, "Failed", "error");
      sections.push(
        multi
          ? `# ${file.name}\n\n> **Error:** ${error.message}`
          : "",
      );
      if (!multi) {
        setStatus(error.message, "error");
      }
    }
  }

  currentMarkdown = sections.filter((s) => s.trim()).join("\n\n---\n\n");

  if (currentMarkdown.trim()) {
    outputText.value = currentMarkdown;
    outputPlaceholder.classList.add("is-hidden");
    outputText.classList.add("is-visible");
    copyBtn.disabled = false;
    downloadBtn.disabled = false;
    charCount.textContent = `${currentMarkdown.length.toLocaleString()} chars`;
  }

  if (multi) {
    const ok = selectedFiles.length - failures;
    if (failures === 0) {
      clearStatus();
    } else {
      setStatus(`${ok} converted, ${failures} failed.`, failures === selectedFiles.length ? "error" : "loading");
      if (ok > 0) statusEl.classList.remove("status-loading");
    }
  } else if (currentMarkdown.trim()) {
    clearStatus();
  }

  convertBtn.disabled = false;
  clearFilesBtn.disabled = false;
});

function getOutputText() {
  return currentMarkdown || outputText.value || "";
}

function showCopyFeedback(success) {
  copyBtn.classList.toggle("is-copied", success);
  copyBtn.classList.toggle("is-failed", !success);
  copyBtn.textContent = success ? "Copied" : "Copy failed";
  setTimeout(
    () => {
      copyBtn.classList.remove("is-copied", "is-failed");
      copyBtn.textContent = "Copy";
    },
    success ? 1600 : 2200,
  );
}

async function copyToClipboard(text) {
  if (!text) return false;

  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to legacy copy.
    }
  }

  const helper = document.createElement("textarea");
  helper.value = text;
  helper.setAttribute("readonly", "");
  helper.style.position = "fixed";
  helper.style.top = "0";
  helper.style.left = "0";
  helper.style.width = "2em";
  helper.style.height = "2em";
  helper.style.padding = "0";
  helper.style.border = "none";
  helper.style.outline = "none";
  helper.style.boxShadow = "none";
  helper.style.background = "transparent";
  helper.style.opacity = "0";
  helper.style.pointerEvents = "none";

  document.body.appendChild(helper);
  helper.focus();
  helper.select();
  helper.setSelectionRange(0, text.length);

  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  }

  document.body.removeChild(helper);
  return copied;
}

copyBtn.addEventListener("click", async () => {
  const text = getOutputText();
  if (!text) return;

  const copied = await copyToClipboard(text);
  showCopyFeedback(copied);
});

downloadBtn.addEventListener("click", () => {
  if (!currentMarkdown || selectedFiles.length === 0) return;

  const baseName =
    selectedFiles.length === 1
      ? selectedFiles[0].name.replace(/\.[^.]+$/, "") || "document"
      : "converted-files";
  const blob = new Blob([currentMarkdown], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${baseName}.md`;
  anchor.click();
  URL.revokeObjectURL(url);
});

outputText.addEventListener("focus", () => outputText.select());
