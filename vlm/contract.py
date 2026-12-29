"""vlm/contract.py - VLM API 계약(12/09 명세, docs/CLAUDE_CODE_SPEC.md 4장)을 코드로 옮긴 순수 함수 모음.

I/O 없음(네트워크·파일·모델 호출 없음). 나중에 vlm-judge 서버가 그대로 가져다 쓴다.

명세에서 [미정]인 것은 여기서 정하지 않는다: 엔드포인트 이름, 프레임 수·요청 크기·제한 시간 한도(413/504 판정 기준),
frames[].image 형식(base64 vs 경로), appearance 형식, frame_seq. 이런 값은 호출하는 쪽이 넘기거나 검사하지 않는다.
"""
from __future__ import annotations

# --- 유형 (명세 4.2: 요청 type 은 영문, mock 프롬프트는 한글) ----------------------------------
TYPE_EN_TO_KO = {"intrusion": "침입", "loitering": "배회", "leaving": "이탈", "fall": "쓰러짐"}
TYPE_KO_TO_EN = {v: k for k, v in TYPE_EN_TO_KO.items()}
STAGES = ("quick", "clip", "appearance")
# 명세 3장: clip 은 배회·쓰러짐만, appearance 는 침입·이탈만
CLIP_TYPES_EN = ("loitering", "fall")
APPEARANCE_TYPES_EN = ("intrusion", "leaving")

# --- 오류 (명세 4.4, 제안). 한도·제한 시간 값은 미정이라 판정 함수는 두지 않는다 ---------------
ERROR_HTTP = {
    "INVALID_PARAMETER": 400,
    "PAYLOAD_TOO_LARGE": 413,
    "OUTPUT_INVALID": 422,
    "MODEL_UNAVAILABLE": 503,
    "TIMEOUT": 504,
}


def error_body(code: str, message: str) -> tuple[int, dict]:
    """(HTTP 상태, {"error": {"code", "message"}}). 알 수 없는 code 는 ValueError."""
    if code not in ERROR_HTTP:
        raise ValueError(f"알 수 없는 오류 코드: {code}")
    return ERROR_HTTP[code], {"error": {"code": code, "message": message}}


# --- 요청 검증 (명세 4.2) ---------------------------------------------------------------------
def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _check_bbox(b, where: str, errs: list[str]) -> None:
    if not (isinstance(b, (list, tuple)) and len(b) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in b)):
        errs.append(f"{where}.bbox 는 숫자 4개 [x1,y1,x2,y2]")
        return
    if not all(0 <= v <= 1 for v in b):
        errs.append(f"{where}.bbox 는 0~1 범위")


def validate_request(req: dict) -> list[str]:
    """400 INVALID_PARAMETER 대상 목록. 빈 리스트면 통과. 한도(413)·제한 시간(504)은 검사하지 않는다(미정)."""
    if not isinstance(req, dict):
        return ["요청 본문이 객체가 아님"]
    errs: list[str] = []
    stage = req.get("stage")
    if not isinstance(stage, str) or stage not in STAGES:
        errs.append(f"stage 는 {'/'.join(STAGES)} 중 하나")
        return errs
    for k, t, name in (("is_ir", bool, "boolean"), ("attempt", int, "integer")):
        v = req.get(k)
        if not isinstance(v, t) or (t is int and isinstance(v, bool)):
            errs.append(f"{k}({name}) 필수")

    if stage == "appearance":
        if not isinstance(req.get("dispatch_id"), str):
            errs.append("dispatch_id(string) 필수")
        targets = req.get("targets")
        if not isinstance(targets, list) or not targets:
            errs.append("targets[] 필수(1건 이상)")
        else:
            for i, t in enumerate(targets):
                if not isinstance(t, dict):
                    errs.append(f"targets[{i}] 가 객체가 아님")
                    continue
                if not isinstance(t.get("event_id"), str):
                    errs.append(f"targets[{i}].event_id(string) 필수")
                if not isinstance(t.get("type"), str) or t["type"] not in APPEARANCE_TYPES_EN:
                    errs.append(f"targets[{i}].type 은 {'/'.join(APPEARANCE_TYPES_EN)}")
                _check_clip(t.get("clip"), f"targets[{i}].clip", errs)
        if not isinstance(req.get("camera_id"), str):
            errs.append("camera_id(string) 필수")
        return errs

    if not isinstance(req.get("event_id"), str):
        errs.append("event_id(string) 필수")
    etype = req.get("type")
    if not isinstance(etype, str) or etype not in TYPE_EN_TO_KO:
        errs.append(f"type 은 {'/'.join(TYPE_EN_TO_KO)} 중 하나")
    elif stage == "clip" and etype not in CLIP_TYPES_EN:
        errs.append(f"clip 은 {'/'.join(CLIP_TYPES_EN)} 만")

    frames = req.get("frames")
    if not isinstance(frames, list) or not frames:
        errs.append("frames[] 필수(1장 이상)")
    else:
        if stage == "quick" and len(frames) != 1:
            errs.append("quick 은 frames 가 snapshot 1장")
        prev = None
        for i, f in enumerate(frames):
            if not isinstance(f, dict):
                errs.append(f"frames[{i}] 가 객체가 아님")
                continue
            ts = f.get("ts")
            if not _is_int(ts):
                errs.append(f"frames[{i}].ts(integer, epoch ms) 필수")
            else:
                if prev is not None and ts < prev:
                    errs.append(f"frames[{i}].ts 가 이전 프레임보다 앞섬(시간 역전)")
                prev = ts
            if stage == "quick" and not isinstance(f.get("image"), str):
                errs.append(f"frames[{i}].image 필수(quick)")  # 형식(base64/경로)은 미정이라 문자열 여부만
            objs = f.get("objects")
            if not isinstance(objs, list):
                errs.append(f"frames[{i}].objects[] 필수(없으면 빈 배열)")
                continue
            for j, o in enumerate(objs):
                if not isinstance(o, dict) or not _is_int(o.get("track_id")):
                    errs.append(f"frames[{i}].objects[{j}].track_id(integer) 필수")
                    continue
                _check_bbox(o.get("bbox"), f"frames[{i}].objects[{j}]", errs)

    if not _is_int(req.get("started_at")):
        errs.append("started_at(integer, epoch ms) 필수")
    if not _is_int(req.get("track_id")):
        errs.append("track_id(integer) 필수")
    if not isinstance(req.get("rule"), dict):
        errs.append("rule(object) 필수")
    if stage == "clip":
        if not _is_int(req.get("entered_at")):
            errs.append("entered_at(integer, epoch ms) 필수(clip)")
        _check_clip(req.get("clip"), "clip", errs)
        if not isinstance(req.get("camera_id"), str):
            errs.append("camera_id(string) 필수(clip)")
    return errs


