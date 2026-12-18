"""
architecture/deployment_view.py — what Docker, Compose, Kubernetes and CI files configure.

Two layers that are never mixed: ``runtime`` (images, services, workloads, networks, volumes) and ``automation`` (CI workflows and
jobs).  Each configuration file or workflow is a frame.  Everything here is configuration: the repository cannot show
whether any of it has ever been started.
"""

from __future__ import annotations

from typing import Any, Optional

from architecture import models as V
from architecture.support import Canvas, Index, base_meta, clean, component_node, plural
from blueprint.models import Infrastructure

STATEMENT = "Deployment configuration reconstructed from repository files. It is not evidence that anything is deployed or running."
LAYERS = ("runtime", "automation")

_KIND = {"compose_service": "Compose service", "compose_network": "Compose network", "compose_volume": "Compose volume", "container_build": "Docker build stage", "k8s_resource": "Kubernetes resource", "ci_workflow": "CI workflow", "ci_job": "CI job"}
_FRAME = {"compose_service": "Docker Compose", "compose_network": "Docker Compose", "compose_volume": "Docker Compose", "container_build": "Dockerfile", "k8s_resource": "Kubernetes"}
_FACTS = {
    "image": "Image", "images": "Images", "base_image": "Base image", "image_technology": "Technology of the image", "image_role": "Role of the image", "build_context": "Build context", "dockerfile": "Dockerfile", "stage_index": "Stage number",
    "stages_total": "Stages in the file", "ports": "Ports", "exposed_ports": "Exposed ports", "container_ports": "Container ports", "command": "Command", "entrypoint": "Entrypoint", "healthcheck": "Health check", "user": "User", "replicas": "Replicas",
    "service_type": "Service type", "namespace": "Namespace", "selector": "Selector", "rules": "Rules", "networks": "Networks", "volumes": "Volumes", "volume_claims": "Volume claims", "config_refs": "ConfigMaps", "secret_refs": "Secrets (names only)",
    "env_names": "Environment variables (names only)", "env_files": "Environment files", "build_args": "Build arguments (names only)", "schedule": "Schedule", "triggers": "Triggers", "branches": "Branches", "schedules": "Schedules",
    "runs_on": "Runs on", "purposes": "Purpose, from its steps", "uses": "Actions", "deploy_actions": "Deployment actions", "environment": "Target environment", "service_containers": "Service containers",
}


def _layer(i: Infrastructure) -> str:
    return "automation" if i.kind in ("ci_workflow", "ci_job") else "runtime"


def _text(v: Any) -> str:
    if isinstance(v, dict):
        return ", ".join(f"{k}: {_text(x)}" for k, x in v.items())
    return ", ".join(_text(x) for x in v) if isinstance(v, list) else str(v)


def _facts(i: Infrastructure) -> list[tuple[str, object]]:
    return [(label, _text(i.attributes[key])) for key, label in _FACTS.items() if i.attributes.get(key) not in (None, "", [], {}, False)]


def _sub(i: Infrastructure) -> str:
    a = i.attributes
    if i.kind == "compose_service":
        return a.get("image") or (f"build {a['build_context']}" if a.get("build_context") else "")
    if i.kind == "container_build":
        return f"FROM {a.get('from_stage') or a.get('base_image') or '?'}"
    if i.kind == "ci_job":
        return _text(a.get("purposes") or a.get("runs_on") or "")
    return _KIND[i.kind]


def build(ix: Index, layer: Optional[str] = None) -> V.View:
    """Build one layer.  ``layer=None`` picks ``runtime`` if it has content."""
    cv = Canvas(ix)
    meta = base_meta(ix, "deployment", "Deployment configuration", STATEMENT)
    items = [i for i in ix.bp.infrastructure if i.context == "application"]
    layers = [x for x in LAYERS if any(_layer(i) == x for i in items)]
    if layer not in LAYERS:
        layer = (layers or list(LAYERS))[0]
    shown = [i for i in items if _layer(i) == layer]
    if len(ix.bp.infrastructure) > len(items):
        cv.omitted.append(f"{plural(len(ix.bp.infrastructure) - len(items), 'configuration item')} in test or example directories not drawn.")
    if len(items) > len(shown):
        cv.omitted.append(f"{plural(len(items) - len(shown), 'item')} in the {next(x for x in LAYERS if x != layer)} layer.")
    if not items:
        meta.warnings.append("No Docker, Compose, Kubernetes or CI configuration was found in the analysed files.")

    category = "automation" if layer == "automation" else "infrastructure"
    for i in shown:
        frame = f"cfg:{i.file}"
        if frame not in cv.nodes:
            same = [x for x in shown if x.file == i.file]
            workflow = next((x for x in same if x.kind == "ci_workflow"), None)
            cv.node(frame, workflow.name if workflow else _FRAME.get(i.kind, "CI"), "CI workflow" if workflow else "configuration file", category, [e for x in same for e in x.evidence_ids], 0.95, is_group=True, sub=i.file, layer=layer, sources=[ix.link(i.file)], sources_total=1,
                    facts=[("File", i.file), *(_facts(workflow) if workflow else [])])
        if i.kind == "ci_workflow":
            continue                                            # it is the frame
        a = i.attributes
        cv.node(i.id, a.get("resource") or i.name, a.get("kind") or _KIND.get(i.kind, i.kind), category, i.evidence_ids, ix.bp.evidence[i.evidence_ids[0]].confidence, parent=frame, layer=layer, sub=str(_sub(i)),
                facts=[*_facts(i), ("Status", "configured; whether it runs is not known")], sources=[ix.evidence(e).source for e in i.evidence_ids], sources_total=len(i.evidence_ids), attributes={"infra_kind": i.kind, "final_stage": bool(a.get("is_final_stage"))})

    for type_ in ("depends_on", "built_from", "connects_to", "mounts", "configured_by"):
        for r in ix.by_type[type_]:
            if r.source.kind == "infrastructure" and r.source.id in cv.nodes:
                if r.target is None:
                    places = [x.source for x in (ix.evidence(i) for i in r.evidence_ids) if x.source]
                    cv.uncertainties.append(V.Uncertainty(kind="unresolved", title="Reference without a definition", detail=clean(f"{ix.infra[r.source.id].name} {r.explanation}", 400), node=r.source.id, sources=places, evidence_ids=r.evidence_ids))
                elif r.target.id in cv.nodes:
                    cv.relation(r.source.id, r.target.id, r)
            elif r.source.kind == "component" and r.target and r.target.id in cv.nodes:
                nid = f"src:{r.source.id}"
                if nid not in cv.nodes:
                    component_node(cv, ix.components[r.source.id], id=nid)
                cv.relation(nid, r.target.id, r)
    if layer == "runtime" and shown and not any(n.startswith("src:") for n in cv.nodes):
        cv.omitted.append("No configuration file was found to build a component of this repository, so code and configuration are not connected.")
    return cv.finish(meta, layers=layers, layer=layer)
