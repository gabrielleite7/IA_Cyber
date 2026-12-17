import { useEffect, useRef, useState } from "react";
import type { BackendState } from "../bus/useBackend";

export function Island({
  onClose,
  onSend,
  lastReply,
  backendState,
}: {
  onClose: () => void;
  onSend: (text: string) => void;
  lastReply: string;
  backendState: BackendState | null;
}) {
  const [tab, setTab] = useState<"chat" | "memory" | "tasks" | "automation" | "health">("chat");
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement | null>(null);
  const [history, setHistory] = useState<{ role: "you" | "venom"; text: string }[]>([]);

  useEffect(() => {
    if (lastReply) setHistory((h) => [...h, { role: "venom", text: lastReply }]);
  }, [lastReply]);

  useEffect(() => {
    log.current?.scrollTo(0, log.current.scrollHeight);
  }, [history.length]);

  function submit() {
    if (!text.trim()) return;
    setHistory((h) => [...h, { role: "you", text }]);
    onSend(text);
    setText("");
  }

  return (
    <div
      style={{
        position: "absolute",
        right: 24,
        bottom: 220,
        width: 420,
        maxHeight: 560,
        background: "rgba(8, 12, 24, 0.86)",
        backdropFilter: "blur(14px)",
        borderRadius: 18,
        border: "1px solid rgba(94, 160, 255, 0.28)",
        boxShadow: "0 24px 48px rgba(0, 0, 0, 0.5)",
        display: "flex",
        flexDirection: "column",
        pointerEvents: "auto",
      }}
    >
      <Header onClose={onClose} tab={tab} setTab={setTab} />
      <div style={{ flex: 1, overflow: "hidden" }}>
        {tab === "chat" && (
          <Chat log={log} history={history} text={text} setText={setText} submit={submit} />
        )}
        {tab === "memory" && <MemoryPanel />}
        {tab === "tasks" && <TasksPanel />}
        {tab === "automation" && <AutomationPanel />}
        {tab === "health" && <HealthPanel state={backendState} />}
      </div>
    </div>
  );
}

function Header({
  onClose,
  tab,
  setTab,
}: {
  onClose: () => void;
  tab: string;
  setTab: (t: any) => void;
}) {
  const tabs: { k: any; label: string }[] = [
    { k: "chat", label: "Conversa" },
    { k: "memory", label: "Memória" },
    { k: "tasks", label: "Tarefas" },
    { k: "automation", label: "Automação" },
    { k: "health", label: "Sistema" },
  ];
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        padding: "10px 14px",
        gap: 10,
        borderBottom: "1px solid rgba(94, 160, 255, 0.18)",
      }}
    >
      <strong style={{ fontSize: 13, letterSpacing: 1 }}>VENOM AI</strong>
      <div style={{ flex: 1, display: "flex", gap: 6 }}>
        {tabs.map((t) => (
          <button
            key={t.k}
            onClick={() => setTab(t.k)}
            style={{
              background: tab === t.k ? "rgba(94, 160, 255, 0.22)" : "transparent",
              color: "#e8f1ff",
              border: "1px solid rgba(94, 160, 255, 0.28)",
              borderRadius: 8,
              padding: "4px 8px",
              fontSize: 12,
              cursor: "pointer",
            }}
          >
            {t.label}
          </button>
        ))}
      </div>
      <button
        onClick={onClose}
        style={{
          background: "transparent",
          color: "#e8f1ff",
          border: "none",
          cursor: "pointer",
          fontSize: 16,
        }}
      >
        ×
      </button>
    </div>
  );
}

function Chat(props: {
  log: React.MutableRefObject<HTMLDivElement | null>;
  history: { role: "you" | "venom"; text: string }[];
  text: string;
  setText: (s: string) => void;
  submit: () => void;
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", height: 420 }}>
      <div
        ref={props.log}
        style={{ flex: 1, overflowY: "auto", padding: 12, fontSize: 13, lineHeight: 1.45 }}
      >
        {props.history.map((h, i) => (
          <div key={i} style={{ margin: "6px 0" }}>
            <span style={{ color: h.role === "you" ? "#9ec8ff" : "#8fffd1" }}>
              {h.role === "you" ? "você" : "venom"}
            </span>
            : {h.text}
          </div>
        ))}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          props.submit();
        }}
        style={{ display: "flex", padding: 10, gap: 8 }}
      >
        <input
          value={props.text}
          onChange={(e) => props.setText(e.target.value)}
          placeholder="Fale com o VENOM..."
          style={{
            flex: 1,
            background: "rgba(14, 22, 44, 0.6)",
            color: "#e8f1ff",
            border: "1px solid rgba(94, 160, 255, 0.28)",
            borderRadius: 8,
            padding: "6px 10px",
            fontSize: 13,
            outline: "none",
          }}
        />
        <button
          type="submit"
          style={{
            background: "rgba(94, 160, 255, 0.22)",
            color: "#e8f1ff",
            border: "1px solid rgba(94, 160, 255, 0.32)",
            borderRadius: 8,
            padding: "6px 12px",
            cursor: "pointer",
            fontSize: 13,
          }}
        >
          enviar
        </button>
      </form>
    </div>
  );
}

function MemoryPanel() {
  return (
    <Placeholder title="Memória">
      Episódica, semântica, procedural, perfil e working memory — persistem localmente em
      SQLite e sincronizam com Supabase quando configurado.
    </Placeholder>
  );
}

function TasksPanel() {
  return (
    <Placeholder title="Tarefas">
      Tarefas longas rodam com checkpoints e podem ser canceladas a qualquer momento.
    </Placeholder>
  );
}

function AutomationPanel() {
  return (
    <Placeholder title="Automação">
      Automações passam pelo Windows Execution Broker. Ações sensíveis exigem sua autorização
      explícita.
    </Placeholder>
  );
}

function HealthPanel({ state }: { state: BackendState | null }) {
  return (
    <div style={{ padding: 14, fontSize: 13, lineHeight: 1.5 }}>
      <h4 style={{ margin: "0 0 6px" }}>Sistema</h4>
      {!state && <p>Conectando…</p>}
      {state && (
        <ul style={{ paddingLeft: 18, margin: 0 }}>
          <li>CPU: {state.health?.cpu?.toFixed(1) ?? "—"}%</li>
          <li>
            RAM: {Math.round(state.health?.ram_used_mb ?? 0)} /{" "}
            {Math.round(state.health?.ram_total_mb ?? 0)} MB
          </li>
          <li>Disco livre: {state.health?.disk_free_gb?.toFixed(1) ?? "—"} GB</li>
          <li>
            GPU: {state.health?.gpu?.name ?? "não detectada"}
            {state.health?.gpu && ` · ${state.health?.gpu?.util_percent}%`}
          </li>
          <li>Janela ativa: {state.active_window?.process ?? "—"}</li>
        </ul>
      )}
    </div>
  );
}

function Placeholder({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div style={{ padding: 14, fontSize: 13, lineHeight: 1.5 }}>
      <h4 style={{ margin: "0 0 6px" }}>{title}</h4>
      <p style={{ margin: 0, opacity: 0.85 }}>{children}</p>
    </div>
  );
}
