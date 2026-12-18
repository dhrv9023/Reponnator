"""
parsing/extractors/yaml_reader.py — YAML as plain data with line numbers, safe for untrusted input.

Uses PyYAML's *compose* step only: it builds a node tree and never constructs Python objects, so tags
such as ``!!python/object`` are inert text.  Aliases share nodes in that tree; expanding them naively is
how a "billion laughs" file explodes, so conversion has a node budget and a depth limit.

Scalars stay strings exactly as written (``on:`` is not turned into ``True``, ``1.10`` not into ``1.1``).
"""

from __future__ import annotations

import dataclasses
from typing import Iterator, Optional, Union

import yaml

MAX_NODES = 30_000
MAX_DEPTH = 40


class YamlError(ValueError):
    """Malformed or pathological YAML; ``str(e)`` contains positions only, never file content."""


@dataclasses.dataclass
class Y:
    """One YAML value.  ``v`` is ``dict[str, Y]`` | ``list[Y]`` | ``str`` | None."""
    v: Union[dict, list, str, None]
    line: int
    end: int

    def get(self, *keys: str) -> Optional["Y"]:
        """Nested lookup; None when any step is missing or not a mapping."""
        cur: Optional[Y] = self
        for k in keys:
            cur = cur.v.get(k) if cur is not None and isinstance(cur.v, dict) else None
        return cur

    def text(self, *keys: str) -> Optional[str]:
        n = self.get(*keys)
        return n.v if n is not None and isinstance(n.v, str) else None

    def items(self) -> Iterator[tuple[str, "Y"]]:
        return iter(self.v.items() if isinstance(self.v, dict) else ())

    def seq(self) -> list["Y"]:
        return self.v if isinstance(self.v, list) else []

    def strings(self) -> list[str]:
        """Strings of a list, the keys of a mapping, or a single scalar — the three spellings YAML tools accept."""
        if isinstance(self.v, dict):
            return list(self.v)
        if isinstance(self.v, list):
            return [x.v for x in self.v if isinstance(x.v, str)]
        return [self.v] if isinstance(self.v, str) else []


def load_all(text: str) -> list[Y]:
    """Every document of a YAML stream.  Raises :class:`YamlError`."""
    budget = [MAX_NODES]

    def conv(n, depth: int) -> Y:
        # A block collection's own end mark sits on the NEXT token; its real end is its last child's end.
        budget[0] -= 1
        if budget[0] < 0:
            raise YamlError(f"more than {MAX_NODES} nodes after alias expansion")
        if depth > MAX_DEPTH:
            raise YamlError(f"nesting deeper than {MAX_DEPTH}")
        line, end = n.start_mark.line + 1, max(n.start_mark.line + 1, n.end_mark.line + (1 if n.end_mark.column else 0))
        if isinstance(n, yaml.MappingNode):
            out: dict[str, Y] = {}
            for k, v in n.value:
                val = conv(v, depth + 1)
                if k.tag == "tag:yaml.org,2002:merge":            # <<: *defaults
                    for src in (val.seq() if isinstance(val.v, list) else [val]):
                        for kk, vv in src.items():
                            out.setdefault(kk, vv)
                elif isinstance(k, yaml.ScalarNode):
                    out[k.value] = Y(val.v, k.start_mark.line + 1, max(val.end, k.start_mark.line + 1))
            return Y(out, line, end if n.flow_style else max([line, *(y.end for y in out.values())]))
        if isinstance(n, yaml.SequenceNode):
            seq = [conv(x, depth + 1) for x in n.value]
            return Y(seq, line, end if n.flow_style else max([line, *(y.end for y in seq)]))
        return Y(None if n.tag == "tag:yaml.org,2002:null" and n.style is None else n.value, line, end)

    try:
        return [conv(doc, 0) for doc in yaml.compose_all(text, Loader=yaml.SafeLoader) if doc is not None]
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        raise YamlError(f"{type(exc).__name__}" + (f" at line {mark.line + 1}" if mark else "")) from None
    except RecursionError:
        raise YamlError("nesting too deep") from None
