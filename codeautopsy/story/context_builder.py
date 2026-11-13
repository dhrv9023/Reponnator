"""
story/context_builder.py — Story Context Builder

Compresses Phase 2 structural data into a token-efficient context for story generation.
"""

import json
import logging
import re
from pathlib import Path
from collections import defaultdict

logger = logging.getLogger(__name__)

README_CHAR_BUDGET = 2_500          # ≈ 600-700 tokens
THIN_README_PROSE_CHARS = 150       # under ~2 real sentences → README is only a hint
MANIFEST_CHAR_BUDGET = 1_000        # per manifest
MAX_MANIFESTS = 3

# Path components that mark code unlikely to hold the project's domain logic.
DEPRIORITIZE = {
    "test", "tests", "__tests__", "spec", "specs", "e2e", "fixture", "fixtures",
    "mock", "mocks", "example", "examples", "sample", "samples", "demo", "demos",
    "vendor", "vendored", "third_party", "thirdparty", "generated", "__pycache__",
    "migrations", "node_modules", "dist", "build", "benchmark", "benchmarks", "docs",
}
GENERATED_MARKERS = ("_pb2.py", "_pb2_grpc.py", ".pb.go", ".d.ts", ".generated.", "_generated.")

_BADGE_ONLY_LINE = re.compile(r"^\s*(\[?!\[[^\]]*\]\([^)]*\)\]?(\([^)]*\))?\s*)+$")
_SHELL_FENCE_LANGS = {"", "bash", "sh", "shell", "console", "zsh", "terminal", "powershell", "ps1", "cmd", "bat"}
_INSTALL_LINE = re.compile(
    r"^\s*(\$\s*|>\s*)?(sudo\s+)?("
    r"pip3?\s+install|pipx\s+install|uv\s+(pip|add|sync|venv)|python3?\s+-m\s+(pip|venv)|"
    r"npm\s+(i|install|ci)\b|yarn(\s+(add|install))?\s*$|pnpm\s+(i|install|add)|bun\s+(i|install|add)|"
    r"cargo\s+(install|add|build)|go\s+(get|install|mod)|brew\s+install|apt(-get)?\s+install|"
    r"conda\s+(install|create|activate)|poetry\s+(install|add)|gem\s+install|composer\s+(install|require)|"
    r"git\s+clone|cd\s|source\s|\.?[\\/]?\S*activate|docker\s+(pull|build)|make(\s+install)?\s*$|"
    r"cp\s+\.env|mkdir\s"
    r")",
    re.I,
)
_BOILERPLATE_HEADING = re.compile(
    r"^(licen[cs]e|contribut|acknowledg|credits|sponsor|backers|star history|citation|cite|"
    r"changelog|authors?\b|support\b|code of conduct|security\b|contact\b|table of contents|contents\b)"
)


def _is_install_fence(lang: str, body: str) -> bool:
    lines = [l for l in body.splitlines() if l.strip() and not l.strip().startswith("#")]
    return lang.lower() in _SHELL_FENCE_LANGS and bool(lines) and all(_INSTALL_LINE.match(l) for l in lines)


def clean_readme(text: str, budget: int = README_CHAR_BUDGET) -> str:
    """
    Reduce a README to the parts that say what the project is and how it is used.

    Drops badge/image lines, HTML, install-only shell blocks and boilerplate
    sections (license, contributing, …). Usage/API code examples are kept.
    """
    original = text
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<img[^>]*>", "", text, flags=re.I)
    text = re.sub(r"</?[a-zA-Z][^>]*>", "", text)

    kept: list[str] = []
    skip_level = 0          # heading depth of a boilerplate section being skipped
    in_fence = False
    fence_lang, fence_lines = "", []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_fence:
                in_fence, fence_lang, fence_lines = True, stripped[3:].strip(), [line]
            else:
                in_fence = False
                fence_lines.append(line)
                body = "\n".join(fence_lines[1:-1])
                if not skip_level and not _is_install_fence(fence_lang, body):
                    kept.extend(fence_lines)
            continue
        if in_fence:
            fence_lines.append(line)
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)", stripped)
        if heading:
            level = len(heading.group(1))
            if skip_level and level > skip_level:
                continue
            title = re.sub(r"[^a-z ]", "", heading.group(2).lower()).strip()
            skip_level = level if _BOILERPLATE_HEADING.match(title) else 0
            if skip_level:
                continue
        elif skip_level or _BADGE_ONLY_LINE.match(line):
            continue
        kept.append(line)

    text = "\n".join(kept)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)       # inline images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)   # keep link text only
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if not text and original.strip():
        # Nothing but install commands / badges — better than nothing.
        text = original.strip()
    if len(text) > budget:
        text = text[:budget].rsplit("\n", 1)[0] + "\n... (README truncated)"
    return text


