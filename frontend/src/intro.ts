// Desktop opening -> app hand-off. The app page continues the very same particle scene (same
// seeded particles, resumed at the same moment) on top of the library; then the dots let go one by
// one and drift away like dust while the interface rises into focus underneath.
export function playIntro() {
  const url = new URL(location.href);
  const t = Number(url.searchParams.get("intro"));
  if (!url.searchParams.has("intro")) return;
  url.searchParams.delete("intro");
  history.replaceState(null, "", url.pathname + url.search + url.hash);
  const t0 = performance.now();

  const ov = document.createElement("iframe");
  ov.className = "intro-ov";
  ov.setAttribute("aria-hidden", "true");
  ov.tabIndex = -1;
  // + time already spent loading this page, so the scene picks up where the splash left it
  ov.src = `/api/intro?t=${((isFinite(t) && t > 0 ? t : 6) + 0.15).toFixed(2)}`;
  document.body.appendChild(ov);
  document.documentElement.classList.add("intro-in");

  let started = false;
  const go = () => {
    if (started) return;
    started = true;
    ov.contentWindow?.postMessage("leave", "*");
    ov.classList.add("play");
    document.documentElement.classList.add("intro-play");
    setTimeout(() => {
      ov.remove();
      document.documentElement.classList.remove("intro-in", "intro-play");
    }, 2800);
  };
  ov.addEventListener("load", () => setTimeout(go, Math.max(150, 450 - (performance.now() - t0))));
  setTimeout(go, 2500); // safety: never keep the app hidden
}
