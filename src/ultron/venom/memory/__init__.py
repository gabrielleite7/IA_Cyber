"""VENOM persistent memory layer.

Backed by Supabase (PostgREST over HTTPS) using only the Python standard
library, so this module imports and runs without the heavy backend stack.

If Supabase is not configured (no URL/key in the environment) the store
degrades to a no-op: every write returns ``None`` and every read returns an
empty list, and :attr:`SupabaseMemory.enabled` is ``False``. Callers must
treat memory as best-effort and never block a user interaction on it.
"""

from __future__ import annotations

from .supabase_memory import MemoryConfig, SupabaseMemory, load_memory
from .layers import Layer, MemoryManager, MemoryRecord

__all__ = [
    "MemoryConfig",
    "SupabaseMemory",
    "load_memory",
    "Layer",
    "MemoryManager",
    "MemoryRecord",
]