def readme_prose_chars(text: str) -> int:
    """Count characters of real prose (outside headings and code blocks)."""
    total, in_fence = 0, False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not s or s.startswith("#") or s.startswith("... (README"):
            continue
        total += len(re.sub(r"[*_`>|\-=]", "", s).strip())
    return total


def readme_quality(excerpt: str) -> str:
    """'missing', 'thin' (a hint only) or 'substantive' (authoritative)."""
    if not excerpt:
        return "missing"
    return "thin" if readme_prose_chars(excerpt) < THIN_README_PROSE_CHARS else "substantive"


def is_likely_core_path(path: str) -> bool:
    """False for tests, examples, vendored and generated code."""
    parts = [p.lower() for p in Path(path).parts]
    name = parts[-1] if parts else ""
    if any(p in DEPRIORITIZE for p in parts[:-1]):
        return False
    if name.startswith("test_") or name in {"conftest.py", "setup.py", "noxfile.py"}:
        return False
    if re.search(r"[._-](test|spec)\.[^.]+$", name):
        return False
    return not any(m in path.lower() for m in GENERATED_MARKERS)


def _summarise_json_manifest(source: str) -> str:
    """Keep the purpose-bearing keys of package.json / composer.json."""
    try:
        data = json.loads(source)
    except json.JSONDecodeError:
        return source
    if not isinstance(data, dict):
        return source
    summary = {k: data[k] for k in ("name", "description", "keywords", "bin") if k in data}
    for key in ("dependencies", "require", "peerDependencies", "devDependencies", "require-dev"):
        if isinstance(data.get(key), dict):
            summary[key] = sorted(data[key])
    return json.dumps(summary, indent=1)