def _check_clip(c, where: str, errs: list[str]) -> None:
    if not isinstance(c, dict) or not _is_int(c.get("start_ts")) or not _is_int(c.get("end_ts")):
        errs.append(f"{where}{{start_ts,end_ts}}(integer, epoch ms) 필수")
    elif c["start_ts"] >= c["end_ts"]:
        errs.append(f"{where}.start_ts 가 end_ts 보다 늦거나 같음(시간 역전)")


# --- 대상 bbox 찾기 (명세 4.2: frames[].objects 에서 track_id 로 대상을 찾는다) ------------------
def target_bbox(frame: dict, track_id: int):
    """프레임 objects 에서 track_id 의 bbox(0~1). 그 프레임에 없으면 None(값이 없으면 키를 빼지 않고 null)."""
    for o in frame.get("objects") or []:
        if o.get("track_id") == track_id:
            return o.get("bbox")
    return None


# --- 응답 조립 (명세 4.3) ---------------------------------------------------------------------
def relative_sec(ts_ms: int, first_ts_ms: int) -> float:
    """모델에 주는 클립 안 상대 초 (명세 4.5)."""
    return (ts_ms - first_ts_ms) / 1000.0


def timeline_to_ms(timeline, first_ts_ms: int) -> list[dict]:
    """모델이 낸 timeline[{t_sec, note}] -> 명세 응답 [{ts(epoch ms), note}]. 형식이 틀린 항목은 버리지 않고 ValueError."""
    out = []
    for i, it in enumerate(timeline or []):
        if not isinstance(it, dict) or not isinstance(it.get("note"), str):
            raise ValueError(f"timeline[{i}].note(string) 필요")
        if "ts" in it and _is_int(it["ts"]):
            ts = it["ts"]
        elif isinstance(it.get("t_sec"), (int, float)) and not isinstance(it["t_sec"], bool):
            ts = first_ts_ms + round(it["t_sec"] * 1000)
        else:
            raise ValueError(f"timeline[{i}] 에 ts 또는 t_sec 필요")
        out.append({"ts": ts, "note": it["note"]})
    return out


def enforce_clip_rules(j: dict) -> dict:
    """보장 규칙(명세 4.3): is_false_positive 가 true 이면 dispatch_needed 는 false."""
    if j.get("is_false_positive") is True:
        j["dispatch_needed"] = False
    return j


_QUICK_KEYS = ("is_person", "confidence", "summary")
_CLIP_KEYS = ("summary", "description", "action", "is_false_positive", "reasons", "appearance",
              "dispatch_needed", "confidence", "timeline", "needs_more_frames")


def build_response(req: dict, model_out: dict, *, model: str, prompt_version: str, latency_ms: float,
                   first_ts_ms: int | None = None) -> dict:
    """검증을 통과한 모델 출력 -> 단계별 응답(명세 4.3). 모든 단계에 stage, attempt, meta.
    model_out 은 core.validate_* 를 통과한 값이어야 한다. 값이 없는 필드는 키를 빼지 않고 null."""
    stage = req["stage"]
    resp: dict = {"stage": stage, "attempt": req.get("attempt", 1)}
    if stage == "appearance":
        resp["dispatch_id"] = req["dispatch_id"]
        resp["targets"] = [{"event_id": t.get("event_id"), "appearance": t.get("appearance")}
                           for t in model_out.get("targets", [])]
    else:
        resp["event_id"] = req["event_id"]
        keys = _QUICK_KEYS if stage == "quick" else _CLIP_KEYS
        for k in keys:
            resp[k] = model_out.get(k)
        if stage == "quick" and isinstance(resp["summary"], str):
            resp["summary"] = resp["summary"][:40]  # quick 은 40자 이내
        if stage == "clip":
            if first_ts_ms is None:
                raise ValueError("clip 응답에는 first_ts_ms(첫 프레임 ts)가 필요")
            resp["timeline"] = timeline_to_ms(model_out.get("timeline"), first_ts_ms)
            enforce_clip_rules(resp)
    resp["meta"] = {"model": model, "prompt_version": prompt_version, "latency_ms": round(latency_ms)}
    return resp
