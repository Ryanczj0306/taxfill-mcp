import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "@/app";
import { helpWebKit } from "@/lib/webkit";
import { openSession, reloadOnNewToken } from "@/lib/session";
import { applyTheme, readTheme } from "@/lib/theme";
import "@/styles.css";

applyTheme(readTheme());
const opening = openSession();
reloadOnNewToken();
helpWebKit();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App opening={opening} />
  </StrictMode>,
);
