-- VENOM identity engine (Letta-inspired).
-- Persists the agent's own identity state so it survives restarts.
-- Compatible with the in-memory shape of src/ultron/venom/identity.py.

create schema if not exists venom;

-- --------------------------------------------------------------------
-- Identity: one row per agent (singleton for VENOM, UUID for future).
-- --------------------------------------------------------------------
create table if not exists venom.identity (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    pronouns text not null default 'they/them',
    language text not null default 'pt-BR',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_venom_identity_name on venom.identity (name);

-- --------------------------------------------------------------------
-- Traits: 8 default dimensions on [0,1], extensible.
-- --------------------------------------------------------------------
create table if not exists venom.identity_traits (
    identity_id uuid not null references venom.identity (id) on delete cascade,
    trait text not null,
    value real not null check (value >= 0.0 and value <= 1.0),
    updated_at timestamptz not null default now(),
    primary key (identity_id, trait)
);

-- --------------------------------------------------------------------
-- Memory blocks: editable, lockable, with a character budget.
-- --------------------------------------------------------------------
create table if not exists venom.identity_blocks (
    identity_id uuid not null references venom.identity (id) on delete cascade,
    key text not null,
    body text not null default '',
    locked boolean not null default false,
    char_budget integer not null default 2048 check (char_budget > 0),
    updated_at timestamptz not null default now(),
    primary key (identity_id, key)
);

-- --------------------------------------------------------------------
-- Objectives / principles / interaction history digest.
-- --------------------------------------------------------------------
create table if not exists venom.identity_objectives (
    identity_id uuid not null references venom.identity (id) on delete cascade,
    objective text not null,
    created_at timestamptz not null default now(),
    primary key (identity_id, objective)
);

create table if not exists venom.identity_principles (
    identity_id uuid not null references venom.identity (id) on delete cascade,
    principle text not null,
    created_at timestamptz not null default now(),
    primary key (identity_id, principle)
);

create table if not exists venom.identity_history (
    id bigserial primary key,
    identity_id uuid not null references venom.identity (id) on delete cascade,
    summary text not null,
    kind text not null default 'interaction',
    at timestamptz not null default now()
);

create index if not exists idx_identity_history_at on venom.identity_history (identity_id, at desc);

-- Keep the last 1024 digests; older ones trimmed by an app-side job.

comment on schema venom is 'VENOM agent persistence';
comment on table venom.identity is 'Agent identity record (singleton for VENOM)';
comment on table venom.identity_blocks is 'Editable memory blocks fed into the system prompt';
