import { useCallback, useEffect, useState } from "react";
import { OrbCanvas } from "./orb/OrbCanvas";
import { Island } from "./island/Island";
import { useBackend } from "./bus/useBackend";
import type { OrbState } from "./orb/state";

export function App() {
  const { send, lastReply, state: backendState, connected } = useBackend();
  const [open, setOpen] = useState(false);
  const [orbState, setOrbState] = useState<OrbState>("idle");

  useEffect(() => {
    if (!connected) {
      setOrbState("error");
      return;
    }
    if (backendState?.emotional === "concerned") setOrbState("warning");
    else if (backendState?.emotional === "focused") setOrbState("thinking");
    else if (backendState?.emotional === "curious") setOrbState("listening");
    else if (backendState?.emotional === "satisfied") setOrbState("success");
    else setOrbState("idle");
  }, [backendState, connected]);

  const onOrbClick = useCallback(() => setOpen((o) => !o), []);

  return (
    <div style={{ width: "100vw", height: "100vh", position: "relative" }}>
      <OrbCanvas state={orbState} onClick={onOrbClick} />
      {open && (
        <Island
          onClose={() => setOpen(false)}
          onSend={send}
          lastReply={lastReply}
          backendState={backendState}
        />
      )}
    </div>
  );
}
