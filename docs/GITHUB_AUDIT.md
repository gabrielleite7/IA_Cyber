# VENOM AI — GitHub Open-Source Audit

Scope: inspected the design of each candidate and decided whether to
adopt the library, transplant the pattern as stdlib, or skip. No paid
APIs are added; NVIDIA Nemotron remains the sole LLM provider.

## Decision matrix

| Project | What it offers | Decision | Rationale |
| --- | --- | --- | --- |
| Letta (MemGPT) | Persistent agent state w/ core / archival memory blocks | **Transplant pattern** (`venom.identity`) | Need the shape; don't need their server. Zero deps. |
| Mem0 | Durable "lessons" extracted from experience, retrieval by similarity | **Transplant pattern** (`venom.experience`) | Their pipeline has an LLM step; ours is deterministic and evidence-gated. |
| Cognee | Knowledge pipelines w/ vector + graph | Pattern influence only | Supabase + pgvector already cover storage. Not worth the extra service. |
| Graphiti | Bitemporal knowledge graph | **Transplant pattern** (`venom.temporal_graph`) | Bitemporal model adopted directly. Stdlib only — we only need 1–2 hop retrieval. |
| LangGraph | Stateful graph orchestration | Not adopted | `venom.tasks.CognitiveOrchestrator` + `venom.frontier.orchestrator` already cover this with persistence. |
| DSPy | Programmatic prompt optimization | **Transplant pattern** (`venom.prompt_opt`) | Signature / Demo / Optimizer modeled; runner is injected so it works with Nemotron via our router. |
| OpenHands | Agent that uses a computer | Pattern influence only | We already have `venom.control` + Permission Broker and `venom.desktop`. |
| Pipecat | Real-time pipelines for voice | Not adopted here | The Voice Spine already handles the real-time piece; backends remain Kali-side. |

## Licensing

All inspected projects use permissive licenses (Apache-2.0 / MIT).
Since we transplant patterns, not code, we add no copyleft or
attribution burden beyond the usual references in each module's
docstring.

## What was NOT done, and why

- **Did not add** `letta`, `mem0`, `graphiti-core`, `dspy-ai`, or
  `langgraph` as dependencies — Gabriel's explicit constraint is zero
  new paid APIs and minimal deps. The deterministic stdlib versions
  keep tests headless (no network, no model needed).
- **Did not replace** existing systems that already work (VCOS,
  5-layer memory, frontier reasoning, voice spine). The new modules
  compose with them; they do not supersede them.
