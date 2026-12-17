-- VENOM AI — persistent memory schema
-- Apply with the Supabase SQL editor, the Supabase CLI
--   (supabase db push), or the Supabase MCP apply_migration tool.
--
-- Tables: sessions, messages, findings, command audit.
-- All timestamps are stored in UTC (timestamptz).

create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------------------
-- Sessions: one row per VENOM engagement / conversation.
-- ---------------------------------------------------------------------------
create table if not exists public.venom_sessions (
    id          uuid primary key default gen_random_uuid(),
    title       text not null default 'Sessao VENOM',
    operator    text not null default '',
    scope       text not null default '',          -- authorized target / escopo
    started_at  timestamptz not null default now(),
    ended_at    timestamptz
);

-- ---------------------------------------------------------------------------
-- Messages: chat turns routed to VENOM agents.
-- ---------------------------------------------------------------------------
create table if not exists public.venom_messages (
    id          uuid primary key default gen_random_uuid(),
    session_id  uuid references public.venom_sessions(id) on delete cascade,
    role        text not null,                      -- user | assistant | system
    agent       text not null default '',           -- pentest | blue_team | ...
    content     text not null default '',
    created_at  timestamptz not null default now()
);
create index if not exists venom_messages_session_idx
    on public.venom_messages (session_id, created_at);

-- ---------------------------------------------------------------------------
-- Findings: verified facts vs hypotheses (verified flag).
-- ---------------------------------------------------------------------------
create table if not exists public.venom_findings (
    id           uuid primary key default gen_random_uuid(),
    session_id   uuid references public.venom_sessions(id) on delete cascade,
    title        text not null,
    severity     text not null default 'Informativa',
    verified     boolean not null default false,
    description  text not null default '',
    evidence     text not null default '',
    created_at   timestamptz not null default now()
);
create index if not exists venom_findings_session_idx
    on public.venom_findings (session_id, created_at);

-- ---------------------------------------------------------------------------
-- Command audit: mirror of the local JSONL broker audit log.
-- ---------------------------------------------------------------------------
create table if not exists public.venom_commands (
    id           uuid primary key default gen_random_uuid(),
    session_id   uuid references public.venom_sessions(id) on delete cascade,
    command      text not null default '',          -- stored already redacted
    risk         text not null default '',
    event        text not null default '',          -- exec_start | exec_done | rejected | ...
    exit_code    integer,
    created_at   timestamptz not null default now()
);
create index if not exists venom_commands_session_idx
    on public.venom_commands (session_id, created_at);

-- ---------------------------------------------------------------------------
-- Row Level Security.
--
-- VENOM runs on the operator's own Kali box and talks to Supabase with the
-- service-role key, which bypasses RLS. We still enable RLS so that the anon
-- key (if ever exposed client-side) has no access by default. Add policies
-- scoped to auth.uid() here if you later add multi-user auth.
-- ---------------------------------------------------------------------------
alter table public.venom_sessions enable row level security;
alter table public.venom_messages enable row level security;
alter table public.venom_findings enable row level security;
alter table public.venom_commands enable row level security;
