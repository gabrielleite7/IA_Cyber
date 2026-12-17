-- VENOM AI — knowledge base schema (Phase 6 / autonomous learning).
-- Apply with the Supabase SQL editor, the Supabase CLI
--   (supabase db push), or the Supabase MCP apply_migration tool.
--
-- Tables:
--   * venom_knowledge         — one row per ingested KnowledgeItem.
--   * venom_knowledge_embed   — optional pgvector sidecar for semantic recall.
--
-- Design notes
-- ------------
-- * The dedup anchor is the SHA-256 digest computed by
--   ``ultron.venom.kali.knowledge.KnowledgeItem.digest`` (64 hex chars).
--   The DB enforces it as UNIQUE so a duplicate ingest coming from a second
--   writer is still rejected even if the Python layer is bypassed.
-- * Embeddings live in a separate table so the base layer stays usable
--   without the ``pgvector`` extension (useful for installs that don't want
--   it). Enabling vector is a one-liner further down.
-- * RLS: service-role only, mirroring 0001_venom_memory.sql.

create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------------------
-- Knowledge items (provenance-aware).
-- ---------------------------------------------------------------------------
create table if not exists public.venom_knowledge (
    id            uuid primary key default gen_random_uuid(),
    digest        char(64) not null,          -- sha256 hex (unique anchor)
    source        text not null,              -- "NVD" | "GHSA" | "CISA" | ...
    subject       text not null default '',
    title         text not null,
    content       text not null default '',
    url           text not null default '',
    cve_id        text not null default '',
    attack_id     text not null default '',
    published_at  timestamptz,
    retrieved_at  timestamptz not null default now(),
    reliability   text not null default 'unknown',  -- Reliability enum value
    tags          text[] not null default '{}'
);

create unique index if not exists venom_knowledge_digest_uq
    on public.venom_knowledge (digest);

create index if not exists venom_knowledge_cve_idx
    on public.venom_knowledge (cve_id)
    where cve_id <> '';

create index if not exists venom_knowledge_source_idx
    on public.venom_knowledge (source);

create index if not exists venom_knowledge_retrieved_idx
    on public.venom_knowledge (retrieved_at desc);

-- Full-text search index for the baseline textual recall (semantic recall
-- uses the embeddings table below). Portuguese config keeps VENOM's pt-BR
-- notes usable here too; English-only feeds still index correctly.
create index if not exists venom_knowledge_fts_idx
    on public.venom_knowledge using gin (
        to_tsvector('portuguese', coalesce(title, '') || ' ' || coalesce(content, ''))
    );

alter table public.venom_knowledge enable row level security;

-- Service-role only; no anon policy (mirrors 0001_venom_memory.sql).
-- A client using the service-role key bypasses RLS, which is what the
-- stdlib SupabaseMemory already assumes.

-- ---------------------------------------------------------------------------
-- Optional semantic recall via pgvector.
--
-- Uncomment the two statements below once you have run
--   create extension if not exists "vector";
-- on the project (the migration refuses to assume the extension is present
-- so that installs without it still succeed).
-- ---------------------------------------------------------------------------
-- create table if not exists public.venom_knowledge_embed (
--     knowledge_id uuid primary key references public.venom_knowledge (id) on delete cascade,
--     model        text not null default 'unknown',
--     embedding    vector(768),
--     indexed_at   timestamptz not null default now()
-- );
-- create index if not exists venom_knowledge_embed_ivf
--     on public.venom_knowledge_embed using ivfflat (embedding vector_cosine_ops)
--     with (lists = 100);
