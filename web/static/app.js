const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const convertBtn = document.getElementById("convert-btn");
const copyBtn = document.getElementById("copy-btn");
const downloadBtn = document.getElementById("download-btn");
const outputText = document.getElementById("output-text");
const outputPlaceholder = document.getElementById("output-placeholder");
const fileMeta = document.getElementById("file-meta");
const fileName = document.getElementById("file-name");
const fileSize = document.getElementById("file-size");
const statusEl = document.getElementById("status");
const charCount = document.getElementById("char-count");

let selectedFile = null;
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

function updateFileUI(file) {
  selectedFile = file;
  fileName.textContent = file.name;
  fileSize.textContent = formatBytes(file.size);
  fileMeta.classList.add("is-visible");
  convertBtn.disabled = false;
  clearStatus();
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
  const file = event.target.files[0];
  if (file) {
    updateFileUI(file);
    resetOutput();
  }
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
  const file = event.dataTransfer.files[0];
  if (file) {
    updateFileUI(file);
    resetOutput();
  }
});

convertBtn.addEventListener("click", async () => {
  if (!selectedFile) return;

  convertBtn.disabled = true;
  setStatus("Converting…", "loading");

  const formData = new FormData();
  formData.append("file", selectedFile);

  try {
    const response = await fetch("/api/convert", {
      method: "POST",
      body: formData,
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.error || "Conversion failed.");
    }

    currentMarkdown = data.markdown;
    outputText.value = currentMarkdown;
    outputPlaceholder.classList.add("is-hidden");
    outputText.classList.add("is-visible");
    copyBtn.disabled = false;
    downloadBtn.disabled = false;
    charCount.textContent = `${data.char_count.toLocaleString()} chars`;
    clearStatus();
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    convertBtn.disabled = false;
  }
});

function getOutputText() {
  return currentMarkdown || outputText.value || "";
}

function showCopyFeedback(success) {
  copyBtn.classList.toggle("is-copied", success);
  copyBtn.classList.toggle("is-failed", !success);
  copyBtn.textContent = success ? "Copied" : "Copy failed";
  setTimeout(() => {
    copyBtn.classList.remove("is-copied", "is-failed");
    copyBtn.textContent = "Copy";
  }, success ? 1600 : 2200);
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
  if (!currentMarkdown || !selectedFile) return;

  const baseName = selectedFile.name.replace(/\.[^.]+$/, "") || "document";
  const blob = new Blob([currentMarkdown], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${baseName}.md`;
  anchor.click();
  URL.revokeObjectURL(url);
});

outputText.addEventListener("focus", () => outputText.select());
