import { useCallback, useEffect, useRef, useState } from "react";

export type BackendState = {
  emotional?: "concerned" | "focused" | "curious" | "satisfied" | "analytical";
  active_window?: { process?: string; title?: string; profile?: string } | null;
  health?: {
    cpu?: number;
    ram_used_mb?: number;
    ram_total_mb?: number;
    disk_free_gb?: number;
    gpu?: { name?: string; util_percent?: number } | null;
  };
};

type ChatReply = { text: string; state?: BackendState };

/**
 * useBackend — cliente mínimo do backend local VENOM (Python FastAPI).
 *
 * Em DEV faz HTTP para http://127.0.0.1:8787/venom/chat. Em produção o
 * backend roda como serviço filho spawnado pelo Tauri no mesmo processo
 * (sidecar). O endereço real é lido do env TAURI_BACKEND_URL ou
 * VITE_BACKEND_URL, senão cai no default.
 */
export function useBackend() {
  const url =
    (import.meta.env?.VITE_BACKEND_URL as string) ??
    "http://127.0.0.1:8787";

  const [connected, setConnected] = useState(false);
  const [lastReply, setLastReply] = useState("");
  const [state, setState] = useState<BackendState | null>(null);
  const sessionId = useRef<string>(crypto.randomUUID());

  useEffect(() => {
    let cancelled = false;
    async function ping() {
      try {
        const r = await fetch(`${url}/venom/health`, { method: "GET" });
        if (!cancelled) setConnected(r.ok);
      } catch {
        if (!cancelled) setConnected(false);
      }
    }
    ping();
    const t = setInterval(ping, 8000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [url]);

  const send = useCallback(
    async (text: string) => {
      try {
        const r = await fetch(`${url}/venom/chat`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ session_id: sessionId.current, text }),
        });
        if (!r.ok) throw new Error(String(r.status));
        const data = (await r.json()) as ChatReply;
        setLastReply(data.text ?? "");
        if (data.state) setState(data.state);
      } catch (err) {
        setLastReply(
          "Não consegui falar com o backend local. Verifique se o serviço do VENOM está em execução."
        );
      }
    },
    [url]
  );

  return { send, lastReply, state, connected };
}
