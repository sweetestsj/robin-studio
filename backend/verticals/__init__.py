"""Pluggable Robin Studio verticals (로빈네컷, 카드뉴스, 시네마틱)."""
from .base import (
    DEFAULT_MEDIA_TYPES,
    VerticalContext,
    VerticalHandler,
    VerticalId,
    VerticalOutput,
    VerticalRegistry,
    build_default_registry,
)

__all__ = [
    "DEFAULT_MEDIA_TYPES",
    "VerticalContext",
    "VerticalHandler",
    "VerticalId",
    "VerticalOutput",
    "VerticalRegistry",
    "build_default_registry",
]
