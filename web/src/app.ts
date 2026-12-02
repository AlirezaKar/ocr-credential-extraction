import { detectCard, guessTurns, orderQuad, outputSize, quadForTurns, warpCard, type Pt } from "./card";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const upload = $("upload") as HTMLInputElement;
const uploadZone = $("upload-zone");
const workbench = $("workbench");
const sourceCanvas = $("source-canvas") as HTMLCanvasElement;
const cropCanvas = $("crop-canvas") as HTMLCanvasElement;
const cropContext = cropCanvas.getContext("2d", { willReadFrequently: true })!;
const sourceContext = sourceCanvas.getContext("2d", { willReadFrequently: true })!;
const fileName = $("file-name");
const status = $("status");
const rotateSlider = $("rotate-slider") as HTMLInputElement;
const zoomSlider = $("zoom-slider") as HTMLInputElement;
let sourceFile: File | null = null;
let uploadedFiles: File[] = [];
let sourceZoom = 1;
let quad: Pt[] = [];
let turns = 0;
let angle = 0;
let detectedAutomatically = false;
let dragIndex = -1;
let activeTool = "crop";
let dragStart: Pt | null = null;
let quadAtDragStart: Pt[] | null = null;
let angleAtDragStart = 0;

function message(text: string, error = false) {
  status.textContent = text;
  status.classList.toggle("error", error);
}
function currentQuad(): Pt[] {
  const ordered = quadForTurns(quad, turns);
  const center = ordered.reduce((acc, p) => ({ x: acc.x + p.x / 4, y: acc.y + p.y / 4 }), { x: 0, y: 0 });
  const rad = angle * Math.PI / 180;
  return ordered.map((p) => {
    const dx = p.x - center.x, dy = p.y - center.y;
    return { x: center.x + dx * Math.cos(rad) - dy * Math.sin(rad), y: center.y + dx * Math.sin(rad) + dy * Math.cos(rad) };
  });
}
function syncSourceCanvasSize() {
  if (!basePixels) return;
  const frame = $("source-frame");
  const fit = Math.min(1, (frame.clientWidth - 20) / sourceCanvas.width, (frame.clientHeight - 20) / sourceCanvas.height);
  const scale = Math.max(0.1, fit) * sourceZoom;
  sourceCanvas.style.width = `${Math.round(sourceCanvas.width * scale)}px`;
  sourceCanvas.style.height = `${Math.round(sourceCanvas.height * scale)}px`;
  $("source-zoom-value").textContent = `${Math.round(sourceZoom * 100)}%`;
}
function drawOverlay() {
  const rect = sourceCanvas.getBoundingClientRect();
  const sx = sourceCanvas.width / rect.width, sy = sourceCanvas.height / rect.height;
  const ctx = sourceContext;
  ctx.save();
  ctx.lineWidth = Math.max(2, 2.5 * sx);
  ctx.strokeStyle = "#21d6c2";
  ctx.fillStyle = "rgba(16, 194, 170, .10)";
  ctx.beginPath();
  currentQuad().forEach((p, i) => i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y));
  ctx.closePath(); ctx.fill(); ctx.stroke();
  currentQuad().forEach((p, i) => {
    ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(7, 7 * sx), 0, Math.PI * 2);
    ctx.fillStyle = "#f7fbff"; ctx.fill(); ctx.lineWidth = Math.max(2, 2 * sx); ctx.strokeStyle = "#00b9f4"; ctx.stroke();
    ctx.fillStyle = "#072238"; ctx.font = `${Math.max(8, 9 * sx)}px sans-serif`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(String(i + 1), p.x, p.y);
  });
  ctx.restore();
  // Drawing handles directly onto the source erases the photo. Keep a clean copy under the overlay.
  void sy;
  updateCrop();
}
let basePixels: ImageData | null = null;
function drawSource() { if (basePixels) { syncSourceCanvasSize(); sourceContext.putImageData(basePixels, 0, 0); drawOverlay(); } }
function updateCrop() {
  if (!basePixels || quad.length !== 4) return;
  const size = outputSize(currentQuad(), 1, true);
  const cap = 1450 / Math.max(size.W, size.H);
  const w = Math.max(220, Math.round(size.W * Math.min(1, cap)));
  const h = Math.max(140, Math.round(size.H * Math.min(1, cap)));
  const warped = warpCard(basePixels, currentQuad(), w, h, 0);
  cropCanvas.width = warped.width; cropCanvas.height = warped.height;
  cropContext.putImageData(warped, 0, 0);
  cropCanvas.style.transform = `scale(${Number(zoomSlider.value) / 100})`;
}
function renderQueue() {
  const queue = $("image-queue");
  queue.replaceChildren();
  queue.classList.toggle("hidden", uploadedFiles.length < 2);
  uploadedFiles.forEach((file, index) => {
    const item = document.createElement("div"); item.className = `queue-item${file === sourceFile ? " active" : ""}`;
    const select = document.createElement("button"); select.className = "queue-select"; select.type = "button";
    select.textContent = `${index + 1}. ${file.name}`; select.title = "انتخاب تصویر";
    select.addEventListener("click", () => setImage(file));
    const remove = document.createElement("button"); remove.className = "queue-remove"; remove.type = "button"; remove.textContent = "×"; remove.title = "حذف این تصویر";
    remove.addEventListener("click", () => discardFile(file));
    item.append(select, remove); queue.append(item);
  });
  $("discard-current").toggleAttribute("disabled", !sourceFile);
  $("discard-all").toggleAttribute("disabled", uploadedFiles.length === 0);
}
function clearEditor() {
  sourceFile = null; basePixels = null; quad = []; turns = 0; angle = 0; sourceZoom = 1;
  sourceCanvas.width = 1; sourceCanvas.height = 1; sourceCanvas.style.width = ""; sourceCanvas.style.height = "";
  cropCanvas.width = 1; cropCanvas.height = 1;
  workbench.classList.add("hidden"); uploadZone.classList.remove("compact");
  $("results").classList.add("hidden"); upload.value = "";
  message("تصویر حذف شد. می‌توانید عکس دیگری بارگذاری کنید.");
  renderQueue();
}
function discardFile(file: File) {
  const index = uploadedFiles.indexOf(file);
  if (index < 0) return;
  uploadedFiles.splice(index, 1);
  if (file === sourceFile) {
    const next = uploadedFiles[Math.min(index, uploadedFiles.length - 1)];
    if (next) setImage(next); else clearEditor();
  } else renderQueue();
}
function detectionCanvas(): HTMLCanvasElement {
  const clean = document.createElement("canvas");
  clean.width = sourceCanvas.width; clean.height = sourceCanvas.height;
  clean.getContext("2d", { willReadFrequently: true })!.putImageData(basePixels!, 0, 0);
  return clean;
}
function setImage(file: File) {
  sourceFile = file;
  sourceZoom = 1;
  renderQueue();
  fileName.textContent = file.name;
  $("results").classList.add("hidden");
  const img = new Image();
  img.onload = () => {
    const scale = Math.min(1, 1700 / Math.max(img.naturalWidth, img.naturalHeight));
    sourceCanvas.width = Math.round(img.naturalWidth * scale);
    sourceCanvas.height = Math.round(img.naturalHeight * scale);
    sourceContext.clearRect(0, 0, sourceCanvas.width, sourceCanvas.height);
    sourceContext.drawImage(img, 0, 0, sourceCanvas.width, sourceCanvas.height);
    basePixels = sourceContext.getImageData(0, 0, sourceCanvas.width, sourceCanvas.height);
    const autoQuad = detectCard(detectionCanvas());
    detectedAutomatically = autoQuad !== null;
    quad = autoQuad ?? [
      { x: 8, y: 8 }, { x: sourceCanvas.width - 8, y: 8 },
      { x: sourceCanvas.width - 8, y: sourceCanvas.height - 8 }, { x: 8, y: sourceCanvas.height - 8 },
    ];
    quad = orderQuad(quad);
    turns = guessTurns(basePixels, quad);
    angle = 0; rotateSlider.value = "0";
    workbench.classList.remove("hidden"); uploadZone.classList.add("compact");
    const badge = document.querySelector<HTMLElement>(".auto-badge");
    if (badge) badge.innerHTML = `<i></i> ${detectedAutomatically ? "تشخیص خودکار" : "تنظیم دستی کادر"}`;
    message(detectedAutomatically ? "کارت پیدا شد؛ گوشه‌ها را بکشید یا زاویه را تنظیم کنید." : "کارت به‌طور خودکار پیدا نشد؛ گوشه‌ها را روی کارت قرار دهید.");
    drawSource(); URL.revokeObjectURL(img.src);
  };
  img.onerror = () => message("خواندن تصویر ممکن نشد. فایل دیگری را امتحان کنید.", true);
  img.src = URL.createObjectURL(file);
}
upload.addEventListener("change", () => {
  const chosen = Array.from(upload.files ?? []);
  if (!chosen.length) return;
  uploadedFiles.push(...chosen); renderQueue(); setImage(chosen[chosen.length - 1]); upload.value = "";
});
$("browse").addEventListener("click", () => upload.click());
$("discard-current").addEventListener("click", () => { if (sourceFile) discardFile(sourceFile); });
$("discard-all").addEventListener("click", () => { uploadedFiles = []; clearEditor(); });
$("source-zoom-in").addEventListener("click", () => { sourceZoom = Math.min(2.5, sourceZoom + 0.15); drawSource(); });
$("source-zoom-out").addEventListener("click", () => { sourceZoom = Math.max(0.5, sourceZoom - 0.15); drawSource(); });
$("source-zoom-fit").addEventListener("click", () => { sourceZoom = 1; drawSource(); });
$("upload-zone").addEventListener("dragover", (e) => { e.preventDefault(); uploadZone.classList.add("dragging"); });
$("upload-zone").addEventListener("dragleave", () => uploadZone.classList.remove("dragging"));
$("upload-zone").addEventListener("drop", (e) => {
  e.preventDefault(); uploadZone.classList.remove("dragging");
  const chosen = Array.from((e as DragEvent).dataTransfer?.files ?? []);
  if (chosen.length) { uploadedFiles.push(...chosen); renderQueue(); setImage(chosen[chosen.length - 1]); }
});
function canvasPoint(event: PointerEvent): Pt {
  const r = sourceCanvas.getBoundingClientRect();
  return { x: (event.clientX - r.left) * sourceCanvas.width / r.width, y: (event.clientY - r.top) * sourceCanvas.height / r.height };
}
sourceCanvas.addEventListener("pointerdown", (event) => {
  const point = canvasPoint(event);
  dragStart = point;
  quadAtDragStart = [...quad.map(p => ({ ...p }))];
  angleAtDragStart = angle;
  if (activeTool === "crop") {
    const q = currentQuad();
    dragIndex = q.map(p => Math.hypot(p.x - point.x, p.y - point.y)).reduce((best, d, i, a) => d < a[best] ? i : best, 0);
    if (Math.hypot(q[dragIndex].x - point.x, q[dragIndex].y - point.y) > 36 * sourceCanvas.width / sourceCanvas.clientWidth) dragIndex = -1;
  } else if (activeTool === "move") dragIndex = -2;
  else if (activeTool === "rotate") dragIndex = -3;
  else dragIndex = -1;
  if (dragIndex !== -1) sourceCanvas.setPointerCapture(event.pointerId);
});
sourceCanvas.addEventListener("pointermove", (event) => {
  if (dragIndex === -1 || !dragStart || !quadAtDragStart) return;
  const p = canvasPoint(event);
  if (dragIndex === -2) {
    const dx = p.x - dragStart.x, dy = p.y - dragStart.y;
    const minX = Math.min(...quadAtDragStart.map(q => q.x)), maxX = Math.max(...quadAtDragStart.map(q => q.x));
    const minY = Math.min(...quadAtDragStart.map(q => q.y)), maxY = Math.max(...quadAtDragStart.map(q => q.y));
    const tx = Math.max(-minX, Math.min(sourceCanvas.width - 1 - maxX, dx));
    const ty = Math.max(-minY, Math.min(sourceCanvas.height - 1 - maxY, dy));
    quad = quadAtDragStart.map(q => ({ x: q.x + tx, y: q.y + ty }));
  } else if (dragIndex === -3) {
    angle = Math.max(-12, Math.min(12, angleAtDragStart + (p.x - dragStart.x) * 0.04));
    rotateSlider.value = String(angle);
    $("angle-value").textContent = `${angle.toFixed(1)}°`;
  } else {
    // Invert the fine rotation and quarter-turn mapping before changing the source corner.
    const q = quadForTurns(quad, turns);
    const center = q.reduce((acc, point) => ({ x: acc.x + point.x / 4, y: acc.y + point.y / 4 }), { x: 0, y: 0 });
    const rad = -angle * Math.PI / 180;
    const dx = p.x - center.x, dy = p.y - center.y;
    const unrotated = { x: center.x + dx * Math.cos(rad) - dy * Math.sin(rad), y: center.y + dx * Math.sin(rad) + dy * Math.cos(rad) };
    const originalIndex = (dragIndex - turns + 4) % 4;
    quad[originalIndex] = { x: Math.max(0, Math.min(sourceCanvas.width - 1, unrotated.x)), y: Math.max(0, Math.min(sourceCanvas.height - 1, unrotated.y)) };
  }
  drawSource();
});
sourceCanvas.addEventListener("pointerup", () => { dragIndex = -1; dragStart = null; quadAtDragStart = null; });
rotateSlider.addEventListener("input", () => { angle = Number(rotateSlider.value); $("angle-value").textContent = `${angle}°`; drawSource(); });
zoomSlider.addEventListener("input", () => { $("zoom-value").textContent = `${zoomSlider.value}%`; updateCrop(); });
$("fit-view").addEventListener("click", () => { zoomSlider.value = "100"; $("zoom-value").textContent = "100%"; updateCrop(); });
$("rotate-left").addEventListener("click", () => { turns = (turns + 3) % 4; drawSource(); });
$("rotate-right").addEventListener("click", () => { turns = (turns + 1) % 4; drawSource(); });
$("rotate-180").addEventListener("click", () => { turns = (turns + 2) % 4; drawSource(); });
$("reset-crop").addEventListener("click", () => {
  if (!basePixels) return;
  const autoQuad = detectCard(detectionCanvas());
  detectedAutomatically = autoQuad !== null;
  quad = autoQuad ?? [{x:8,y:8},{x:sourceCanvas.width-8,y:8},{x:sourceCanvas.width-8,y:sourceCanvas.height-8},{x:8,y:sourceCanvas.height-8}];
  turns = guessTurns(basePixels, quad); angle = 0; rotateSlider.value = "0";
  const badge = document.querySelector<HTMLElement>(".auto-badge");
  if (badge) badge.innerHTML = `<i></i> ${detectedAutomatically ? "تشخیص خودکار" : "تنظیم دستی کادر"}`;
  drawSource();
});
$("download-preview").addEventListener("click", () => cropCanvas.toBlob(blob => {
  if (!blob) return; const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "rectified-card.png"; a.click(); URL.revokeObjectURL(a.href);
}, "image/png"));
document.querySelectorAll<HTMLButtonElement>("[data-tool]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-tool]").forEach(el => el.classList.remove("selected")); button.classList.add("selected"); activeTool = button.dataset.tool ?? "crop";
}));
$("process").addEventListener("click", async () => {
  if (!sourceFile || !basePixels) return;
  message("در حال ذخیره کارت و اجرای برش فیلدها و OCR…");
  const blob = await new Promise<Blob | null>(resolve => cropCanvas.toBlob(resolve, "image/png"));
  if (!blob) { message("ساخت تصویر اصلاح‌شده ناموفق بود.", true); return; }
  const data = new FormData(); data.append("image", blob, "rectified-card.png"); data.append("source_name", sourceFile.name);
  const button = $("process") as HTMLButtonElement; button.disabled = true;
  try {
    const response = await fetch("/api/process", { method: "POST", body: data });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error ?? "پردازش ناموفق بود.");
    $("result-json").textContent = JSON.stringify(result.result, null, 2);
    $("download-json").setAttribute("href", result.download_url);
    $("results").classList.remove("hidden");
    message("پردازش تمام شد؛ JSON نهایی روی سرور ذخیره شد.");
  } catch (error) { message(error instanceof Error ? error.message : "خطای پردازش", true); }
  finally { button.disabled = false; }
});
