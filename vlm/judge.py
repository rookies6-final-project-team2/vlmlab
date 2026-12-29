"""vlm/judge.py - 명세 4장 요청 1건 -> 판정 응답 1건. contract(검증·응답 조립) 와 core(프롬프트·호출) 를 잇는다.

HTTP 서버는 아니다. 서버가 이 함수를 불러 (HTTP 상태, 본문) 을 그대로 돌려주면 된다.

명세에서 [미정]인 것은 여기서 정하지 않고 호출하는 쪽이 넘긴다:
  - frames[].image 형식(base64/경로)           -> load_image(frame) -> bytes
  - clip 프레임 출처(MediaMTX Playback)·bbox 시간 정렬 -> frame_source(req) -> [(ts_ms, jpg_bytes, bbox|None), ...]
  - 제한 시간, max_tokens                       -> 필수 인자(기본값 없음)
appearance 는 형식·개인정보 범위가 미정이라 아직 연결하지 않는다(NotImplementedError).
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Callable

from vlm import contract, core


def _first_bbox(bboxes):
    return next((b for b in bboxes if b is not None), None)


def _failure(rec: dict) -> tuple[int, dict]:
    """run_stage 실패 기록 -> 명세 4.4 오류. 타임아웃 504, 규격 위반 422, 그 외(연결·HTTP 오류) 503."""
    err = rec.get("error") or ""
    if err.startswith("규격 위반") or "JSON 파싱" in err:
        return contract.error_body("OUTPUT_INVALID", err)
    if "Timeout" in err:
        return contract.error_body("TIMEOUT", err)
    return contract.error_body("MODEL_UNAVAILABLE", err or "모델 호출 실패")


def judge(req: dict, cfg: dict, *, load_image: Callable[[dict], bytes],
          frame_source: Callable[[dict], list] | None = None,
          timeout: float, quick_max_tokens: int, clip_max_tokens: int) -> tuple[int, dict]:
    """(HTTP 상태, 본문). cfg 는 core.make_cfg 형식 {"base","key","model"}."""
    errs = contract.validate_request(req)
    if errs:
        return contract.error_body("INVALID_PARAMETER", "; ".join(errs))
    stage = req["stage"]
    if stage == "appearance":
        raise NotImplementedError("appearance 는 형식·개인정보 범위가 명세에서 미정이라 아직 연결하지 않았다")

    etype = contract.TYPE_EN_TO_KO[req["type"]]
    ev, is_ir, track_id = req["event_id"], req["is_ir"], req["track_id"]
    a = SimpleNamespace(timeout=timeout)

    if stage == "quick":
        frame = req["frames"][0]
        bbox = contract.target_bbox(frame, track_id)
        if bbox is None:
            return contract.error_body("INVALID_PARAMETER", f"frames[0].objects 에 track_id={track_id} 없음")
        messages = core.build_quick([(frame["ts"], load_image(frame))], bbox, is_ir, ev)
        rec = core.run_stage(cfg, "quick", messages, quick_max_tokens, core.validate_quick, a)
        first_ts = frame["ts"]
    else:  # clip
        if frame_source is None:
            raise ValueError("clip 은 frame_source(녹화본에서 프레임을 받는 쪽)가 필요하다")
        got = frame_source(req)
        if not got:
            return contract.error_body("INVALID_PARAMETER", "clip 구간에서 프레임을 얻지 못함")
        frames = [(ts, jpg) for ts, jpg, _ in got]
        bboxes = [b for _, _, b in got]
        first_ts = frames[0][0]
        bbox0 = _first_bbox(bboxes)
        if bbox0 is None:
            return contract.error_body("INVALID_PARAMETER", f"clip 프레임 어디에도 track_id={track_id} 의 bbox 가 없음")
        started_rel = contract.relative_sec(req["started_at"], first_ts)
        messages = core.build_clip(frames, bbox0, is_ir, ev, etype, started_rel=started_rel,
                                   track_id=track_id, frame_bboxes=bboxes,
                                   # 값이 있을 때만 넘긴다(build_clip 을 바꿔 끼우는 러너는 rule 인자가 없다)
                                   **({"rule": req["rule"]} if core.rule_note(req["rule"]) else {}))
        rec = core.run_stage(cfg, "clip", messages, clip_max_tokens, core.validate_clip, a, first_ts)

    if not rec["ok"]:
        return _failure(rec)
    return 200, contract.build_response(req, rec["result"], model=cfg["model"], prompt_version=core.PROMPT_VERSION,
                                        latency_ms=rec["latency_ms"], first_ts_ms=first_ts)
