"""L0 — 基础服务 (Foundation Services).

Global agent relationship registry. Single-process in-memory by default.
"""

from .registry import L0Registry, L0RegistryError

__all__ = ["L0Registry", "L0RegistryError"]
