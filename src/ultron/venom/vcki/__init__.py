"""VCKI — VENOM Cybersecurity Knowledge Intelligence.

Taxonomy, source registry, and the 14-stage knowledge acquisition pipeline.
Pure stdlib. Real backends (HTTP fetchers, embedding models) are injected via
Protocols so the module tests headless on any environment.
"""
from .taxonomy import (
    Domain,
    Topic,
    TopicNode,
    Relation,
    Taxonomy,
    build_default_taxonomy,
)
from .sources import (
    SourceTier,
    Source,
    SourceRegistry,
    build_default_registry,
)
from .pipeline import (
    Stage,
    RawDocument,
    PipelineDocument,
    Entity,
    EntityKind,
    RelationLink,
    PipelineResult,
    AcquisitionPipeline,
)

__all__ = [
    "Domain",
    "Topic",
    "TopicNode",
    "Relation",
    "Taxonomy",
    "build_default_taxonomy",
    "SourceTier",
    "Source",
    "SourceRegistry",
    "build_default_registry",
    "Stage",
    "RawDocument",
    "PipelineDocument",
    "Entity",
    "EntityKind",
    "RelationLink",
    "PipelineResult",
    "AcquisitionPipeline",
]
