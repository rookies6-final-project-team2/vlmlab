"""experiments/E0-1/prompts.py - E0-1 에서 시험하는 프롬프트 변형. 공용 vlm/core.py 는 고치지 않는다.

변형을 추가하려면 VARIANTS 에 {"이름": {"quick": build_quick 와 같은 인자의 함수, "clip": build_clip 과 같은 인자의 함수}} 를 넣는다
(하나만 바꿔도 된다). 이름이 meta.json 의 prompt_version 에 남으므로, 내용을 바꾸면 이름도 바꾼다(기존 이름 재사용 금지).
확정한 프롬프트는 총괄 세션에 요청해 vlm/core.py 에 반영한다.
"""
from __future__ import annotations

from vlm import core

from vlm.bench import CLIP_SCHEMA_SLIM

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


# e0-1-p2: p1 은 낙상 25건 중 17건을 오탐이라 했다. 기본값을 "실제 쓰러짐"으로 두고, 오탐은 장면이 분명할 때만.
_FALL_P2 = (
    "- 쓰러짐: 누운 자세가 2초 이상 이어져 규칙이 이 이벤트를 만들었습니다. 실제 쓰러짐인지 프레임 흐름으로 확인하세요.\n"
    "  · 기본 판단은 실제 쓰러짐(is_false_positive=false)입니다. 서 있거나 걷거나 앉아 있던 사람이 바닥에 눕게 되었고 "
    "아래의 오탐 장면이 분명히 보이지 않으면 실제 쓰러짐입니다. 누운 뒤 가만히 있는 것도 실제 쓰러짐입니다.\n"
    "  · 오탐(is_false_positive=true): 무릎을 꿇거나 손과 무릎으로 몸을 받치고 있는 것, 앉기, "
    "허리를 숙였다가 다시 일어나기, 스스로 눕기.\n"
    "  · dispatch_needed: 실제 쓰러짐이면 true, 오탐이면 false."
)


def _clip_with(guide, target="쓰러짐"):
    def build(frames, bbox, is_ir, ev, etype, *args, **kw):
        msgs = _BASE["clip"](frames, bbox, is_ir, ev, etype, *args, **kw)
        if etype == target:
            head = msgs[1]["content"][0]
            assert core.TYPE_GUIDE[etype] in head["text"], "core 의 유형 안내 문구가 바뀌었다"
            head["text"] = head["text"].replace(core.TYPE_GUIDE[etype], guide)
        return msgs
    return build


# e0-1-p3: 판정 안내는 공용 그대로, 출동 권고 기준 한 줄만 더한다(기준은 명세에 없는 초안).
_FALL_P3 = core.TYPE_GUIDE["쓰러짐"] + "\n  · dispatch_needed: 실제 쓰러짐(is_false_positive=false)이면 true, 오탐이면 false."


# e0-1-l1: 배회. 사용자 결정(12/23·28)의 오탐 기준 두 가지. 명세에 배회 오탐 정의가 없어 임시이며 30초도 임시값.
_LOITER_L1 = (
    core.TYPE_GUIDE["배회"] + "\n"
    "  · 규칙이 이 대상의 체류(30초 이상)를 이미 판단했습니다. 체류 시간은 다시 판단하지 마세요.\n"
    "  · 기본은 진짜(is_false_positive=false)입니다. 기다림, 통화, 일하는 직원·청소도 진짜이며, 수상한지는 따지지 않습니다.\n"
    "  · 오탐(is_false_positive=true): bbox 안이 사람이 아니거나, 프레임이 지나며 bbox 안의 사람이 다른 사람으로 바뀐 경우."
)


def _clip_slim(frames, bbox, is_ir, ev, etype, *args, **kw):
    """출력 줄이기: 판정 안내는 그대로, 응답 형식의 글자 수와 '간결하게' 한 줄만 바꾼다(vlm/bench.py 의 slim)."""
    kw.update(schema=CLIP_SCHEMA_SLIM, concise=True)
    return _BASE["clip"](frames, bbox, is_ir, ev, etype, *args, **kw)


# e0-1-a1 (2026-12-29): 세 가지를 한 번에 넣은 실험용. 기본 프롬프트는 그대로라 --prompt-version 을 안 주면 되돌아간다.
# ① 규칙 기준값(명세 4.3). 30초·1.2·2초는 엔진의 예시·임시 기본값이며 확정값이 아니다.
# ② 배회: 첫 장과 끝 장의 사람 비교 ③ 판단 전에 프레임별로 bbox 안 사람을 먼저 묘사. ②③ 은 배회에만.
_RULE_A1 = {"배회": {"dwell_ms": 30000}, "쓰러짐": {"aspect_ratio_min": 1.2, "hold_ms": 2000}}
_LOITER_A1 = (
    core.TYPE_GUIDE["배회"] + "\n"
    "  · 판단하기 전에 description 에 프레임 순서대로 bbox 안에 있는 사람의 윗옷 색·아랫옷 색·체형·소지품을 짧게 적으세요.\n"
    "  · 그다음 첫 프레임과 마지막 프레임의 bbox 안 사람을 비교하세요. 옷 색·체형·소지품이 분명히 다르면 "
    "도중에 다른 사람으로 바뀐 것입니다. 자세·방향·크기만 달라진 것은 같은 사람입니다."
)


def _clip_a1(frames, bbox, is_ir, ev, etype, *args, **kw):
    kw["rule"] = _RULE_A1.get(etype)
    return _clip_with(_LOITER_A1, "배회")(frames, bbox, is_ir, ev, etype, *args, **kw)


VARIANTS: dict[str, dict] = {"e0-1-a1": {"clip": _clip_a1}, "e0-1-slim": {"clip": _clip_slim}, "e0-1-l1": {"clip": _clip_with(_LOITER_L1, "배회")}, "e0-1-p1": {"clip": _clip_with(_FALL_P1)}, "e0-1-p2": {"clip": _clip_with(_FALL_P2)},
                             "e0-1-p3": {"clip": _clip_with(_FALL_P3)}}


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