class StoryContextBuilder:
    """
    Builds compressed story context from Phase 2 output.
    
    Token budget: Must stay under 3,000 tokens.
    """
    
    MAX_FUNCTIONS_PER_MODULE = 8
    MAX_CLASSES_PER_MODULE = 5
    MAX_TOP_MODULES = 10
    MAX_ENTRY_POINTS = 3
    MAX_COMPLEXITY_HOTSPOTS = 5
    
    def __init__(self, repo_folder: Path):
        """
        Initialize context builder.
        
        Args:
            repo_folder: Path to repo folder (data/repos/{owner}__{repo})
        """
        self.repo_folder = repo_folder
        self.parsed_folder = repo_folder / "parsed"
        
        # Load Phase 2 data
        self.parse_manifest = self._load_json("parse_manifest.json")
        self.call_graph = self._load_json("call_graph.json")
        self.dependency_map = self._load_json("dependency_map.json")
        self.patterns = self._load_json("patterns.json")
        self.entry_points = self._load_json("entry_points.json")
        self.parsed_files = self._load_parsed_files()

    def _load_parsed_files(self) -> list[dict]:
        """
        Load per-file parse results from parsed/files/*.json.

        ParseManifest does not embed parsed files, so reading
        parse_manifest["parsed_files"] alone yields nothing on real runs.
        That key is kept as a fallback for hand-built fixtures.
        """
        files_dir = self.parsed_folder / "files"
        loaded: list[dict] = []
        if files_dir.exists():
            for json_path in sorted(files_dir.glob("*.json")):
                try:
                    loaded.append(json.loads(json_path.read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError) as exc:
                    logger.warning(f"Could not load parsed file {json_path}: {exc}")
        return loaded or self.parse_manifest.get("parsed_files", [])

    def _load_json(self, filename: str) -> dict:
        """Load JSON file from parsed folder."""
        path = self.parsed_folder / filename
        if not path.exists():
            logger.warning(f"File not found: {path}")
            return {}
        
        with open(path, "r") as f:
            return json.load(f)
    
    def build(self):
        """
        Build story context.
        
        Returns:
            StoryContext dataclass
        """
        from story import StoryContext, ModuleBrief
        
        logger.info("Building story context...")
        
        # Basic repo info
        repo_name = f"{self.parse_manifest.get('repo_owner', '')}/{self.parse_manifest.get('repo_name', '')}"
        
        # Load Phase 1 manifest.json for richer description and language distribution
        manifest_path = self.repo_folder / "manifest.json"
        repo_description = ""
        languages_breakdown = ""
        primary_language = self.parse_manifest.get("primary_language", "Unknown")
        topics: list[str] = []
        homepage = ""

        if manifest_path.exists():
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    manifest_data = json.load(f)
                repo_info = manifest_data.get("repo", {})
                repo_description = repo_info.get("description", "") or ""
                topics = repo_info.get("topics", []) or []
                homepage = repo_info.get("homepage", "") or ""
                lang_analysis = manifest_data.get("language_analysis", {})
                if lang_analysis:
                    primary_language = lang_analysis.get("primary_language", primary_language)
                    langs = lang_analysis.get("languages", {})
                    languages_breakdown = ", ".join(f"{l} ({data.get('percentage', 0)}%)" for l, data in langs.items())
            except Exception as e:
                logger.warning(f"Failed to load manifest.json in StoryContextBuilder: {e}")

        total_files = self.parse_manifest.get("total_files_parsed", 0)
        total_functions = self.parse_manifest.get("total_functions_extracted", 0)
        total_classes = self.parse_manifest.get("total_classes_extracted", 0)
        
        # Detected pattern
        if isinstance(self.patterns, dict):
            detected_patterns = self.patterns.get("detected_patterns", [])
        elif isinstance(self.patterns, list):
            detected_patterns = self.patterns
        else:
            detected_patterns = []
        
        detected_pattern = "Unknown"
        if detected_patterns:
            first_pat = detected_patterns[0]
            if isinstance(first_pat, dict):
                detected_pattern = first_pat.get("pattern", "Unknown")
            else:
                detected_pattern = str(first_pat)
        
        # Entry points
        entry_point_names = []
        for ep in self.entry_points[:self.MAX_ENTRY_POINTS]:
            entry_funcs = ep.get("entry_functions", [])
            if entry_funcs:
                for func in entry_funcs[:2]:  # Max 2 per entry point
                    # Get short name
                    short_name = self._get_short_name(func)
                    entry_point_names.append(short_name)
            else:
                # Fallback: append the file basename itself
                file_path = ep.get("file_path", "")
                if file_path:
                    short_name = Path(file_path).name
                    entry_point_names.append(short_name)
        
        # Core utilities (files called by 3+ others)
        core_utilities = self._find_core_utilities()
        
        # Top modules by call count
        top_modules = self._build_top_modules()
        
        # Circular dependencies
        has_circular_deps = self._detect_circular_deps()
        
        # Complexity hotspots
        complexity_hotspots = self._find_complexity_hotspots()
        
        # Architectural signals
        architectural_signals = self._detect_architectural_signals()

        readme_excerpt = self._load_readme_excerpt()
        project_manifests = self._load_project_manifests()

        context = StoryContext(
            repo_name=repo_name,
            primary_language=primary_language,
            total_files=total_files,
            total_functions=total_functions,
            total_classes=total_classes,
            detected_pattern=detected_pattern,
            entry_points=entry_point_names,
            core_utilities=core_utilities,
            top_modules=top_modules,
            has_circular_deps=has_circular_deps,
            complexity_hotspots=complexity_hotspots,
            architectural_signals=architectural_signals,
            repo_description=repo_description,
            languages_breakdown=languages_breakdown,
            file_contents=self._load_file_contents(),
            readme_excerpt=readme_excerpt,
            project_manifests=project_manifests,
            topics=topics,
            homepage=homepage,
            readme_quality=readme_quality(readme_excerpt),
            code_clues=self._collect_code_clues(),
        )

        logger.info(
            f"Built story context: {total_files} files, {total_functions} functions, "
            f"{len(context.file_contents)} source files, README {context.readme_quality}, "
            f"{len(project_manifests)} manifest(s), {len(context.code_clues)} code clue(s)"
        )

        return context

    def _phase1_files(self) -> list[dict]:
        """The `files` list from Phase 1 manifest.json, or [] if unavailable."""
        manifest_path = self.repo_folder / "manifest.json"
        if not manifest_path.exists():
            return []
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                return json.load(f).get("files", [])
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(f"Failed to read manifest.json: {exc}")
            return []

    def _load_readme_excerpt(self) -> str:
        """
        Return the cleaned root README (≤ README_CHAR_BUDGET chars), or "".

        The shallowest README wins. If it leaves budget over (a thin root
        README in a monorepo), sub-project READMEs one level down are
        appended under their own path headers.
        """
        README_NAMES = ("readme.md", "readme.markdown", "readme.rst", "readme.txt", "readme")

        readmes = [
            f for f in self._phase1_files()
            if Path(f.get("path", "")).name.lower() in README_NAMES
        ]
        readmes.sort(key=lambda f: (
            len(Path(f["path"]).parts),
            README_NAMES.index(Path(f["path"]).name.lower()),
            f["path"],
        ))

        files_dir = self.repo_folder / "files"
        parts: list[str] = []
        chars_used = 0
        for file_info in readmes:
            remaining = README_CHAR_BUDGET - chars_used
            if remaining < 400:
                break
            rel_path = file_info["path"]
            disk_path = files_dir / rel_path
            try:
                source = disk_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.warning(f"Could not read README {disk_path}: {exc}")
                continue

            cleaned = clean_readme(source, budget=remaining)
            if not cleaned:
                continue
            parts.append(cleaned if not parts else f"\n\n=== {rel_path} ===\n{cleaned}")
            chars_used += len(cleaned)

        return "".join(parts)

    def _load_project_manifests(self) -> list[dict]:
        """Return up to MAX_MANIFESTS package manifests as {path, content}, root first."""
        from config import DOC_AND_MANIFEST_FILES, README_FILENAMES

        manifests = [
            f for f in self._phase1_files()
            if (name := Path(f.get("path", "")).name.lower()) in DOC_AND_MANIFEST_FILES
            and name not in README_FILENAMES
        ]
        manifests.sort(key=lambda f: (len(Path(f["path"]).parts), f["path"]))

        files_dir = self.repo_folder / "files"
        results: list[dict] = []
        for file_info in manifests[:MAX_MANIFESTS]:
            rel_path = file_info["path"]
            disk_path = files_dir / rel_path
            try:
                source = disk_path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.warning(f"Could not read manifest {disk_path}: {exc}")
                continue

            if Path(rel_path).name.lower() in ("package.json", "composer.json"):
                source = _summarise_json_manifest(source)
            if len(source) > MANIFEST_CHAR_BUDGET:
                source = source[:MANIFEST_CHAR_BUDGET] + "\n... (truncated)"
            results.append({"path": rel_path, "content": source})
        return results

    def _collect_code_clues(self) -> list[str]:
        """
        Purpose evidence that comes from the code itself, independent of the
        README: module docstrings, HTTP routes, CLI descriptions, third-party
        libraries and top-level layout.
        """
        MAX_DOCSTRINGS = 6
        MAX_ROUTES = 12
        MAX_CLI = 3
        MAX_LIBS = 15
        MAX_DIRS = 8

        _, called_by = self._file_call_counts()
        core_files = sorted(
            (pf for pf in self.parsed_files if is_likely_core_path(pf.get("file_path", ""))),
            key=lambda pf: called_by.get(pf.get("file_path", ""), 0),
            reverse=True,
        )
        clues: list[str] = []

        # 1. Module docstrings — the authors' own one-line descriptions
        for pf in core_files:
            doc = (pf.get("module_docstring") or "").strip()
            if len(doc) < 20:
                continue
            first_para = re.split(r"\n\s*\n", doc)[0]
            clues.append(f"Module doc ({pf['file_path']}): {' '.join(first_para.split())[:200]}")
            if len(clues) >= MAX_DOCSTRINGS:
                break

        # 2. HTTP routes and 3. CLI descriptions
        route_re = re.compile(
            r"\.(get|post|put|delete|patch|route|api_route|websocket)\(\s*[rf]?['\"]([^'\"]*)['\"]", re.I
        )
        cli_re = re.compile(r"\b(?:description|help)\s*=\s*[rf]?['\"]([^'\"]{15,200})['\"]")
        routes: list[str] = []
        cli_descriptions: list[str] = []
        for pf in core_files:
            for func in pf.get("functions", []):
                for deco in func.get("decorators", []):
                    m = route_re.search(deco)
                    if m:
                        route = f"{m.group(1).upper()} {m.group(2) or '/'}"
                        if route not in routes:
                            routes.append(route)
                    m = cli_re.search(deco)
                    if m and m.group(1) not in cli_descriptions:
                        cli_descriptions.append(m.group(1))
                for m in cli_re.finditer(func.get("full_body", "") or ""):
                    if "ArgumentParser" in func.get("full_body", "") and m.group(1) not in cli_descriptions:
                        cli_descriptions.append(m.group(1))
        if routes:
            clues.append("HTTP routes: " + ", ".join(routes[:MAX_ROUTES]))
        for desc in cli_descriptions[:MAX_CLI]:
            clues.append(f"CLI description: {desc}")

        # 4. Third-party libraries, ranked by how many files import them
        lib_files: dict[str, set] = defaultdict(set)
        for pf in core_files:
            for imp in pf.get("imports", []):
                if imp.get("is_third_party"):
                    root = re.split(r"[./]", (imp.get("module") or "").lstrip("@"))[0]
                    if root:
                        lib_files[root].add(pf.get("file_path", ""))
        if lib_files:
            ranked = sorted(lib_files.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:MAX_LIBS]
            clues.append("Third-party imports (files using each): " + ", ".join(f"{lib} ({len(fs)})" for lib, fs in ranked))

        # 5. Top-level layout
        dir_counts: dict[str, int] = defaultdict(int)
        for pf in self.parsed_files:
            parts = Path(pf.get("file_path", "")).parts
            dir_counts[parts[0] + "/" if len(parts) > 1 else "(root)"] += 1
        if dir_counts:
            ranked_dirs = sorted(dir_counts.items(), key=lambda kv: -kv[1])[:MAX_DIRS]
            clues.append("Top-level layout (code files): " + ", ".join(f"{d} {n}" for d, n in ranked_dirs))

        return clues
    
    def _get_short_name(self, qualified_name: str) -> str:
        """Get short name from qualified name."""
        parts = qualified_name.split(".")
        if len(parts) > 2:
            return f"{parts[-2]}.{parts[-1]}"
        return qualified_name
    
    def _load_file_contents(self) -> list[dict]:
        """
        Read actual source code from disk for every fetched file.

        Files are ranked by importance so the most useful code lands first
        in the prompt.  A character budget (~14 000 chars ≈ 3 500 tokens)
        prevents exceeding the LLM context window.

        Ranking priority (higher = earlier in prompt):
          1. Entry-point files
          2. Code files in the repo's primary language
          3. UI / landing / frontend boilerplate files are deprioritised
          4. Likely-core files (not tests / examples / vendored / generated)
          5. Call-graph centrality, then a bucketed size (so size never dominates)

        Returns:
            List of {path, language, content} dicts, already token-budgeted.
        """
        # Code languages we care about for deep analysis
        CODE_LANGUAGES = {
            "Python", "JavaScript", "TypeScript", "Java", "Go", "Rust",
            "C", "C++", "C#", "Ruby", "PHP", "Swift", "Kotlin", "Scala",
            "R", "Julia", "Elixir", "Erlang", "Haskell", "Lua"
        }
        # Folder names that suggest UI / boilerplate — deprioritise but still include
        UI_HINTS = {"landing", "frontend", "static", "public", "assets", "web", "client"}
        MAX_LINES_PER_FILE = 80      # lines kept per file
        CHAR_BUDGET = 14_000        # total chars across all files (≈14 K)
        
        # ---- read the files list from manifest.json -------------------------
        manifest_path = self.repo_folder / "manifest.json"
        if not manifest_path.exists():
            logger.warning("manifest.json not found; cannot load file contents")
            return []
        
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
        except Exception as exc:
            logger.warning(f"Failed to read manifest.json: {exc}")
            return []
        
        files_list = manifest_data.get("files", [])
        if not files_list:
            return []
        
        primary_language = (
            manifest_data.get("language_analysis", {})
            .get("primary_language", "")
        )
        
        # Collect entry point paths from parse manifest for boosted ranking
        entry_paths = set()
        for ep in self.entry_points:
            p = ep.get("file_path", "") if isinstance(ep, dict) else ""
            if p:
                entry_paths.add(p)
        # Also from parse_manifest entry_points (may be plain strings)
        for ep in self.parse_manifest.get("entry_points", []):
            if isinstance(ep, str):
                entry_paths.add(ep)
            elif isinstance(ep, dict):
                entry_paths.add(ep.get("file_path", ""))
        
        _, file_called_by = self._file_call_counts()

        # ---- score each file -----------------------------------------------
        def _score(f: dict) -> tuple:
            path = f.get("path", "")
            lang = f.get("language", "")
            size = f.get("size_bytes", 0)

            is_entry      = path in entry_paths
            is_primary    = lang == primary_language
            is_code       = lang in CODE_LANGUAGES
            parts_lower   = [p.lower() for p in Path(path).parts]
            is_ui         = any(hint in parts_lower for hint in UI_HINTS)
            likely_core   = is_likely_core_path(path)
            is_trivial    = size < 200        # empty __init__.py and the like

            # Higher tuple = ranked first (Python tuple comparison)
            return (
                int(is_entry),       # entry points first
                int(is_code),        # code files over non-code
                int(is_primary),     # primary language boosted
                int(not is_ui),      # non-UI files before UI
                int(likely_core),    # not tests / examples / vendored / generated
                int(not is_trivial),
                file_called_by.get(path, 0),   # central files carry the domain logic
                min(size // 2000, 50),         # bigger is somewhat better, but bounded
            )
        
        ranked = sorted(files_list, key=_score, reverse=True)
        
        # ---- read files from disk up to budget -----------------------------
        files_dir = self.repo_folder / "files"
        results: list[dict] = []
        chars_used = 0
        
        for file_info in ranked:
            if chars_used >= CHAR_BUDGET:
                break
            
            rel_path = file_info.get("path", "")
            language = file_info.get("language", "")
            
            if not rel_path or language not in CODE_LANGUAGES:
                continue
            
            disk_path = files_dir / rel_path
            if not disk_path.exists():
                continue
            
            try:
                source = disk_path.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                logger.debug(f"Could not read {disk_path}: {exc}")
                continue
            
            # Truncate to budget-aware line limit
            lines = source.splitlines()
            kept_lines = lines[:MAX_LINES_PER_FILE]
            truncated = len(lines) > MAX_LINES_PER_FILE
            content = "\n".join(kept_lines)
            if truncated:
                content += f"\n... ({len(lines) - MAX_LINES_PER_FILE} more lines not shown)"
            
            # Respect overall char budget
            remaining = CHAR_BUDGET - chars_used
            if len(content) > remaining:
                content = content[:remaining] + "\n... (truncated to fit token budget)"
                chars_used = CHAR_BUDGET
            else:
                chars_used += len(content)
            
            results.append({
                "path": rel_path,
                "language": language,
                "content": content,
            })
            
            if chars_used >= CHAR_BUDGET:
                break
        
        logger.info(f"Loaded {len(results)} source files into story context ({chars_used:,} chars)")
        return results
    
    def _find_core_utilities(self) -> list[str]:
        """Find files called by 3+ other files."""
        func_to_file = self._func_to_file()
        file_called_by = defaultdict(set)

        for edge in self.call_graph.get("edges", []):
            if not edge.get("is_resolved", False):
                continue
            caller_file = edge.get("caller_file", "")
            callee_file = func_to_file.get(edge.get("callee_resolved", "") or "")
            if caller_file and callee_file and caller_file != callee_file:
                file_called_by[callee_file].add(caller_file)

        core = [(len(callers), fp) for fp, callers in file_called_by.items() if len(callers) >= 3]
        core.sort(key=lambda c: (-c[0], c[1]))
        return [Path(fp).name for _, fp in core[:10]]

    def _func_to_file(self) -> dict[str, str]:
        """Map function qualified name → file path."""
        func_to_file = {}
        for file_data in self.parsed_files:
            file_path = file_data.get("file_path", "")
            for func in file_data.get("functions", []):
                func_qn = func.get("qualified_name", "")
                if func_qn:
                    func_to_file[func_qn] = file_path
        return func_to_file

    def _file_call_counts(self) -> tuple[dict[str, int], dict[str, int]]:
        """Return per-file (outgoing calls, incoming calls) from the call graph."""
        func_to_file = self._func_to_file()

        file_calls = defaultdict(int)
        file_called_by = defaultdict(int)

        for func_qn, callees in self.call_graph.get("adjacency", {}).items():
            file_path = func_to_file.get(func_qn)
            if file_path:
                file_calls[file_path] += len(callees)

        for func_qn, callers in self.call_graph.get("reverse_adjacency", {}).items():
            file_path = func_to_file.get(func_qn)
            if file_path:
                file_called_by[file_path] += len(callers)

        return file_calls, file_called_by

    def _build_top_modules(self) -> list:
        """Build top modules by call volume."""
        from story import ModuleBrief

        parsed_files = self.parsed_files
        file_calls, file_called_by = self._file_call_counts()

        # Score each file
        file_scores = []
        
        for file_data in parsed_files:
            file_path = file_data.get("file_path", "")
            if not file_path:
                continue
            
            functions = file_data.get("functions", [])
            classes = file_data.get("classes", [])
            
            calls_count = file_calls.get(file_path, 0)
            called_by_count = file_called_by.get(file_path, 0)
            
            score = called_by_count * 2 + calls_count
            
            file_scores.append((score, file_path, functions, classes, calls_count, called_by_count))
        
        # Sort by score descending
        file_scores.sort(reverse=True)
        
        # Build ModuleBrief for top modules
        top_modules = []
        for score, file_path, functions, classes, calls_count, called_by_count in file_scores[:self.MAX_TOP_MODULES]:
            # Get short filename
            filename = Path(file_path).name
            
            # Get function names (max 8)
            function_names = [f.get("name", "") for f in functions[:self.MAX_FUNCTIONS_PER_MODULE]]
            
            # Get class names (max 5)
            class_names = [c.get("name", "") for c in classes[:self.MAX_CLASSES_PER_MODULE]]
            
            module = ModuleBrief(
                filename=filename,
                function_names=function_names,
                class_names=class_names,
                called_by_count=called_by_count,
                calls_count=calls_count
            )
            
            top_modules.append(module)
        
        return top_modules
    
    def _detect_circular_deps(self) -> bool:
        """Detect if there are circular dependencies."""
        # Build file-level dependency graph from edges
        file_imports = defaultdict(set)
        
        edges = self.dependency_map.get("edges", [])
        
        for edge in edges:
            from_file = edge.get("from_file", "")
            to_file = edge.get("to_file", "")
            
            if from_file and to_file:
                file_imports[from_file].add(to_file)
        
        # Simple cycle detection: if A imports B and B imports A
        for file_a, imports_a in file_imports.items():
            for file_b in imports_a:
                if file_a in file_imports.get(file_b, set()):
                    return True
        
        return False
    
    def _find_complexity_hotspots(self) -> list[str]:
        """Find top 5 highest complexity functions."""
        # Get all functions with complexity scores
        parsed_files = self.parsed_files
        
        complexity_funcs = []
        
        for file_data in parsed_files:
            functions = file_data.get("functions", [])
            
            for func in functions:
                complexity = func.get("complexity_score", 0)
                if complexity > 0:
                    name = func.get("name", "")
                    file_path = file_data.get("file_path", "")
                    short_file = Path(file_path).name
                    
                    complexity_funcs.append((complexity, f"{short_file}::{name}"))
        
        # Sort by complexity descending
        complexity_funcs.sort(reverse=True)
        
        # Return top 5
        return [name for _, name in complexity_funcs[:self.MAX_COMPLEXITY_HOTSPOTS]]
    
    def _detect_architectural_signals(self) -> list[str]:
        """Detect architectural signals from file names and patterns."""
        signals = []
        
        # Check for common architectural patterns
        parsed_files = self.parsed_files
        file_paths = [f.get("file_path", "").lower() for f in parsed_files]
        
        # Middleware
        if any("middleware" in fp for fp in file_paths):
            signals.append("uses_middleware")
        
        # Migrations
        if any("migration" in fp for fp in file_paths):
            signals.append("has_migrations")
        
        # Event loop / async
        if any("async" in fp or "event" in fp for fp in file_paths):
            signals.append("event_driven")
        
        # API routes
        if any("route" in fp or "endpoint" in fp for fp in file_paths):
            signals.append("has_api_routes")
        
        # Database
        if any("db" in fp or "database" in fp or "model" in fp for fp in file_paths):
            signals.append("uses_database")
        
        # Testing
        if any("test" in fp for fp in file_paths):
            signals.append("has_tests")
        
        # Config
        if any("config" in fp or "setting" in fp for fp in file_paths):
            signals.append("has_config")
        
        # CLI
        if any("cli" in fp or "command" in fp for fp in file_paths):
            signals.append("has_cli")
        
        return signals


# Test function
if __name__ == "__main__":
    import sys
    from pathlib import Path
    
    print("Testing Story Context Builder...")
    print("=" * 60)
    
    # Test with itsdangerous repo
    repo_folder = Path(__file__).parent.parent / "data" / "repos" / "pallets__itsdangerous"
    
    if not repo_folder.exists():
        print("✗ Test repo not found. Run Phase 2 first on pallets/itsdangerous")
        sys.exit(1)
    
    try:
        builder = StoryContextBuilder(repo_folder)
        context = builder.build()
        
        print(f"✓ Built story context:")
        print(f"  Repo: {context.repo_name}")
        print(f"  Language: {context.primary_language}")
        print(f"  Files: {context.total_files}")
        print(f"  Functions: {context.total_functions}")
        print(f"  Pattern: {context.detected_pattern}")
        print(f"  Entry points: {context.entry_points}")
        print(f"  Core utilities: {context.core_utilities}")
        print(f"  Top modules: {len(context.top_modules)}")
        print(f"  Circular deps: {context.has_circular_deps}")
        print(f"  Complexity hotspots: {context.complexity_hotspots}")
        print(f"  Signals: {context.architectural_signals}")
        print()
        print("✓ Story context builder tests complete!")
        
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
