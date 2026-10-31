import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { LIVE_ADDRESSES } from "./mission/missionAddresses";
import { MissionAddressesProvider } from "./mission/MissionAddressesProvider";
import { AppShell } from "./shell/AppShell";
import "./styles/tokens.css";
import "./styles/base.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

createRoot(root).render(
  <StrictMode>
    <MissionAddressesProvider addresses={LIVE_ADDRESSES}>
      <AppShell />
    </MissionAddressesProvider>
  </StrictMode>,
);
