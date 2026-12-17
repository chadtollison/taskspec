"""Helpers shared by the conformance tests: apply dotted-path edits to JSON."""
from __future__ import annotations

import copy
import re
from typing import Any

_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def _parts(path: str) -> list[Any]:
    return [int(i) if i else k for k, i in _TOKEN.findall(path)]


def apply_edits(doc: Any, set_: dict | None = None, delete: list | None = None) -> Any:
    d = copy.deepcopy(doc)
    for path, value in (set_ or {}).items():
        *head, last = _parts(path)
        cur = d
        for p in head:
            cur = cur[p]
        cur[last] = copy.deepcopy(value)
    for path in delete or []:
        *head, last = _parts(path)
        cur = d
        for p in head:
            cur = cur[p]
        del cur[last]
    return d
