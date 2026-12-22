"""experiments/E0-1/prompts.py - E0-1 에서 시험하는 프롬프트 변형. 공용 vlm/core.py 는 고치지 않는다.

변형을 추가하려면 VARIANTS 에 {"이름": {"quick": build_quick 와 같은 인자의 함수, "clip": build_clip 과 같은 인자의 함수}} 를 넣는다
(하나만 바꿔도 된다). 이름이 meta.json 의 prompt_version 에 남으므로, 내용을 바꾸면 이름도 바꾼다(기존 이름 재사용 금지).
확정한 프롬프트는 총괄 세션에 요청해 vlm/core.py 에 반영한다.
"""
from __future__ import annotations

from vlm import core

_BASE = {"version": core.PROMPT_VERSION, "quick": core.build_quick, "clip": core.build_clip}
VARIANTS: dict[str, dict] = {}


def names():
    return [_BASE["version"], *VARIANTS]


def apply(name=None):
    """이름의 프롬프트를 core 에 끼운다(None = 공용 기본). 큐 모드에서 항목이 바뀌어도 섞이지 않게 매번 기본에서 시작."""
    name = name or _BASE["version"]
    if name not in names():
        raise SystemExit(f"--prompt-version {name!r} 이 없습니다. 있는 이름: {', '.join(names())}")
    v = VARIANTS.get(name, {})
    core.build_quick = v.get("quick", _BASE["quick"])
    core.build_clip = v.get("clip", _BASE["clip"])
    core.PROMPT_VERSION = name
    return name
