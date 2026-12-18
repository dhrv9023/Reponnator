"""
parsing/extractors/registry.py — which extractors run.

To add one: subclass ``Extractor`` (base.py), give it a ``name``, a ``version``, a ``coverage`` table, and
append the class here.  The order only affects the order of timings in the report: extractors do not
see each other's findings (cross-category links are built afterwards, in engine.py).
"""

from __future__ import annotations

from parsing.extractors.base import Extractor
from parsing.extractors.databases import DatabaseExtractor
from parsing.extractors.http_clients import HttpClientExtractor
from parsing.extractors.infrastructure import InfrastructureExtractor
from parsing.extractors.manifests import ManifestExtractor
from parsing.extractors.messaging import MessagingExtractor
from parsing.extractors.routes import RouteExtractor

EXTRACTORS: list[type[Extractor]] = [
    RouteExtractor, DatabaseExtractor, HttpClientExtractor, MessagingExtractor, InfrastructureExtractor, ManifestExtractor,
]
