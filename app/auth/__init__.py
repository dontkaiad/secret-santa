"""Auth adapter loading."""
from __future__ import annotations

import importlib

from app.auth.base import AuthAdapter, Participant
from app.config import Settings

__all__ = ["AuthAdapter", "Participant", "load_adapter"]


def load_adapter(settings: Settings) -> AuthAdapter:
    """Build the adapter named by AUTH_ADAPTER: "heylark", "dev" or "module.path:Class"."""
    name = settings.auth_adapter
    if name == "heylark":
        from app.auth.heylark import HeylarkAdapter
        return HeylarkAdapter(settings)
    if name == "dev":
        from app.auth.dev import DevAdapter
        return DevAdapter(settings)
    module_path, sep, class_name = name.partition(":")
    if not sep or not module_path or not class_name:
        raise RuntimeError("AUTH_ADAPTER must be 'heylark', 'dev' or 'module.path:Class'")
    cls = getattr(importlib.import_module(module_path), class_name)
    return cls(settings)
