-- VENOM temporal knowledge graph (Graphiti-inspired).
-- Bitemporal facts (valid-time + transaction-time) with provenance.
-- Compatible with the in-memory shape of src/ultron/venom/temporal_graph.py.

create schema if not exists venom;

create table if not exists venom.entities (
    entity_id text primary key,
    kind text not null check (kind in (
        'person', 'tool', 'cve', 'attack_technique',
        'host', 'domain', 'concept', 'file', 'command'
    )),
    label text not null,
    provenance jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_entities_kind_label on venom.entities (kind, label);

create table if not exists venom.facts (
    fact_id text primary key,
    subject_id text not null references venom.entities (entity_id) on delete cascade,
    predicate text not null,
    object_id text not null references venom.entities (entity_id) on delete cascade,
    valid_from timestamptz not null,
    valid_until timestamptz,                             -- null = still valid
    recorded_at timestamptz not null default now(),
    provenance jsonb not null default '{}'::jsonb,
    superseded_by text references venom.facts (fact_id) on delete set null,
    constraint chk_facts_validity check (valid_until is null or valid_until > valid_from)
);

create index if not exists idx_facts_subject on venom.facts (subject_id);
create index if not exists idx_facts_object on venom.facts (object_id);
create index if not exists idx_facts_predicate on venom.facts (predicate);
create index if not exists idx_facts_active on venom.facts (subject_id)
    where valid_until is null;

comment on table venom.entities is 'Nodes in the VENOM temporal knowledge graph';
comment on table venom.facts is 'Bitemporal edges: valid_from/valid_until + recorded_at';
