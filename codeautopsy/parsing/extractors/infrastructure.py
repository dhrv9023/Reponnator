"""
parsing/extractors/infrastructure.py — what the repository CONFIGURES, never what is running.

Every finding has ``observation: "configured"``.  A Dockerfile is a build recipe, a Compose file a
local/multi-container description, a Kubernetes manifest a desired state, a workflow an automation
definition; none of them proves a deployment exists, and nothing here is executed.

Finding subtypes (category ``infrastructure``)
    Docker         ``container_build`` (one per stage)
    Compose        ``compose_service`` ``compose_volume`` ``compose_network``
    CI             ``ci_workflow`` ``ci_job``        (GitHub Actions, GitLab CI)
    Kubernetes     ``k8s_resource``

Secrets: environment entries are recorded by NAME; Kubernetes Secrets by name and number of keys; commands
pass through redaction.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import Optional

from parsing.extractors.base import Extractor, cover
from parsing.extractors.models import Finding
from parsing.extractors.redaction import is_secret_name, redact_text
from parsing.extractors.yaml_reader import Y, YamlError, load_all

# image repository (last path segment) -> (technology, role)
IMAGES = {
    "postgres": ("PostgreSQL", "database"), "postgis": ("PostgreSQL", "database"), "mysql": ("MySQL", "database"), "mariadb": ("MariaDB", "database"), "mongo": ("MongoDB", "database"),
    "redis": ("Redis", "cache"), "valkey": ("Valkey", "cache"), "memcached": ("Memcached", "cache"), "rabbitmq": ("RabbitMQ", "broker"), "kafka": ("Kafka", "broker"),
    "cp-kafka": ("Kafka", "broker"), "redpanda": ("Redpanda", "broker"), "nats": ("NATS", "broker"), "zookeeper": ("ZooKeeper", "coordination"), "cp-zookeeper": ("ZooKeeper", "coordination"),
    "elasticsearch": ("Elasticsearch", "search"), "opensearch": ("OpenSearch", "search"), "nginx": ("nginx", "proxy"), "traefik": ("Traefik", "proxy"), "caddy": ("Caddy", "proxy"),
    "haproxy": ("HAProxy", "proxy"), "minio": ("MinIO", "object_storage"), "prometheus": ("Prometheus", "monitoring"), "grafana": ("Grafana", "monitoring"),
    "chroma": ("ChromaDB", "database"), "qdrant": ("Qdrant", "database"), "neo4j": ("Neo4j", "database"), "cassandra": ("Cassandra", "database"), "clickhouse-server": ("ClickHouse", "database"),
    "mssql": ("SQL Server", "database"), "cockroach": ("CockroachDB", "database"), "keycloak": ("Keycloak", "auth"), "vault": ("Vault", "secrets"), "localstack": ("LocalStack", "cloud_emulator"),
}
_WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "ReplicaSet", "Pod"}
_K8S_KINDS = _WORKLOADS | {"Service", "ConfigMap", "Secret", "Ingress", "PersistentVolume", "PersistentVolumeClaim", "Namespace", "HorizontalPodAutoscaler", "NetworkPolicy", "ServiceAccount"}
_STEP = {"deploy": re.compile(r"\b(deploy|kubectl (apply|set|rollout)|helm (upgrade|install)|terraform apply|serverless deploy|vercel( |$)|fly(ctl)? deploy|gcloud run deploy|eb deploy|docker push|npm publish|twine upload|pypi-publish)\b", re.I),
         "test": re.compile(r"\b(pytest|unittest|tox|nox|jest|vitest|mocha|(npm|yarn|pnpm)( run)? test|go test|cargo test|mvn .*\b(test|verify)|gradlew? .*test|playwright test|cypress run)\b", re.I),
         "lint": re.compile(r"\b(eslint|ruff|flake8|black|mypy|pylint|prettier|golangci-lint|clippy|tsc --noEmit|(npm|yarn|pnpm) run lint)\b", re.I),
         "build": re.compile(r"\b(docker build|buildx|build-push-action|(npm|yarn|pnpm) run build|vite build|go build|cargo build|mvn .*package|gradlew? .*build|python -m build|make build)\b", re.I)}
_DEPLOY_ACTIONS = re.compile(r"(deploy|azure/webapps|amazon-ecs|setup-gcloud|pypi-publish|action-gh-release|vercel-action|netlify)", re.I)


def is_dockerfile(path: str) -> bool:
    n = PurePosixPath(path).name.lower()
    return n == "dockerfile" or n.startswith("dockerfile.") or n.endswith(".dockerfile") or n == "containerfile"


def is_compose(path: str) -> bool:
    return bool(re.fullmatch(r"(docker-)?compose([.\-][\w.\-]+)?\.ya?ml", PurePosixPath(path).name.lower()))


def is_workflow(path: str) -> bool:
    return bool(re.search(r"(^|/)\.github/workflows/[^/]+\.ya?ml$", path))


def is_gitlab_ci(path: str) -> bool:
    return PurePosixPath(path).name == ".gitlab-ci.yml"


def image_info(image: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """``(technology, role)`` of a well-known image; (None, None) for anything else."""
    if not image:
        return None, None
    return IMAGES.get(re.split(r"[:@]", image.split("/")[-1])[0].lower(), (None, None))


class InfrastructureExtractor(Extractor):
    name = "infrastructure"
    version = "1.0"
    coverage = [
        cover("Dockerfile", "Docker", ["multi-stage FROM ... AS", "EXPOSE", "ENV/ARG names", "CMD/ENTRYPOINT (shell and exec form)", "HEALTHCHECK", "USER", "COPY --from", "line continuations"], ["ONBUILD", "heredocs (first line only)", "ARG-substituted image names are kept as written"]),
        cover("YAML", "Docker Compose", ["services, image/build, ports, networks, volumes, depends_on (list and map)", "environment/env_file names", "YAML anchors and merge keys"], ["extends/include across files", "variable interpolation (kept as written)"]),
        cover("YAML", "GitHub Actions", ["triggers, jobs, needs, steps, uses, environment, reusable workflows", "step purpose by command pattern"], ["matrix expansion", "composite action contents", "${{ }} evaluation"]),
        cover("YAML", "GitLab CI", ["stages, jobs, needs, image"], ["include/extends/rules"]),
        cover("YAML", "Kubernetes", ["workloads, Services, Ingress, ConfigMap, Secret (name + key count), PV/PVC, HPA", "Service->workload by selector, Ingress->Service, workload->ConfigMap/Secret/PVC"], ["Helm templates", "Kustomize overlays", "custom resources"]),
        cover("HCL", "Terraform", [], ["not parsed: .tf files are not ingested"]),
    ]

    def extract(self) -> None:
        self._k8s: list[tuple[Finding, Y]] = []
        for path in self.ctx.inventory:
            if is_dockerfile(path):
                self._guard(path, self._dockerfile)
            elif path.endswith((".yml", ".yaml")):
                self._guard(path, self._yaml)
        self._k8s_links()

    def _guard(self, path: str, fn) -> None:
        """One malformed file produces a warning, not a lost extractor."""
        text = self.ctx.text(path)
        if text is None:
            return
        self.files_inspected.add(path)
        try:
            fn(path, text)
        except YamlError as exc:
            self.ctx.warn("helm_template_skipped" if "{{" in text and not is_workflow(path) else "malformed_config", path, str(exc))

    def _cfg(self, sub: str, name: str, tech: str, path: str, start: int, end: int, rule: str = "config_parsed", **attrs) -> Finding:
        return self.add(self.ctx.finding("infrastructure", sub, name, tech, path, start, max(start, end), "configured", rule, provenance="config", **attrs))

    # ------------------------------------------------------------------ Dockerfile
    def _dockerfile(self, path: str, text: str) -> None:
        ins: list[tuple[str, str, int, int]] = []
        buf, start = "", 0
        heredoc = None
        for no, raw in enumerate(text.splitlines(), 1):
            if heredoc:
                heredoc = None if raw.strip() == heredoc else heredoc
                continue
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            start = start or no
            buf += line.rstrip("\\").rstrip() + " "
            if line.endswith("\\"):
                continue
            m = re.match(r"([A-Za-z]+)\s+(.*)", buf.strip())
            if m:
                ins.append((m.group(1).upper(), m.group(2), start, no))
                h = re.search(r"<<-?['\"]?(\w+)['\"]?", m.group(2))
                heredoc = h.group(1) if h else None
            buf, start = "", 0
        if not any(i[0] == "FROM" for i in ins):
            self.ctx.warn("malformed_config", path, "no FROM instruction")
            return
        stages: list[dict] = []
        global_args = [a.split("=")[0] for op, a, _, _ in ins[:next(i for i, x in enumerate(ins) if x[0] == "FROM")] if op == "ARG"]
        for op, arg, s, e in ins:
            if op == "FROM":
                m = re.match(r"(?:--platform=\S+\s+)?(\S+)(?:\s+as\s+(\S+))?", arg, re.I)
                stages.append({"image": m.group(1), "name": m.group(2), "line": s, "end": e, "expose": [], "env": [], "args": [], "cmd": None, "entry": None, "health": None, "user": None, "copy": []})
                continue
            if not stages:
                continue
            st = stages[-1]
            st["end"] = e
            if op == "EXPOSE":
                st["expose"] += arg.split()
            elif op in ("ENV", "ARG"):
                names = re.findall(r"([A-Za-z_]\w*)=", re.sub(r"\"(\\.|[^\"])*\"|'[^']*'", "", arg)) if "=" in arg else arg.split()[:1]
                st["env" if op == "ENV" else "args"] += names
            elif op in ("CMD", "ENTRYPOINT"):
                st["cmd" if op == "CMD" else "entry"] = self._command(arg)
            elif op == "HEALTHCHECK":
                st["health"] = None if arg.upper() == "NONE" else self._command(re.sub(r"^.*?\bCMD\s+", "", arg))
            elif op == "USER":
                st["user"] = arg
            elif op == "COPY" and (m := re.search(r"--from=(\S+)", arg)):
                st["copy"].append(m.group(1))
        names = {s["name"]: i for i, s in enumerate(stages) if s["name"]}
        made = []
        for i, st in enumerate(stages):
            base = st["image"]
            tech, role = image_info(base)
            made.append(self._cfg("container_build", st["name"] or f"stage-{i}", "Docker", path, st["line"], st["end"], rule="config_text",
                                  base_image=None if base in names else base, from_stage=base if base in names else None, stage_index=i, is_final_stage=i == len(stages) - 1,
                                  stages_total=len(stages), exposed_ports=st["expose"], env_names=sorted(set(st["env"])), build_args=sorted({*st["args"], *(global_args if i == 0 else [])}),
                                  command=st["cmd"], entrypoint=st["entry"], healthcheck=st["health"], user=st["user"], image_technology=tech, image_role=role))
            for ref in {*st["copy"], *([base] if base in names else [])}:
                j = names.get(ref, int(ref) if ref.isdigit() and int(ref) < i else None)
                if j is not None and j < i:
                    self.link("built_from", made[i], made[j], made[i], rule="rel_config", stage=ref)

    @staticmethod
    def _command(arg: str) -> str:
        try:
            v = json.loads(arg)
            arg = " ".join(str(x) for x in v) if isinstance(v, list) else arg
        except ValueError:
            pass
        return redact_text(arg.strip())

    # ------------------------------------------------------------------ YAML dispatch
    def _yaml(self, path: str, text: str) -> None:
        docs = load_all(text)
        if is_workflow(path):
            for d in docs[:1]:
                self._workflow(path, d)
        elif is_gitlab_ci(path):
            for d in docs[:1]:
                self._gitlab(path, d)
        elif is_compose(path):
            for d in docs[:1]:
                self._compose(path, d)
        else:
            for d in docs:
                if d.text("apiVersion") and d.text("kind"):
                    self._k8s_doc(path, d)

    # ------------------------------------------------------------------ Compose
    def _compose(self, path: str, d: Y) -> None:
        services = d.get("services")
        if services is None or not isinstance(services.v, dict):
            self.ctx.warn("malformed_config", path, "compose file without a services mapping")
            return
        made: dict[str, Finding] = {}
        for name, s in services.items():
            image, build = s.text("image"), s.get("build")
            tech, role = image_info(image)
            vols = []
            for v in (s.get("volumes").seq() if s.get("volumes") else []):
                vols.append(v.v.split(":")[0] if isinstance(v.v, str) else v.text("source"))
            ports = [p.v if isinstance(p.v, str) else f"{p.text('published') or ''}:{p.text('target') or ''}" for p in (s.get("ports").seq() if s.get("ports") else [])]
            env = [x.split("=")[0].strip() for x in (s.get("environment").strings() if s.get("environment") else [])]
            cmd = s.get("command")
            made[name] = self._cfg(
                "compose_service", name, "Docker Compose", path, s.line, s.end, image=image, image_technology=tech, image_role=role,
                build_context=(build.v if isinstance(build.v, str) else build.text("context")) if build else None, dockerfile=build.text("dockerfile") if build else None,
                ports=ports, networks=s.get("networks").strings() if s.get("networks") else [], volumes=[v for v in vols if v], env_names=sorted(set(env)),
                env_files=[x for x in (s.get("env_file").strings() if s.get("env_file") else [])],
                command=redact_text(" ".join(cmd.strings())) if cmd and cmd.v else None, has_healthcheck=s.get("healthcheck") is not None, depends_on=sorted(s.get("depends_on").strings()) if s.get("depends_on") else [])
        for name, f in made.items():
            for dep in f.attributes["depends_on"]:
                t = made.get(dep)
                self.link("depends_on", f, t, f, rule="rel_config" if t else None, service=dep, target_role=t.attributes["image_role"] if t else None)
        for key, sub in (("volumes", "compose_volume"), ("networks", "compose_network")):
            for name, v in (d.get(key).items() if d.get(key) else ()):
                self._cfg(sub, name, "Docker Compose", path, v.line, v.end, external=v.text("external") == "true", used_by=sorted(n for n, f in made.items() if name in f.attributes[key]))

    # ------------------------------------------------------------------ CI
    def _workflow(self, path: str, d: Y) -> None:
        on, jobs = d.get("on"), d.get("jobs")
        if jobs is None or not isinstance(jobs.v, dict):
            self.ctx.warn("malformed_config", path, "workflow without jobs")
            return
        wf = self._cfg("ci_workflow", d.text("name") or PurePosixPath(path).stem, "GitHub Actions", path, d.line, d.end, triggers=sorted(on.strings()) if on else [],
                       branches=sorted({b for _, t in on.items() if t.get("branches") for b in t.get("branches").strings()}) if on else [],
                       schedules=[x.text("cron") for x in (on.get("schedule").seq() if on and on.get("schedule") else []) if x.text("cron")], jobs=list(jobs.v))
        made: dict[str, Finding] = {}
        for name, j in jobs.items():
            uses, purposes, deploy, secrets = [], set(), [], set(re.findall(r"secrets\.(\w+)", self._raw(path, j)))
            for st in (j.get("steps").seq() if j.get("steps") else []):
                u, run = st.text("uses"), st.text("run") or ""
                if u:
                    uses.append(u)
                    if _DEPLOY_ACTIONS.search(u):
                        deploy.append(u)
                purposes |= {k for k, rx in _STEP.items() if rx.search(f"{run}\n{u or ''}")}
            env = j.get("environment")
            made[name] = self._cfg("ci_job", name, "GitHub Actions", path, j.line, j.end, workflow=wf.name, runs_on=" ".join(j.get("runs-on").strings()) if j.get("runs-on") else None,
                                   needs=sorted(j.get("needs").strings()) if j.get("needs") else [], uses=uses, reusable_workflow=j.text("uses"),
                                   purposes=sorted(purposes | ({"deploy"} if deploy else set())), deploy_actions=deploy, environment=(env.v if isinstance(env.v, str) else env.text("name")) if env else None,
                                   secret_refs=sorted(secrets), service_containers={k: v.text("image") for k, v in (j.get("services").items() if j.get("services") else ())})
            self.link("has_job", wf, made[name], wf, rule="rel_config")
        self._needs(made)

    def _needs(self, made: dict[str, Finding]) -> None:
        for f in made.values():
            for n in f.attributes["needs"]:
                self.link("needs", f, made.get(n), f, rule="rel_config" if n in made else None, job=n)

    def _raw(self, path: str, y: Y) -> str:
        return "\n".join(self.ctx._lines.get(path, [])[y.line - 1:y.end])

    def _gitlab(self, path: str, d: Y) -> None:
        reserved = {"stages", "variables", "default", "include", "workflow", "image", "services", "cache", "before_script", "after_script", "pages:deploy"}
        jobs = {k: v for k, v in d.items() if k not in reserved and not k.startswith(".") and isinstance(v.v, dict) and (v.get("script") or v.get("trigger"))}
        self._cfg("ci_workflow", ".gitlab-ci.yml", "GitLab CI", path, d.line, d.end, triggers=[], stages=d.get("stages").strings() if d.get("stages") else [], jobs=list(jobs))
        made = {}
        for name, j in jobs.items():
            script = "\n".join(j.get("script").strings()) if j.get("script") else ""
            needs = [x.v if isinstance(x.v, str) else x.text("job") for x in (j.get("needs").seq() if j.get("needs") else [])]
            made[name] = self._cfg("ci_job", name, "GitLab CI", path, j.line, j.end, stage=j.text("stage"), needs=sorted(n for n in needs if n), image=j.text("image"),
                                   purposes=sorted(k for k, rx in _STEP.items() if rx.search(script)), environment=j.text("environment") or j.text("environment", "name"))
        self._needs(made)

    # ------------------------------------------------------------------ Kubernetes
    def _k8s_doc(self, path: str, d: Y) -> None:
        kind = d.text("kind")
        if kind == "List":
            for item in (d.get("items").seq() if d.get("items") else []):
                self._k8s_doc(path, item)
            return
        name = d.text("metadata", "name") or "<unnamed>"
        a: dict = {"kind": kind, "namespace": d.text("metadata", "namespace"), "api_version": d.text("apiVersion")}
        if kind not in _K8S_KINDS:
            self.ctx.warn("unsupported_k8s_kind", path, f"{kind}: recorded without details")
        elif kind in _WORKLOADS:
            spec = self._pod(d, kind)
            containers = [*(spec.get("containers").seq() if spec and spec.get("containers") else []), *(spec.get("initContainers").seq() if spec and spec.get("initContainers") else [])]
            refs = {"ConfigMap": set(), "Secret": set(), "PersistentVolumeClaim": set()}
            env_names = set()
            for c in containers:
                for e in (c.get("env").seq() if c.get("env") else []):
                    env_names.add(e.text("name"))
                    refs["ConfigMap"].add(e.text("valueFrom", "configMapKeyRef", "name"))
                    refs["Secret"].add(e.text("valueFrom", "secretKeyRef", "name"))
                for e in (c.get("envFrom").seq() if c.get("envFrom") else []):
                    refs["ConfigMap"].add(e.text("configMapRef", "name"))
                    refs["Secret"].add(e.text("secretRef", "name"))
            for v in (spec.get("volumes").seq() if spec and spec.get("volumes") else []):
                refs["ConfigMap"].add(v.text("configMap", "name"))
                refs["Secret"].add(v.text("secret", "secretName"))
                refs["PersistentVolumeClaim"].add(v.text("persistentVolumeClaim", "claimName"))
            images = [c.text("image") for c in containers if c.text("image")]
            a.update(images=images, image_technologies=sorted({t for t in (image_info(i)[0] for i in images) if t}), replicas=d.text("spec", "replicas"), schedule=d.text("spec", "schedule"),
                     container_ports=[p.text("containerPort") for c in containers for p in (c.get("ports").seq() if c.get("ports") else [])], env_names=sorted(x for x in env_names if x),
                     config_refs=sorted(x for x in refs["ConfigMap"] if x), secret_refs=sorted(x for x in refs["Secret"] if x), volume_claims=sorted(x for x in refs["PersistentVolumeClaim"] if x))
        elif kind == "Service":
            a.update(service_type=d.text("spec", "type") or "ClusterIP", ports=[p.text("port") for p in (d.get("spec", "ports").seq() if d.get("spec", "ports") else [])],
                     selector={k: v.v for k, v in (d.get("spec", "selector").items() if d.get("spec", "selector") else ()) if isinstance(v.v, str)})
        elif kind == "Ingress":
            rules = []
            for r in (d.get("spec", "rules").seq() if d.get("spec", "rules") else []):
                for p in (r.get("http", "paths").seq() if r.get("http", "paths") else []):
                    rules.append({"host": r.text("host"), "path": p.text("path"), "service": p.text("backend", "service", "name") or p.text("backend", "serviceName")})
            a.update(rules=rules, tls=d.get("spec", "tls") is not None)
        elif kind == "ConfigMap":
            keys = list((d.get("data").v or {}) if d.get("data") and isinstance(d.get("data").v, dict) else {})
            a["config_keys"] = [k for k in keys if not is_secret_name(k)]
        elif kind == "Secret":                                # never the data, not even the key names
            a.update(secret_type=d.text("type") or "Opaque", key_count=sum(len(x.v) for x in (d.get("data"), d.get("stringData")) if x is not None and isinstance(x.v, dict)))
        fnd = self._cfg("k8s_resource", f"{kind}/{name}", "Kubernetes", path, d.line, d.end, resource=name, **a)
        self._k8s.append((fnd, d))

    @staticmethod
    def _pod(d: Y, kind: str) -> Optional[Y]:
        return d.get("spec") if kind == "Pod" else d.get("spec", "jobTemplate", "spec", "template", "spec") if kind == "CronJob" else d.get("spec", "template", "spec")

    def _k8s_links(self) -> None:
        """Links that the manifests spell out: selectors, backends and references by name (same namespace)."""
        def find(kind: str, name: str, ns: Optional[str]) -> Optional[Finding]:
            hits = [f for f, _ in self._k8s if f.attributes["kind"] == kind and f.attributes["resource"] == name and f.attributes["namespace"] == ns]
            return hits[0] if len(hits) == 1 else None

        for f, d in self._k8s:
            a, ns = f.attributes, f.attributes["namespace"]
            if a["kind"] == "Service" and a["selector"]:
                for w, wd in self._k8s:
                    if w.attributes["kind"] in _WORKLOADS and w.attributes["namespace"] == ns:
                        lab = wd.get("metadata", "labels") if w.attributes["kind"] == "Pod" else wd.get("spec", "template", "metadata", "labels")
                        labels = {k: v.v for k, v in (lab.items() if lab else ())}
                        if a["selector"].items() <= labels.items():
                            self.link("routes_to", f, w, f, rule="rel_config")
            for r in a.get("rules", []):
                if r["service"]:
                    self.link("routes_to", f, find("Service", r["service"], ns), f, rule="rel_config" if find("Service", r["service"], ns) else None, service=r["service"])
            for key, kind in (("config_refs", "ConfigMap"), ("secret_refs", "Secret"), ("volume_claims", "PersistentVolumeClaim")):
                for name in a.get(key, []):
                    t = find(kind, name, ns)
                    self.link("references", f, t, f, rule="rel_config" if t else None, kind=kind, resource=name)
