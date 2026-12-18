-- VENOM experience engine (Mem0-inspired).
-- Durable "lessons" derived from task experiences. Compatible with the
-- in-memory shape of src/ultron/venom/experience.py.

create schema if not exists venom;

create table if not exists venom.lessons (
    lid text primary key,                               -- hash of context+strategy
    kind text not null check (kind in ('worked', 'failed', 'mixed', 'outdated')),
    text text not null,
    context_pattern jsonb not null default '{}'::jsonb,
    confidence real not null check (confidence >= 0.0 and confidence <= 1.0),
    evidence jsonb not null default '[]'::jsonb,
    scope text not null check (scope in ('this_only', 'similar', 'general')),
    source_task_id text not null,
    superseded_by text references venom.lessons (lid) on delete set null,
    created_at timestamptz not null default now(),
    revised_at timestamptz,
    uses integer not null default 0 check (uses >= 0)
);

create index if not exists idx_lessons_kind on venom.lessons (kind) where superseded_by is null;
create index if not exists idx_lessons_scope on venom.lessons (scope) where superseded_by is null;
create index if not exists idx_lessons_pattern on venom.lessons using gin (context_pattern);

-- Experiences: raw material kept for audit; lessons derive from these.
create table if not exists venom.experiences (
    task_id text primary key,
    objective text not null,
    context jsonb not null default '{}'::jsonb,
    strategy text not null,
    actions jsonb not null default '[]'::jsonb,
    results jsonb not null default '[]'::jsonb,
    errors jsonb not null default '[]'::jsonb,
    outcome text not null check (outcome in ('ok', 'failed', 'cancelled')),
    user_feedback text,
    at timestamptz not null default now()
);

create index if not exists idx_experiences_at on venom.experiences (at desc);
create index if not exists idx_experiences_context on venom.experiences using gin (context);

comment on table venom.lessons is 'Derived lessons from task experiences; never deleted — superseded';
comment on table venom.experiences is 'Raw task experiences kept for audit';
