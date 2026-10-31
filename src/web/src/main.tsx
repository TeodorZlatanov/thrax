import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { MissionFollower } from "./mission/MissionFollower";
import { AppShell } from "./shell/AppShell";
import "./styles/tokens.css";
import "./styles/base.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

createRoot(root).render(
  <StrictMode>
    <MissionFollower>
      <AppShell />
    </MissionFollower>
  </StrictMode>,
);
