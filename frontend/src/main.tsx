import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
// Jost (SIL OFL, Futura-style geometric sans), bundled with the app: works offline, no request to Google Fonts.
import "@fontsource-variable/jost";
import "./styles.css";
import { playIntro } from "./intro";

playIntro();

const render = () =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );

// Load the font before the first paint so canvas text (timeline ruler) uses it too.
// It is a local file, so this takes milliseconds; render anyway if it fails.
Promise.all([document.fonts.load('400 12px "Jost Variable"'), document.fonts.load('800 12px "Jost Variable"')])
  .catch(() => undefined)
  .finally(render);

// Desktop app: F11 switches between full screen and a normal window.
window.addEventListener("keydown", (e) => {
  if (e.key !== "F11") return;
  const api = (window as unknown as { pywebview?: { api?: { toggle_fullscreen?: () => void } } }).pywebview?.api;
  if (api?.toggle_fullscreen) {
    e.preventDefault();
    api.toggle_fullscreen();
  } else if (window.parent !== window) {
    // running inside the desktop opening screen's frame: ask it to toggle
    e.preventDefault();
    window.parent.postMessage("trackroom:toggle_fullscreen", "*");
  }
});
