// Desktop opening -> app hand-off. The splash ends on the particle symbol over the particle waves;
// the app page opens with that same scene on top (the splash resumed at its final frame, live)
// and dissolves into the library: the particle scene fades and blurs away while the interface
// settles in (slight zoom/blur -> sharp, panels rising one after another).
export function playIntro() {
  const url = new URL(location.href);
  if (url.searchParams.get("intro") !== "1") return;
  url.searchParams.delete("intro");
  history.replaceState(null, "", url.pathname + url.search + url.hash);

  const ov = document.createElement("iframe");
  ov.className = "intro-ov";
  ov.setAttribute("aria-hidden", "true");
  ov.tabIndex = -1;
  ov.src = "/api/intro";
  document.body.appendChild(ov);
  document.documentElement.classList.add("intro-in");

  let started = false;
  const go = () => {
    if (started) return;
    started = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      ov.classList.add("play");
      document.documentElement.classList.add("intro-play");
      setTimeout(() => {
        ov.remove();
        document.documentElement.classList.remove("intro-in", "intro-play");
      }, 2300);
    }));
  };
  // hold the particle scene a moment once it is up, then dissolve
  ov.addEventListener("load", () => setTimeout(go, 500));
  setTimeout(go, 2500); // safety: never keep the app hidden
}
