import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { MissionFollower } from "./mission/MissionFollower";
import { AppShell } from "./shell/AppShell";
// After the shell, whose styles its form shares.
import { SessionGate } from "./session/SessionGate";
import "./styles/tokens.css";
import "./styles/base.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

createRoot(root).render(
  <StrictMode>
    <SessionGate>
      <MissionFollower>
        <AppShell />
      </MissionFollower>
    </SessionGate>
  </StrictMode>,
);
