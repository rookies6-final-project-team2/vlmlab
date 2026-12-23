"""experiments/E0-1/prompts.py - E0-1 에서 시험하는 프롬프트 변형. 공용 vlm/core.py 는 고치지 않는다.

변형을 추가하려면 VARIANTS 에 {"이름": {"quick": build_quick 와 같은 인자의 함수, "clip": build_clip 과 같은 인자의 함수}} 를 넣는다
(하나만 바꿔도 된다). 이름이 meta.json 의 prompt_version 에 남으므로, 내용을 바꾸면 이름도 바꾼다(기존 이름 재사용 금지).
확정한 프롬프트는 총괄 세션에 요청해 vlm/core.py 에 반영한다.
"""
from __future__ import annotations

from vlm import core

_BASE = {"version": core.PROMPT_VERSION, "quick": core.build_quick, "clip": core.build_clip}
# e0-1-p1: CAUCAFall 튜닝용(피험자 1·2·3·4·6) 실패 4건에서 만든 쓰러짐 안내. 배회는 바꾸지 않는다(튜닝용 영상 없음).
# 설계 계획 4.3 "규칙 내용과 기준값"을 넣는다(2초는 판정 정의서의 임시값). dispatch_needed 기준은 명세에 없어 초안이다.
_FALL_P1 = (
    "- 쓰러짐: 누운 자세가 2초 이상 이어져 규칙이 이 이벤트를 만들었습니다. 규칙은 자세만 보므로, 넘어진 것인지 "
    "스스로 자세를 낮춘 것인지는 프레임 흐름으로 확인하세요.\n"
    "  · 실제 쓰러짐(is_false_positive=false): 서 있거나 걷던 사람이 중심을 잃고 바닥으로 넘어짐. "
    "넘어진 뒤 가만히 누워 있는 것은 오탐의 근거가 아닙니다.\n"
    "  · 오탐(is_false_positive=true): 스스로 무릎을 꿇거나 앉거나 허리를 숙이거나 눕기. 손이나 무릎으로 몸을 받치며 "
    "천천히 자세를 낮추는 것은 넘어진 것이 아닙니다.\n"
    "  · dispatch_needed: 실제 쓰러짐이면 true, 오탐이면 false.\n"
    "  · reasons 의 결론과 is_false_positive 값이 서로 어긋나지 않게 하세요."
)


def _clip_p1(frames, bbox, is_ir, ev, etype, *args, **kw):
    msgs = _BASE["clip"](frames, bbox, is_ir, ev, etype, *args, **kw)
    if etype == "쓰러짐":
        head = msgs[1]["content"][0]
        assert core.TYPE_GUIDE[etype] in head["text"], "core 의 쓰러짐 안내 문구가 바뀌었다"
        head["text"] = head["text"].replace(core.TYPE_GUIDE[etype], _FALL_P1)
    return msgs


VARIANTS: dict[str, dict] = {"e0-1-p1": {"clip": _clip_p1}}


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
