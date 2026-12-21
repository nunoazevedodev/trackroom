// Desktop opening -> app hand-off. The splash ends on the logo + name over black; the app page
// opens with that same frame on top and dissolves into the library: the symbol grows softly and
// fades, the black lifts, and the interface settles in (slight zoom/blur -> sharp, panels rising).
export function playIntro() {
  const url = new URL(location.href);
  if (url.searchParams.get("intro") !== "1") return;
  url.searchParams.delete("intro");
  history.replaceState(null, "", url.pathname + url.search + url.hash);

  // same geometry as the splash (backend/app/splash.html resize())
  const W = innerWidth, H = innerHeight;
  const size = Math.max(96, Math.min(190, Math.min(W, H) * 0.2));
  const cy = H * 0.44;

  const ov = document.createElement("div");
  ov.className = "intro-ov";
  ov.innerHTML = `
    <img class="intro-logo" src="/favicon.svg" alt="" style="width:${size}px;height:${size}px;top:${cy - size / 2}px;left:${W / 2 - size / 2}px">
    <div class="intro-name brand-name" style="top:${cy + size * 0.62}px;font-size:${Math.round(size * 0.24)}px">trackroom<span class="reg">®</span></div>`;
  document.body.appendChild(ov);
  document.documentElement.classList.add("intro-in");

  // wait for the app's first paint, then play
  const go = () => requestAnimationFrame(() => requestAnimationFrame(() => {
    ov.classList.add("play");
    document.documentElement.classList.add("intro-play");
    setTimeout(() => {
      ov.remove();
      document.documentElement.classList.remove("intro-in", "intro-play");
    }, 1900);
  }));
  setTimeout(go, 350);
}
