// Desktop opening -> app hand-off, without a visible seam. The window switches from the opening
// screen to the app; this runs before the app's first render and draws the very same particle
// scene in this page (same seeded particles, resumed at the same moment, caption already shown),
// so the first frame matches the last one of the opening. Then the dots let go like dust and the
// scene fades while the library rises into focus underneath.
export function playIntro() {
  const url = new URL(location.href);
  if (!url.searchParams.has("intro")) return;
  const t = Number(url.searchParams.get("intro"));
  url.searchParams.delete("intro");
  history.replaceState(null, "", url.pathname + url.search + url.hash);

  let html = "";
  try {
    // synchronous on purpose (local server, a few ms): the scene must be in the very first paint
    const xhr = new XMLHttpRequest();
    xhr.open("GET", `/api/intro?t=${(isFinite(t) && t > 0 ? t : 7).toFixed(2)}`, false);
    xhr.send();
    if (xhr.status === 200) html = xhr.responseText;
  } catch { /* no intro, just open */ }
  if (!html) return;

  const doc = new DOMParser().parseFromString(html, "text/html");
  const host = document.createElement("div");
  host.className = "intro-host";
  doc.head.querySelectorAll("style").forEach((s) => host.appendChild(s));
  const stage = doc.getElementById("stage");
  if (!stage) return;
  host.appendChild(stage);
  document.body.appendChild(host);
  document.documentElement.classList.add("intro-in");
  // run the scene's scripts here (the sound script stays silent on resume)
  const rnd = Math.random; // the scene seeds Math.random for identical particles: restore it after
  doc.querySelectorAll("script").forEach((s) => {
    try { new Function(s.textContent || "")(); } catch { /* ignore */ }
  });
  Math.random = rnd;
  // caption is already on screen in the opening's last frame: show it without its entrance
  const cap = document.getElementById("caption");
  if (cap) { cap.querySelectorAll<HTMLElement>("*").forEach((el) => (el.style.transition = "none")); }

  const tr = (window as unknown as { TR?: { reveal?: () => void } }).TR;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    setTimeout(() => {
      tr?.reveal?.();
      document.documentElement.classList.add("intro-play");
      setTimeout(() => {
        host.remove();
        document.documentElement.classList.remove("intro-in", "intro-play");
      }, 3600);
    }, 250);
  }));
}
