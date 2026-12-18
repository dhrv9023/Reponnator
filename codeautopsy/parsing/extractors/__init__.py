"""
parsing/extractors — Repository Evidence Extraction Engine (Phase 2).

    ingested files -> facts.py (one syntax walk per source file)
                   -> registry.EXTRACTORS (routes, databases, HTTP, messaging, infrastructure, manifests)
                   -> engine.py (ids, relationships, usage ladder, scrubbing, metrics)
                   -> parsed/repository_evidence.json

Entry point: :func:`parsing.extractors.engine.extract_evidence`.  Contract: models.py.  Nothing here executes,
imports or installs anything from the analysed repository.
"""
