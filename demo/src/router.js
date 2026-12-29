// Keep all original #case= bookmarks at the same URL. Only mount one workflow.
function separate() {
  return new URLSearchParams(location.hash.slice(1)).has("case");
}
const rescan = separate();
const active = rescan ? "separate" : "same";
document.documentElement.dataset.workflow = active;
const template = document.getElementById(active);
document.title = rescan
  ? "ScanPair · Separate scans"
  : "ScanPair · Same scan · New reconstruction";
let ready;
if (globalThis.scanpairOffline) {
  const style = document.createElement("style");
  style.textContent = globalThis.scanpairStyles[active];
  document.head.append(style);
  ready = Promise.resolve();
} else {
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = rescan ? "style.css" : "transfer/studio.css";
  ready = new Promise((resolve, reject) => {
    css.onload = resolve;
    css.onerror = reject;
  });
  document.head.append(css);
}
window.addEventListener(
  "hashchange",
  (event) => {
    if (rescan !== separate()) {
      event.stopImmediatePropagation();
      location.reload();
    }
  },
  true,
);
try {
  await ready;
  document.body.replaceChildren(template.content.cloneNode(true));
  if (globalThis.scanpairOffline)
    await import(rescan ? "sp:app.js" : "sp:transfer/app.js");
  else await import(rescan ? "./app.js" : "./transfer/app.js");
} catch (error) {
  document.body.textContent =
    "Unable to start ScanPair. Reload the complete build. " + error.message;
  console.error(error);
}
