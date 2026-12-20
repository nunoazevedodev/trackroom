import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
// Jost (SIL OFL, Futura-style geometric sans), bundled with the app: works offline, no request to Google Fonts.
import "@fontsource-variable/jost";
import "./styles.css";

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
