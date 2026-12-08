import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
// Space Grotesk (SIL OFL), bundled with the app: works offline, no request to Google Fonts.
import "@fontsource-variable/space-grotesk";
import "./styles.css";

const render = () =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );

// Load the font before the first paint so canvas text (timeline ruler) uses it too.
// It is a local file, so this takes milliseconds; render anyway if it fails.
Promise.all([document.fonts.load('400 12px "Space Grotesk Variable"'), document.fonts.load('600 12px "Space Grotesk Variable"')])
  .catch(() => undefined)
  .finally(render);
