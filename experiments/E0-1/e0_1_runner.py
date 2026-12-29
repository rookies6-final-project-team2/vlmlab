#!/usr/bin/env python3
"""experiments/E0-1/e0_1_runner.py - E0-1: VLM 자체의 오탐 제거율·VLM 미탐률 (라벨 bbox 입력 기준, 이 레포 단독)

기준: 12/09 명세 8.4. 합격선은 미정(1/9)이라 판정하지 않고 분자/분모만 적는다.
  오탐 제거율 = (진짜 오탐 중 VLM 이 오탐으로 판정한 수) / (전체 진짜 오탐 수)
  VLM 미탐률 = (진짜 대상 중 VLM 이 오탐으로 판정한 수)   / (전체 진짜 대상 수)
  VLM 의 오탐 판정 = clip: is_false_positive=true, quick: is_person=false (8.4 '우선 확인할 이벤트 수'와 같은 기준).
  구간 판정(clip) 결과가 있으면 그것이 우선이고, clip 은 배회·쓰러짐만 부른다(침입은 quick 만).

입력: Sample2 근거 bbox(라벨), --dataset 으로 다각도 CCTV·CAUCAFall·CAVIAR, 선택적으로 --extra-csv(오탐 등 라벨을 따로 붙인 영상). 이 결과는 "라벨 bbox 입력 기준
(이상적 입력)"이다. 엔진 입력(E0-2)과 한 표에 섞지 않는다. datasets/ 는 읽기만 한다.

정하지 않은 것(명세 미정, 인자로 받는다): --window-sec(clip 길이 N).
--label-fps auto: 근거 frame_id 의 기준이 시점마다 30fps·15fps 로 섞여 있어 시점별로 판정한다(cctv_loader.view_fps).
  label-fps 로 만든 시각은 정답 이벤트 시각이 아니라 입력 구간을 잡는 위치일 뿐이다.

--mock 은 모델 호출만 가짜 응답으로 바꿔 배관(영상 읽기·요청 조립·판정·집계·저장)이 도는지 본다. mock 결과는 결과가 아니다.

--extra-csv 열: event_id,video,type(loitering|intrusion|fall),truth(진짜|오탐),started_sec,bbox(x1;y1;x2;y2 0~1),note
  video 는 --datasets-root 기준 상대 경로. bbox 는 영상 내내 같은 값으로 쓴다.

사용 예
  python experiments/E0-1/e0_1_runner.py --run-id e0-1-run01 --mock --label-fps auto --window-sec 3
  python experiments/E0-1/e0_1_runner.py --run-id e0-1-run02 --base http://127.0.0.1:8000/v1 --model qwen3-vl-4b --label-fps auto --window-sec 3

끊긴 run 이어하기: 서버·터널이 끊겨 중단되면(연결 실패 503·504 가 --max-consecutive-fail 번 연속이거나 Ctrl-C) 폴더에 calls.jsonl 과
  run_args.json 만 남는다(summary.csv·meta.json 은 끝에서 한 번만 씀). 서버를 다시 연 뒤 처음과 같은 인자에 --resume <그 폴더> 를 붙인다.
  끝난 (이벤트, 회차) 묶음은 건너뛰고 meta.json 의 resume 항목에 이어붙인 시각을 남긴다. 끝난 폴더나 인자가 다른 경우는 거부한다.
큐: --queue 설정목록.json (JSON 리스트, 항목 키는 인자 이름의 -를 _로: [{"run_id": "e0-1-run03", "model": "qwen3-vl-4b", "gpu": "0"}, ...]).
  위 인자가 모든 항목의 기본값이고 항목 값이 우선. 서버(/models)가 안 떠 있는 항목은 skipped 로 남기고 다음으로 넘어간다.
  진행은 results/<시각>_queue-<이름>/queue_state.json 에 기록하고, 같은 큐를 --queue 같은파일 --resume <큐 폴더> 로 이어 실행한다.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from vlm import contract, core, dataset, judge  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cctv_loader  # noqa: E402
import public_loader  # noqa: E402
import prompts  # noqa: E402

REAL_CALL_VLM = core.call_vlm  # --mock 이 바꾼 것을 다음 실행(큐 항목) 전에 되돌리기 위한 원본

BASE_TS_MS = 1_700_000_000_000  # 영상 0초에 대응하는 가짜 epoch ms (시각 계산용 기준, 의미 없음)
SUMMARY_COLS = ["event_id", "rep", "source", "type", "truth", "clip_called", "quick_http", "clip_http",
                "quick_is_person", "quick_confidence", "clip_is_false_positive", "clip_dispatch_needed",
                "clip_needs_more_frames", "clip_confidence", "vlm_says_fp", "decided_by", "clip_fallback", "clip_frames_sent", "clip_bbox_frames", "person_truth", "is_ir", "split", "edge3px", "error", "note"]


# --------------------------------------------------------------------------- 이벤트 목록
def git_rev():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return None


def dataset_fingerprint(root):
    """8.6 의 '데이터셋 버전': Sample2 라벨·영상 파일의 (상대 경로, 크기) 목록 해시. 파일은 읽지 않고 stat 만 한다."""
    import hashlib
    base = Path(root) / "Sample2"
    items = sorted((p.relative_to(base).as_posix(), p.stat().st_size) for p in base.rglob("*") if p.is_file())
    return {"dataset": "Sample2", "files": len(items), "sha1": hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]}


def sample2_events(root, label_fps):
    """Sample2 중 명세 유형(배회·침입)에 맞는 장면 x 시점 -> 이벤트. 정답은 라벨이 긍정(진짜)이다."""
    evs, skipped = [], []
    for s in dataset.scan_sample2(root):
        if s["type"] is None:
            continue  # 명세 유형 아님 또는 판단 보류
        label = dataset.load_json(s["label"])
        for view, video in s["videos"].items():
            eid = f"Sample2:{s['id']}:{view}"
            rows = dataset.evidence_boxes(label, view, label_fps=1.0)  # obj_id 확인용. 시각은 아래에서 다시 계산
            tids = {str(r["obj_id"]) for r in rows}
            if len(tids) != 1 or "," in next(iter(tids)):
                skipped.append({"event_id": eid, "reason": f"obj_id 가 하나가 아님: {sorted(tids)}"})
                continue
            info = dataset.video_info(video)
            fps = cctv_loader.view_fps(label, view, info["fps"], label_fps)
            if fps is None:
                skipped.append({"event_id": eid, "reason": cctv_loader.UNDECIDED})
                continue
            rows = dataset.evidence_boxes(label, view, label_fps=fps)
            boxes = [{"t_sec": r["t_sec"], "bbox": dataset.bbox_norm(r["bbox_px"], info["width"], info["height"])}
                     for r in rows]
            evs.append({"event_id": eid, "source": "Sample2", "type": s["type"], "truth": "진짜", "person_truth": True,
                        "video": video,
                        "boxes": boxes, "started_sec": boxes[0]["t_sec"], "track_id": int(next(iter(tids))),
                        "camera_id": view, "note": f"started_sec=첫 근거 frame_id/{fps:g} (입력 위치, 정답 시각 아님)"})
    return evs, skipped


def person_truth(truth, etype, given=None):
    """대상이 실제 사람인지의 정답. 진짜 이벤트는 사람, 침입·이탈 오탐은 사람 아님. 배회·쓰러짐 오탐은 사람이 앉는 등일 수 있어
    extra-csv 의 is_person 열(true/false)이 없으면 모름(None)."""
    if given:
        return given.strip().lower() == "true"
    if truth == "진짜":
        return True
    return False if etype in ("intrusion", "leaving") else None


def extra_events(csv_path, root):
    evs = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            bb = [float(x) for x in r["bbox"].split(";")]
            evs.append({"event_id": r["event_id"], "source": "extra", "type": r["type"], "truth": r["truth"],
                        "video": Path(root) / r["video"], "boxes": [{"t_sec": 0.0, "bbox": bb}],
                        "started_sec": float(r["started_sec"]), "track_id": 1, "camera_id": "c1",
                        "note": r.get("note", ""), "static_bbox": True,
                        "person_truth": person_truth(r["truth"], r["type"], r.get("is_person"))})
    return evs


# --------------------------------------------------------------------------- 판정
def judge_event(ev, a, cfg):
    """이벤트 1건 -> quick(항상) + clip(배회·쓰러짐만). 호출 단위 기록 리스트."""
    t0 = ev["started_sec"]
    q_frames = dataset.read_frames(ev["video"], t0, t0 + 1.0, 1.0, a.max_side)
    if not q_frames:
        return [{"stage": "quick", "http": None, "error": "프레임을 읽지 못함"}]
    # quick 의 bbox: 정적 박스면 그 값, 아니면 근거 박스 중 시각이 가장 가까운 것(보간하지 않음)
    box = min(ev["boxes"], key=lambda b: abs(b["t_sec"] - t0))["bbox"]
    started_ts = BASE_TS_MS + round(t0 * 1000)
    base_req = {"event_id": ev["event_id"], "type": ev["type"], "is_ir": ev.get("is_ir", False), "attempt": 1,
                "started_at": started_ts, "track_id": ev["track_id"], "rule": {}}
    jpgs = {"q": q_frames[0][1]}
    req_q = dict(base_req, stage="quick", frames=[{"ts": started_ts, "image": "q",
                 "objects": [{"track_id": ev["track_id"], "bbox": box}]}])
    out = []
    code, body = judge.judge(req_q, cfg, load_image=lambda f: jpgs[f["image"]], timeout=a.timeout,
                             quick_max_tokens=a.quick_max_tokens, clip_max_tokens=a.clip_max_tokens)
    out.append({"stage": "quick", "http": code, "response": body, "usage": _USAGE[:]})
    _USAGE.clear()

    if ev["type"] in contract.CLIP_TYPES_EN:
        etype_ko = contract.TYPE_EN_TO_KO[ev["type"]]
        # 명세 구간 시작 = max(entered_at-10초, started_at-30초), entered_at = started_at - 체류. 체류는 라벨에 없어
        # --dwell-sec 로 받고, 없으면 core 의 유형별 기본 체류(규칙 값 아님)를 쓴다. 요청 entered_at 도 같은 값으로 맞춘다.
        dwell = ev.get("dwell_sec", a.dwell_sec if a.dwell_sec is not None else core.DEFAULT_DWELL_SEC[etype_ko])
        pre = core.clip_pre_sec(dwell)
        start = max(t0 - pre, 0.0)
        end = t0 + a.window_sec
        boxes = ev["boxes"]
        if ev.get("static_bbox"):  # 정적 박스: 모든 프레임에 같은 값이 붙게 시각을 덮는다
            boxes = [{"t_sec": start + i * 0.25, "bbox": ev["boxes"][0]["bbox"]}
                     for i in range(int((end - start) / 0.25) + 1)]
        src_all = dataset.make_frame_source(ev["video"], boxes, base_ts_ms=BASE_TS_MS, fps=a.fps,
                                            max_side=a.max_side, tol_sec=a.tol_sec)
        # 서버의 이미지 수 한도(E4 스모크 값 16장)를 넘지 않게 균등 샘플링한다. 프레임 수는 명세 미정(7장)이라 러너 설정.
        sent = {}

        def src(req):
            got = core.uniform_sample(src_all(req), a.clip_frames)  # 명세 기본안: 균등 샘플링
            sent.update(n=len(got), box=sum(f[2] is not None for f in got))
            return got
        req_c = dict(base_req, stage="clip", entered_at=started_ts - round(dwell * 1000), camera_id=ev["camera_id"],
                     clip={"start_ts": BASE_TS_MS + round(start * 1000), "end_ts": BASE_TS_MS + round(end * 1000)},
                     frames=[{"ts": started_ts, "objects": [{"track_id": ev["track_id"], "bbox": box}]}])
        code, body = judge.judge(req_c, cfg, load_image=lambda f: b"", frame_source=src, timeout=a.timeout,
                                 quick_max_tokens=a.quick_max_tokens, clip_max_tokens=a.clip_max_tokens)
        out.append({"stage": "clip", "http": code, "response": body,
                    "window_sec": [round(start, 3), round(end, 3)], "dwell_sec": dwell, "usage": _USAGE[:],
                    "frames_sent": sent.get("n"), "bbox_frames": sent.get("box")})
        _USAGE.clear()
    return out


def mock_call_vlm(cfg, messages, max_tokens, timeout):
    """--mock: 모델 호출만 대체. 값은 가짜(항상 사람임·오탐 아님)라 결과가 아니다."""
    text = json.dumps({"is_person": True, "confidence": 0.5, "summary": "mock", "description": "mock",
                       "action": "mock", "is_false_positive": False, "dispatch_needed": True,
                       "needs_more_frames": False, "reasons": [], "appearance": None, "timeline": []},
                      ensure_ascii=False)
    return {"text": text, "total_ms": 1.0, "ttft_ms": 1.0, "prompt_tokens": None, "completion_tokens": None}


_USAGE: list[dict] = []  # call_vlm 1회마다 토큰·시간 (계약 응답에는 토큰이 없어 여기서 따로 모은다)


def record_usage(fn):
    def wrapped(cfg, messages, max_tokens, timeout):
        r = fn(cfg, messages, max_tokens, timeout)
        _USAGE.append({k: r.get(k) for k in ("prompt_tokens", "completion_tokens", "total_ms")})
        return r
    return wrapped


# --------------------------------------------------------------------------- 집계
def verdict(calls):
    """(VLM 의 오탐 판정 True/False/None, 근거 단계, quick_is_person, clip_fp). 구간 결과가 있으면 우선."""
    q = next((c for c in calls if c["stage"] == "quick" and c.get("http") == 200), None)
    c = next((c for c in calls if c["stage"] == "clip" and c.get("http") == 200), None)
    qp = q["response"].get("is_person") if q else None
    cf = c["response"].get("is_false_positive") if c else None
    if cf is not None:
        return cf, "clip", qp, cf
    if qp is not None:
        return (not qp), "quick", qp, cf
    return None, None, qp, cf


def rate(n, d):
    """분자/분모만 적는다(n 이 작아 비율 해석·합격선 판정을 하지 않는다). 분모 0 이면 산출 불가."""
    return f"{n}/{d}" if d else "산출 불가 (분모 0)"


# 유형별 오탐 판정 기준: 배회·쓰러짐 = clip is_false_positive(8.4 그대로), 침입·이탈 = quick is_person=false
# (명세 8.4 가 직접 정의하지 않는 E0-1 의 해석). 기준이 달라 한 비율로 합치지 않고 따로 집계한다.
BASIS = {"loitering": "clip is_false_positive", "fall": "clip is_false_positive",
         "intrusion": "quick is_person=false (명세 직접 정의 없음, E0-1 해석)",
         "leaving": "quick is_person=false (명세 직접 정의 없음, E0-1 해석)"}


def summarize_splits(rows, skipped, mock):
    """split(tune/eval)이 있으면 split 별로만 집계한다(합산하지 않음)."""
    splits = sorted({r.get("split") for r in rows if r.get("split")})
    if not splits:
        return summarize(rows, skipped, mock)
    return "\n\n".join(f"===== split={s} =====\n" + summarize(
        [r for r in rows if r.get("split") == s], [k for k in skipped if k.get("split") == s], mock) for s in splits)


def summarize(rows, skipped, mock):
    P = []
    public = sorted({r["source"] for r in rows} & {"CAUCAFall", "CAVIAR", "CAVIAR2", "GMNCSA24", "Charades", "MEVA", "MEVA-door", "MEVA-loiter", "MEVA-loiter-fp", "TeamFall"})
    fp = [r for r in rows if r["truth"] == "오탐"]
    tr = [r for r in rows if r["truth"] == "진짜"]
    P.append(f"E0-1 집계 ({'자동 생성 bbox 입력' if {'GMNCSA24', 'Charades', 'TeamFall'} & set(public) else '라벨 bbox 입력 기준, 이상적 입력'}). 합격선 미정이라 판정하지 않음.")
    # 2026-12-23 사용자 결정: 라벨 상자를 그대로 쓰는 데이터만 본 결과, 상자를 만들거나 유형을 가정한 데이터는 참고
    ref = {"GMNCSA24", "Charades", "CAVIAR2", "MEVA-door"} & set(public)
    team = "TeamFall" in public
    P.append("구분: 팀 평가셋(상자는 팀 탐지 모델 V3 자동 생성)" if team else "구분: 참고(본 결과에 넣지 않음. 상자 자동 생성 또는 유형 가정)" if ref else "구분: 본 결과(라벨 상자 입력)")
    if mock:
        P.append("※ --mock: 모델 응답이 가짜다. 아래 숫자는 배관 확인용이며 결과가 아니다.")
    P.append(f"이벤트 {len(rows)}건 (진짜 {len(tr)}, 오탐 {len(fp)}), 판정 실패 {sum(r['vlm_says_fp'] == '' for r in rows)}건, "
             f"제외 {len(skipped)}건")
    if "TeamFall" in public:
        P.append("데이터: 팀 쓰러짐 평가셋(AI Hub 와 CAUCAFall). 헷갈림·평범은 정답 라벨이 있는 실제 촬영 장면이며 엔진이 실제로 틀린 사례는 아니다. "
                 "다른 데이터의 결과와 한 표에 섞지 않는다.")
    elif public:
        P.append(f"데이터: {', '.join(public)} (공개 데이터). 오탐은 구성한 오탐이며 엔진이 실제로 틀린 사례가 아니다. "
                 "다른 데이터의 결과와 한 표에 섞지 않는다.")
    if "CAVIAR2" in public:
        P.append("CAVIAR2 이탈 입력은 상자가 화면 안에 온전히 있고 높이 20px·너비 10px 이상(임시값)인 마지막 프레임 / 선행 침입 조건 없이 이탈로 간주. 전부 진짜라 미탐률만 나온다. "
                 "cor·front 는 같은 사건의 다른 화각이라 건수가 사건 수가 아니다.")
    if "MEVA" in public:
        P.append("MEVA 쓰러짐 오탐은 일상 동작(앉기·줍기·내려놓기)이다. 상자는 라벨 그대로, 카메라·활동마다 상한을 두고 뽑았다.")
    if "MEVA-door" in public:
        P.append("MEVA 문 출입은 들어옴=침입, 나감=이탈로 간주한 규칙 해석이다(선행 조건 없음). 상자는 라벨 그대로.")
    if team:
        kinds = {}
        for x in fp:
            k = x["note"].replace("구성한 오탐. ", "").split("started 는 러너 가정. ")[-1].split(".")[0]
            v = kinds.setdefault(k, [0, 0])
            v[0] += x["vlm_says_fp"] is True or x["vlm_says_fp"] == "True"
            v[1] += 1
        P.append("팀 쓰러짐 평가셋: 상자는 팀 탐지 모델 V3 자동 생성(라벨 상자 아님). 헷갈림·평범은 실제 촬영 장면이다. 오탐 제거 내역: "
                 + ", ".join(f"{k} {a}/{b}" for k, (a, b) in sorted(kinds.items())))
        drawn = [x for x in rows if "사람이 그린 상자" in x["note"]]
        if drawn:
            real = [x for x in rows if x["truth"] == "진짜"]
            said = lambda xs: sum(x["vlm_says_fp"] is True or x["vlm_says_fp"] == "True" for x in xs)
            d_real = [x for x in drawn if x["truth"] == "진짜"]
            auto = [x for x in real if x not in d_real]
            P.append(f"사람이 그린 상자 이벤트 {len(drawn)}건(탐지 모델이 놓친 클립). 미탐: 사람 상자 {said(d_real)}/{len(d_real)}, "
                     f"자동 상자만 {said(auto)}/{len(auto)}")
        lost = [x for x in rows if "판정 시각 상자 없음" in x["note"]]
        if lost:
            real = [x for x in lost if x["truth"] == "진짜"]
            miss = sum(x["vlm_says_fp"] is True or x["vlm_says_fp"] == "True" for x in real)
            P.append(f"판정 시각에 탐지 상자가 없어 가장 가까운 상자를 쓴 이벤트 {len(lost)}건(진짜 {len(real)}, 그중 미탐 {miss}). "
                     "엔진이라면 이벤트가 안 만들어졌을 수 있다.")
    if "MEVA-loiter-fp" in public:
        P.append("MEVA 배회 구성 오탐: 다른 사람 ID 이어 붙이기(switch), 차량, 고정 물체, 빈 배경 상자. 엔진이 실제로 틀린 사례가 아니다. 오탐 기준(사람 아님·같은 사람 아님)은 명세에 없는 임시 기준.")
    if "MEVA-loiter" in public:
        P.append("MEVA 배회는 사람 트랙 30초 이상(엔진 예시값, 확정 아님), 구역은 화면 전체(임시). 정상 대기 여부는 따지지 않았다. 전부 진짜라 미탐률만 나온다.")
    if "Charades" in public:
        P.append("Charades 는 bbox 라벨이 없어 자동 생성 bbox(yolo11n, 프레임마다 가장 큰 사람)를 썼다. 이탈은 문 지나가기를 "
                 "이탈로 간주한 것이며 선행 침입 조건이 없다. 영상 재배포 금지(학술·비영리).")
    if "GMNCSA24" in public:
        P.append("GMNCSA24 는 bbox 라벨이 없어 자동 생성 bbox(yolo11n)를 썼다(라벨 bbox 입력 기준이 아님). 눕기는 대부분 침대 위라 "
                 "바닥에 눕는 경우보다 쉬울 수 있다(자세는 summary.csv 의 note).")
    P.append("유형별로 따로 집계한다(판정 기준이 달라 합치지 않음). 판정 실패는 분모에만 포함.")
    P.append("")
    P.append("| 유형 | 오탐 판정 기준 | 오탐 제거율 (분자/분모) | VLM 미탐률 (분자/분모) |")
    P.append("|---|---|---|---|")
    for t in contract.TYPE_EN_TO_KO:
        g = [r for r in rows if r["type"] == t]
        if not g:
            continue
        gf, gt = [r for r in g if r["truth"] == "오탐"], [r for r in g if r["truth"] == "진짜"]
        P.append(f"| {contract.TYPE_EN_TO_KO[t]} | {BASIS[t]} | {rate(sum(r['vlm_says_fp'] is True for r in gf), len(gf))} "
                 f"| {rate(sum(r['vlm_says_fp'] is True for r in gt), len(gt))} |")
    P.append("")
    P.append("| 유형 | 진짜 | 오탐 | 근거 clip | 근거 quick |")
    P.append("|---|---|---|---|---|")
    for t in contract.TYPE_EN_TO_KO:
        g = [r for r in rows if r["type"] == t]
        P.append(f"| {contract.TYPE_EN_TO_KO[t]} | {sum(r['truth'] == '진짜' for r in g)} | "
                 f"{sum(r['truth'] == '오탐' for r in g)} | {sum(r['decided_by'] == 'clip' for r in g)} | "
                 f"{sum(r['decided_by'] == 'quick' for r in g)} |")
    failed = [r for r in rows if r["vlm_says_fp"] == ""]
    if failed:
        P.append("")
        P.append("판정 실패: " + "; ".join(f"{r['event_id']} ({str(r['error'])[:80]})" for r in failed))
    fallback = [r for r in rows if r["clip_fallback"]]
    if fallback:
        P.append("")
        P.append(f"clip 실패 -> quick 판정으로 대체 {len(fallback)}건(위 배회·쓰러짐 지표에 quick 기준이 섞임): "
                 + "; ".join(f"{r['event_id']} ({str(r['error'])[:80]})" for r in fallback))
    P.append("")
    P.append("| 유형 | is_person 정확도 (quick, 분자/분모) | 사람 정답 모름(제외) |")
    P.append("|---|---|---|")
    for t in contract.TYPE_EN_TO_KO:
        g = [r for r in rows if r["type"] == t]
        if not g:
            continue
        known = [r for r in g if r["person_truth"] != ""]
        P.append(f"| {contract.TYPE_EN_TO_KO[t]} | {rate(sum(r['quick_is_person'] == r['person_truth'] for r in known), len(known))} "
                 f"| {len(g) - len(known)} |")
    edged = [r for r in rows if r.get("edge3px") in (True, False)]
    if edged:
        P.append("")
        P.append("| 이탈 입력 상자(3px 는 총괄 제안 임시 기준) | VLM 미탐률 (분자/분모) | is_person 정확도 (분자/분모) |")
        P.append("|---|---|---|")
        for flag, name in ((True, "가장자리 3px 이내"), (False, "3px 이내 아님")):
            g = [r for r in edged if r["edge3px"] is flag]
            known = [r for r in g if r["person_truth"] != ""]
            P.append(f"| {name} | {rate(sum(r['vlm_says_fp'] is True for r in g), len(g))} | "
                     f"{rate(sum(r['quick_is_person'] == r['person_truth'] for r in known), len(known))} |")
    if any(r.get("is_ir") for r in rows):
        P.append("")
        P.append("| 영상 | 유형 | 오탐 제거율 (분자/분모) | VLM 미탐률 (분자/분모) |")
        P.append("|---|---|---|---|")
        for ir, name in ((False, "컬러"), (True, "IR(흑백)")):
            for t in contract.TYPE_EN_TO_KO:
                g = [r for r in rows if r["type"] == t and bool(r.get("is_ir")) is ir]
                if not g:
                    continue
                gf, gt = [r for r in g if r["truth"] == "오탐"], [r for r in g if r["truth"] == "진짜"]
                P.append(f"| {name} | {contract.TYPE_EN_TO_KO[t]} | {rate(sum(r['vlm_says_fp'] is True for r in gf), len(gf))} "
                         f"| {rate(sum(r['vlm_says_fp'] is True for r in gt), len(gt))} |")
    if len(skipped) > 20:
        reasons = {}
        for s in skipped:
            reasons[s["reason"].split(":")[0]] = reasons.get(s["reason"].split(":")[0], 0) + 1
        P.append("")
        P.append("제외한 이벤트(사유별 건수, 목록은 meta.json): " + ", ".join(f"{k} {v}" for k, v in reasons.items()))
    elif skipped:
        P.append("")
        P.append("제외한 이벤트: " + "; ".join(f"{s['event_id']} ({s['reason']})" for s in skipped))
    return "\n".join(P)


# --------------------------------------------------------------------------- main
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", default=None, help="결과 폴더 이름에 쓰임. 단계 이름을 앞에 붙인다(e0-1-run01)")
    ap.add_argument("--mock", action="store_true", help="모델 호출을 가짜로 대체(배관 점검, 결과 아님)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1", help="OpenAI 호환 /v1 (SSH 터널 -L 8000)")
    ap.add_argument("--model", default=None, help="서빙 모델 이름(--mock 이 아니면 필수)")
    ap.add_argument("--key", default=None)
    ap.add_argument("--datasets-root", default=str(ROOT / "datasets"), help="datasets/ 위치 (읽기만 함)")
    ap.add_argument("--extra-csv", default=None, help="오탐 등 라벨을 따로 붙인 영상 목록 (열은 위 설명)")
    ap.add_argument("--label-fps", type=lambda v: v if v == "auto" else float(v), default=None,
                    help="근거 frame_id 의 fps. auto = 시점마다 판정하고 판정 못 하는 시점은 제외(권장). 숫자면 모든 시점에 같은 값")
    ap.add_argument("--window-sec", type=float, default=None, help="clip 구간 길이 N초 (E7 에서 정함, 미정)")
    ap.add_argument("--fps", type=float, default=1.0, help="clip 프레임 추출 fps (러너 설정, 명세 값 아님)")
    ap.add_argument("--max-side", type=int, default=640, help="이미지 긴 변 (러너 설정, E5 에서 정함)")
    ap.add_argument("--clip-frames", type=int, default=8,
                    help="clip 에 보낼 프레임 수(균등 샘플링). 명세 미정, 러너 설정(E4 러너 기본과 같음)")
    ap.add_argument("--dwell-sec", type=float, default=None,
                    help="대상 체류 시간(초) = started_at - entered_at. 라벨에 없다. 없으면 core 의 유형별 기본값 사용(규칙 값 아님)")
    ap.add_argument("--model-revision", default=None, help="모델 리비전 해시(8.6 기록 항목)")
    ap.add_argument("--precision", default=None, help="연산 정밀도(예: BF16, 8.6 기록 항목)")
    ap.add_argument("--serving-image", default=None, help="서빙 이미지 태그·옵션(8.6 기록 항목)")
    ap.add_argument("--tol-sec", type=float, default=1.0, help="근거 bbox 를 프레임에 붙일 허용 시각 차")
    ap.add_argument("--quick-max-tokens", type=int, default=120)
    ap.add_argument("--clip-max-tokens", type=int, default=900)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--repeat", type=int, default=1,
                    help="같은 입력을 몇 번 부를지(서버 비결정성 기준선용, 미정이라 기본 1). 집계 표는 1회차만 쓴다")
    ap.add_argument("--gpu", default=None, help="서버가 쓴 GPU(번호나 UUID). 서버를 띄운 실행부터 적는다(GPU 지정 규칙)")
    ap.add_argument("--serving-note", default=None,
                    help="서버 조건 메모(예: 추측 디코딩 옵션 유무, 컨테이너 이름). meta.json 에 그대로 기록")
    ap.add_argument("--results-root", default=str(ROOT / "experiments" / "E0-1" / "results"))
    ap.add_argument("--dataset", choices=["sample2", "cctv", "caucafall", "caviar", "caviar-leaving", "gmncsa", "charades", "meva", "meva-door", "meva-loiter", "meva-loiter-fp", "team-fall"], default="sample2",
                    help="입력 데이터. cctv = 다각도 CCTV 생활안전(AI Hub), caucafall·caviar = 공개 데이터(구성한 오탐 포함)")
    ap.add_argument("--cauca-root", default=None, help="CAUCAFall 을 푼 폴더(Subject.* 를 품은 곳, 읽기만 함)")
    ap.add_argument("--gmncsa-root", default=None, help="GMNCSA24-FO 폴더(samples.json, data/. 읽기만 함)")
    ap.add_argument("--team-root", default=None, help="팀 평가셋의 '구간판정_쓰러짐' 폴더(manifest.csv. 읽기만 함)")
    ap.add_argument("--team-boxes", default=None, help="team-fall: 자동 생성 상자 JSON(평가셋 밖). 없으면 --yolo-model 로 만든다. E0-1·E1 이 같은 파일을 쓴다")
    ap.add_argument("--team-human-boxes", default=None, help="team-fall: 탐지가 놓친 클립에 사람이 그린 상자 JSON(draw_boxes.py 결과)")
    ap.add_argument("--meva-root", default=None, help="MEVA 폴더(videos/, repo/. 읽기만 함)")
    ap.add_argument("--per-camera", type=int, default=None, help="meva: 카메라·활동마다 최대 건수(러너 설정). 기본 meva=10, door·loiter=상한 없음")
    ap.add_argument("--charades-root", default=None, help="Charades 폴더(charades_selected.csv, videos/. 읽기만 함)")
    ap.add_argument("--yolo-model", default=None, help="gmncsa·charades: bbox 를 만들 탐지 모델 파일(yolo11n.pt)")
    ap.add_argument("--caviar-root", default=None, help="CAVIARDATA1 폴더(caviar-leaving 이면 CAVIARDATA2. 읽기만 함). --video-cache 도 필요")
    ap.add_argument("--cctv-root", default=None, help="다각도 데이터의 '2.데이터(NIA)' 폴더(읽기만 함)")
    ap.add_argument("--cctv-split", choices=["Training", "Validation"], default="Training",
                    help="Training = 프롬프트 튜닝용(평가용과 10분 이내 촬영 제외), Validation = 평가용(프롬프트 확정 뒤에)")
    ap.add_argument("--video-cache", default=None, help="zip 안의 영상을 풀거나 CAVIAR 영상을 다시 저장할 임시 폴더(원본 밖)")
    ap.add_argument("--limit", type=int, default=None, help="cctv: 유형별로 앞(장면 ID 순)에서 쓸 장면 수. caucafall: 동작별 피험자 수. caviar: 유형·정답별 장면 수")
    ap.add_argument("--split", choices=["tune", "eval"], default=None,
                    help="tune(프롬프트 조정용) 또는 eval(최종 1회)만 실행. 분할이 있는 데이터(caucafall·charades)만")
    ap.add_argument("--loiter-review", default=None, help="meva-loiter-fp: review_loiter.py 의 판정 JSON. 'fp' 로 확인한 것만 쓴다")
    ap.add_argument("--prompt-version", default=None, help="prompts.py 의 프롬프트 이름(없으면 공용 기본)")
    ap.add_argument("--resume", default=None, metavar="RUN_DIR",
                    help="끝나지 않은 run 폴더(summary.csv·meta.json 없음)를 이어서 실행. 처음과 같은 인자를 다시 줘야 하고 다르면 거부. "
                         "끝난 (이벤트, 회차) 묶음은 건너뛰고, 연결 실패(503·504)나 덜 쓰인 묶음은 다시 부름. --queue 와 함께면 큐 폴더")
    ap.add_argument("--queue", default=None, metavar="QUEUE_JSON",
                    help="설정 목록 파일(JSON 리스트, 항목은 인자 이름에서 -를 _로 바꾼 키: run_id, base, model, gpu 등)을 순서대로 실행. "
                         "위 인자는 모든 항목의 기본값이고 항목 값이 우선. 서버(/models)가 응답하지 않는 항목은 건너뛰고 기록")
    ap.add_argument("--max-consecutive-fail", type=int, default=5,
                    help="연결 실패(503·504)가 이만큼 연달아 나오면 중단(서버·터널이 끊긴 것으로 봄). 0 이면 끝까지. 중단하면 --resume 으로 이어감")
    return ap


TRANSIENT = (503, 504)  # 연결 실패(MODEL_UNAVAILABLE)·시간 초과(TIMEOUT): 이어하기 때 다시 부른다
NO_SAVE = ("resume", "queue", "key", "max_consecutive_fail", "results_root")  # run_args.json 에 넣지 않는 인자


class Interrupted(Exception):
    pass


def now_s():
    return datetime.now().isoformat(timespec="seconds")


def make_row(ev, rep, calls):
    v, by, qp, cf = verdict(calls)
    g = lambda s: next((c.get("http") for c in calls if c["stage"] == s), "")  # noqa: E731
    qr = next((c["response"] for c in calls if c["stage"] == "quick" and c.get("http") == 200), {})
    cr = next((c["response"] for c in calls if c["stage"] == "clip" and c.get("http") == 200), {})
    nz = lambda x: "" if x is None else x  # noqa: E731
    return {"event_id": ev["event_id"], "rep": rep, "source": ev["source"], "type": ev["type"],
            "truth": ev["truth"], "clip_called": any(c["stage"] == "clip" for c in calls),
            "quick_http": g("quick"), "clip_http": g("clip"), "quick_is_person": nz(qp),
            "quick_confidence": nz(qr.get("confidence")), "clip_is_false_positive": nz(cf),
            "clip_dispatch_needed": nz(cr.get("dispatch_needed")),
            "clip_needs_more_frames": nz(cr.get("needs_more_frames")),
            "clip_confidence": nz(cr.get("confidence")),
            "vlm_says_fp": nz(v), "decided_by": by or "",
            "clip_fallback": by == "quick" and any(c["stage"] == "clip" for c in calls),
            "clip_frames_sent": nz(next((c.get("frames_sent") for c in calls if c["stage"] == "clip"), None)),
            "clip_bbox_frames": nz(next((c.get("bbox_frames") for c in calls if c["stage"] == "clip"), None)),
            "person_truth": nz(ev.get("person_truth")),
            "is_ir": ev.get("is_ir", False),
            "split": ev.get("split", ""),
            "edge3px": ev.get("edge3px", ""),
            "error": "; ".join(f"{c['stage']}: {c.get('error') or c['response'].get('error', c['response'])}"
                               for c in calls if c.get("http") != 200),
            "note": ev["note"]}


def prepare_resume(out, saved):
    """끝나지 않은 run 폴더만 이어 쓴다. 인자가 처음과 같은지 확인하고, 끝까지 기록된 (이벤트, 회차) 묶음만 남긴다.
    마지막 줄이 깨졌거나 묶음이 덜 쓰였거나 연결 실패(503·504)가 섞인 묶음은 버리고 다시 부른다."""
    for need in ("run_args.json", "calls.jsonl"):
        if not (out / need).exists():
            sys.exit(f"--resume: {out} 에 {need} 가 없습니다(이 러너가 만든 run 폴더가 아님)")
    for fin in ("summary.csv", "meta.json"):
        if (out / fin).exists():
            sys.exit(f"--resume: {out} 는 이미 끝난 run 입니다({fin} 있음). 끝난 폴더는 수정하지 않습니다")
    old = json.loads((out / "run_args.json").read_text(encoding="utf-8"))
    new = json.loads(json.dumps(saved))
    diff = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    if diff:
        sys.exit("--resume: 처음 실행과 인자가 다릅니다: "
                 + ", ".join(f"{k} (처음 {old.get(k)!r} / 지금 {new.get(k)!r})" for k in diff if k != "event_ids")
                 + (" [이벤트 목록 다름]" if "event_ids" in diff else ""))
    recs, bad = [], 0
    for ln in (out / "calls.jsonl").read_text(encoding="utf-8").split("\n"):
        if not ln.strip():
            continue
        try:
            recs.append(json.loads(ln))
        except ValueError:
            bad += 1
    groups = {}
    for r in recs:
        groups.setdefault((r["event_id"], r["rep"]), []).append(r)
    done, keep, d_incomplete, d_transient = {}, set(), 0, 0
    for key, rs in groups.items():
        if not rs[-1].get("group_end"):
            d_incomplete += 1
        elif any(r.get("http") in TRANSIENT for r in rs):
            d_transient += 1
        else:
            keep.add(key)
            done[key] = [{k: v for k, v in r.items() if k not in ("event_id", "rep", "group_end")} for r in rs]
    if d_incomplete or d_transient or bad:
        tmp = out / "calls.jsonl.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for r in recs:
                if (r["event_id"], r["rep"]) in keep:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, out / "calls.jsonl")
    info = {"at": now_s(), "reused_groups": len(done), "dropped_incomplete": d_incomplete,
            "dropped_transient": d_transient, "bad_lines": bad}
    with open(out / "resume_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(info, ensure_ascii=False) + "\n")
    return done, info


def run_one(a, on_start=None):
    """설정 1개를 실행한다. 반환 (상태, 폴더): 상태는 done | interrupted(연결 실패 연속) | stopped(Ctrl-C). 끝나야만 summary.csv·meta.json 을 쓴다."""
    prompts.apply(a.prompt_version)
    if a.dataset == "cctv":
        evs, skipped = cctv_loader.events(a.cctv_root, a.cctv_split, a.label_fps, a.video_cache, a.limit,
                                          forbidden=[ROOT / "datasets", a.datasets_root, a.cctv_root])
    elif a.dataset == "caucafall":
        evs, skipped = public_loader.cauca_events(a.cauca_root, a.limit)
    elif a.dataset == "gmncsa":
        evs, skipped = public_loader.gmncsa_events(a.gmncsa_root, public_loader.yolo_detector(a.yolo_model),
                                                    a.window_sec, a.limit)
    elif a.dataset == "team-fall":
        if not a.team_root or not a.team_boxes:
            raise SystemExit("team-fall 은 --team-root 와 --team-boxes 가 필요합니다")
        if not Path(a.team_boxes).is_file():
            public_loader.build_team_boxes(a.team_root, a.yolo_model, a.team_boxes)
        evs, skipped = public_loader.team_fall_events(a.team_root, a.team_boxes, a.limit, a.team_human_boxes)
    elif a.dataset == "meva-loiter-fp":
        if a.window_sec is None:
            raise SystemExit("meva-loiter-fp 는 --window-sec 이 필요합니다")
        evs, skipped = public_loader.meva_loiter_fp(a.meva_root, a.window_sec, public_loader.yolo_all(a.yolo_model), a.limit)
    elif a.dataset.startswith("meva"):
        evs, skipped = public_loader.meva_events(a.meva_root, {"meva": "fp", "meva-door": "door", "meva-loiter": "loiter"}[a.dataset], a.per_camera, a.limit,
                                                public_loader.yolo_all(a.yolo_model) if a.dataset == "meva-door" else None)
    elif a.dataset == "charades":
        evs, skipped = public_loader.charades_events(a.charades_root, public_loader.yolo_detector(a.yolo_model, "area"),
                                                     a.window_sec, a.limit)
    elif a.dataset == "caviar-leaving":
        cctv_loader.check_cache(a.video_cache, [ROOT / "datasets", a.datasets_root, a.caviar_root])
        evs, skipped = public_loader.leaving_events(a.caviar_root, a.video_cache, a.limit)
    elif a.dataset == "caviar":
        if a.video_cache:
            cctv_loader.check_cache(a.video_cache, [ROOT / "datasets", a.datasets_root, a.caviar_root])
        evs, skipped = public_loader.caviar_events(a.caviar_root, a.video_cache, a.dwell_sec, a.limit)
    else:
        evs, skipped = sample2_events(a.datasets_root, a.label_fps)
    if a.extra_csv:
        evs += extra_events(a.extra_csv, a.datasets_root)
    if a.split:
        evs = [e for e in evs if e.get("split") == a.split]
        skipped = [s for s in skipped if s.get("split", a.split) == a.split]
    if a.loiter_review:
        verdicts = json.loads(Path(a.loiter_review).read_text(encoding="utf-8"))
        skipped += [{"event_id": e["event_id"], "split": e.get("split", ""),
                     "reason": f"눈 검수: {verdicts.get(e['event_id'], '미검수')}"} for e in evs if verdicts.get(e["event_id"]) != "fp"]
        evs = [e for e in evs if verdicts.get(e["event_id"]) == "fp"]
    if not evs:
        sys.exit("이벤트가 없습니다")
    core.call_vlm = record_usage(mock_call_vlm if a.mock else REAL_CALL_VLM)
    _USAGE.clear()  # 큐에서 앞 항목의 mock 이 남지 않게 매번 정한다
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}
    saved = {k: v for k, v in vars(a).items() if k not in NO_SAVE}
    saved["event_ids"] = [e["event_id"] for e in evs]

    done = {}
    if a.resume:
        out = Path(a.resume)
        done, ri = prepare_resume(out, saved)
        print(f"[resume] {out.name}: 끝난 묶음 {ri['reused_groups']}개 재사용, 다시 부름: 덜 쓰임 "
              f"{ri['dropped_incomplete']}, 연결 실패 {ri['dropped_transient']}")
    else:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        out = Path(a.results_root) / f"{stamp}_{a.run_id}"
        out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다
        (out / "run_args.json").write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out / "calls.jsonl").touch()
    if on_start:
        on_start(out)

    rows, t_start, streak = [], time.time(), 0
    try:
        with open(out / "calls.jsonl", "a", encoding="utf-8") as f:
            for rep in range(1, a.repeat + 1):
                for ev in evs:
                    key = (ev["event_id"], rep)
                    reused = key in done
                    if reused:
                        calls = done[key]
                    else:
                        try:
                            calls = judge_event(ev, a, cfg)
                        except Exception as e:  # 한 이벤트의 실패가 전체를 멈추지 않게
                            calls = [{"stage": "quick", "http": None, "error": f"{type(e).__name__}: {e}"}]
                        recs = [{"event_id": ev["event_id"], "rep": rep, **c} for c in calls]
                        recs[-1]["group_end"] = True  # 이 표시가 있어야 --resume 이 끝난 묶음으로 본다
                        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs))
                        f.flush()
                        os.fsync(f.fileno())
                        streak = streak + 1 if any(c.get("http") in TRANSIENT for c in calls) else 0
                    rows.append(make_row(ev, rep, calls))
                    g = lambda s: next((c.get("http") for c in calls if c["stage"] == s), "")  # noqa: E731
                    print(f"[rep {rep}] {ev['event_id']}: quick={g('quick')} clip={g('clip')} -> "
                          f"vlm_says_fp={rows[-1]['vlm_says_fp']}{' (재사용)' if reused else ''}")
                    if a.max_consecutive_fail and streak >= a.max_consecutive_fail:
                        raise Interrupted(f"연결 실패(503·504)가 {streak}건 연속")
    except (Interrupted, KeyboardInterrupt) as e:
        print(f"\n중단: {str(e) or '사용자 중단'}. 지금까지 기록은 {out / 'calls.jsonl'} 에 남아 있습니다. "
              f"서버·터널을 다시 연 뒤 같은 인자에 --resume \"{out}\" 를 붙여 이어 실행하세요.")
        return ("stopped" if isinstance(e, KeyboardInterrupt) else "interrupted"), out

    with open(out / "summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLS)
        w.writeheader()
        w.writerows(rows)
    text = summarize_splits([r for r in rows if r["rep"] == 1], skipped, a.mock)
    if a.repeat > 1:
        text += f"\n(반복 {a.repeat}회: 위 집계는 1회차만. 반복 간 비교는 compare_runs.py)"
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    log = out / "resume_log.jsonl"
    resume_meta = {"resumed": bool(a.resume),
                   "log": [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
                   if log.exists() else [],
                   "note": "--resume 으로 이어 쓴 run 이면 log 에 이어붙인 시각과 재사용·다시 부른 묶음 수가 있다. "
                           "elapsed_sec 은 마지막 실행분만의 시간"}
    meta = {"experiment": "E0-1", "run_id": a.run_id, "mock": a.mock, "git_rev": git_rev(),
            "input_kind": ("자동 생성 bbox(yolo11n) 입력" if a.dataset in ("gmncsa", "charades") else "라벨 bbox 입력 기준(이상적 입력)"),
            "fp_kind": "구성한 오탐(엔진이 실제로 틀린 사례가 아님)" if a.dataset in ("caucafall", "caviar", "caviar-leaving", "gmncsa", "charades", "meva", "meva-door", "meva-loiter", "meva-loiter-fp", "team-fall") else None, "model": cfg["model"], "base": a.base,
            "prompt_version": core.PROMPT_VERSION,
            "datasets": [{"sample2": "Sample2", "cctv": f"cctv-{a.cctv_split}", "caucafall": "CAUCAFall", "caviar": "CAVIAR", "caviar-leaving": "CAVIARDATA2-leaving", "gmncsa": "GMNCSA24-FO", "charades": "Charades", "meva": "MEVA", "meva-door": "MEVA-door", "meva-loiter": "MEVA-loiter", "meva-loiter-fp": "MEVA-loiter-fp", "team-fall": "TeamFall"}[a.dataset]] + (["extra-csv"] if a.extra_csv else []),
            "limit": a.limit, "split": a.split,
            "label_fps": a.label_fps,
            "label_fps_note": None if a.dataset in ("caucafall", "caviar", "caviar-leaving", "gmncsa", "charades", "meva", "meva-door", "meva-loiter", "meva-loiter-fp", "team-fall") else ("auto: 시점마다 근거 문장의 프레임 범위(양 끝 ±1 프레임)로 영상 fps 또는 그 절반을 판정, 못 하는 시점은 제외(명세에 없는 방법). "
                               if a.label_fps == "auto" else "모든 시점에 같은 값을 씀(시점마다 기준이 섞여 있어 일부 bbox 시각이 틀릴 수 있음). ")
                              + "frame_id 의 fps 는 제공처 문서로 확인하지 못함. 입력 구간 위치에만 사용, 정답 시각 아님. "
                              + {"sample2": "Sample2 영상 6개의 메타는 30fps", "cctv": "받은 영상의 fps 메타와 대조 필요"}.get(a.dataset, "이 데이터는 frame_id 를 쓰지 않음(영상 fps 사용)"),
            "dataset_version": (dataset_fingerprint(a.datasets_root) if a.dataset == "sample2"
                                else cctv_loader.fingerprint(a.cctv_root, a.cctv_split) if a.dataset == "cctv"
                                else public_loader.fingerprint(a.cauca_root, "CAUCAFall") if a.dataset == "caucafall"
                                else public_loader.fingerprint(a.team_root, "team-fall") if a.dataset == "team-fall"
                                else public_loader.fingerprint(a.meva_root, "MEVA") if a.dataset.startswith("meva")
                                else public_loader.fingerprint(a.charades_root, "charades") if a.dataset == "charades"
                                else public_loader.fingerprint(a.gmncsa_root, "GMNCSA24-FO") if a.dataset == "gmncsa"
                                else public_loader.fingerprint(a.caviar_root, "CAVIARDATA2" if a.dataset == "caviar-leaving" else "CAVIARDATA1")),
            "model_revision": a.model_revision, "precision": a.precision, "serving_image": a.serving_image,
            "clip_frames": a.clip_frames, "dwell_sec": a.dwell_sec, "loiter_review": a.loiter_review,
            "team_boxes": public_loader.team_box_info(a.team_boxes) if a.dataset == "team-fall" else None,
            "team_human_boxes": a.team_human_boxes if a.dataset == "team-fall" else None,
            "assumptions": {"clip_sampling": "균등 샘플링(core.uniform_sample). bbox 없는 프레임은 '대상 bbox 없음'",
                            "rule_values": "hold_ms 2000, min_ms 1000, dwell_ms 30000: 판정 정의서의 임시·예시값(미확정)",
                            "is_ir": "CAUCAFall 은 첫 프레임 평균 채도 25 미만이면 true, 그 밖은 false", "rule": "{} (엔진 규칙 값 없음, 공용 코드가 프롬프트에 쓰지 않음)",
                            "dwell": "이벤트에 dwell_sec 이 있으면 그 값(데이터 로더가 판정 시각에 맞춰 넣음), 없으면 --dwell-sec 또는 core.DEFAULT_DWELL_SEC(규칙 값 아님). 이벤트별 값은 calls.jsonl 의 dwell_sec",
                            "quick_frame": "started_sec 시점 프레임 1장, 가장 가까운 근거 bbox(보간 안 함)",
                            "prompt": "core.PROMPT_VERSION 은 mock 단계 프롬프트(튜닝 전)"},
            "judgement_basis": BASIS,
            "judgement_basis_note": "배회·쓰러짐은 8.4 그대로(clip is_false_positive, clip 결과 우선). 침입·이탈의 quick is_person=false "
                                    "는 8.4 가 직접 정의하지 않는 E0-1 의 해석이라 유형별로 따로 집계하고 한 비율로 합치지 않는다. 최종 확인은 사용자",
            "window_sec": a.window_sec, "window_sec_note": "임시. 명세에 확정값 없음, E7 에서 3/5/10초 비교 후 확정(adopted.yaml 제안 3)", "fps": a.fps, "max_side": a.max_side, "tol_sec": a.tol_sec,
            "max_tokens": {"quick": a.quick_max_tokens, "clip": a.clip_max_tokens}, "timeout": a.timeout,
            "resume": resume_meta, "n_events": len(evs), "repeat": a.repeat, "gpu": a.gpu, "serving_note": a.serving_note,
            "n_rows(이벤트 x 반복)": len(rows), "skipped": skipped, "elapsed_sec": round(time.time() - t_start, 1),
            "note": "합격선 미정이라 판정하지 않음. GPU 는 5080(호스트 0번)만 지정(gpu=all 금지), 서버 설정은 --serving-note·사용자가 확인해 기록"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")
    return "done", out


# --------------------------------------------------------------------------- 큐 모드
def server_up(base):
    """OpenAI 호환 /models 가 200 이면 떠 있다고 본다(서버 기동은 사용자가 수동)."""
    import requests
    try:
        return requests.get(base.rstrip("/") + "/models", timeout=5).status_code == 200
    except Exception:
        return False


def check_args(a):
    miss = [n for n, v in (("--run-id", a.run_id), ("--label-fps", a.label_fps), ("--window-sec", a.window_sec))
            if v is None and not (n == "--label-fps" and a.dataset in ("caucafall", "caviar", "caviar-leaving", "gmncsa", "charades", "meva", "meva-door", "meva-loiter"))]
    if not a.mock and not a.model:
        miss.append("--model (--mock 이면 생략 가능)")
    if a.dataset == "cctv" and not a.cctv_root:
        miss.append("--cctv-root")
    if a.dataset == "caucafall" and not a.cauca_root:
        miss.append("--cauca-root")
    if a.dataset == "meva-door" and not a.yolo_model:
        miss.append("--yolo-model")
    if a.dataset.startswith("meva") and not a.meva_root:
        miss.append("--meva-root")
    if a.dataset == "charades" and not (a.charades_root and a.yolo_model):
        miss.append("--charades-root 와 --yolo-model")
    if a.dataset == "gmncsa" and not (a.gmncsa_root and a.yolo_model):
        miss.append("--gmncsa-root 와 --yolo-model")
    if a.dataset == "caviar-leaving" and not (a.caviar_root and a.video_cache):
        miss.append("--caviar-root(CAVIARDATA2) 와 --video-cache")
    if a.dataset == "caviar" and not (a.caviar_root and a.video_cache):
        miss.append("--caviar-root 와 --video-cache")
    if a.repeat < 1:
        miss.append("--repeat 는 1 이상")
    return miss


def run_queue(a, ap):
    """--queue 설정목록.json: 항목마다 run 폴더 1개. 서버가 떠 있는 항목만 처리하고 나머지는 skipped 로 남긴다.
    진행 상황은 큐 폴더의 queue_state.json 에 쓰고, 같은 큐를 --resume <큐 폴더> 로 이어 실행한다."""
    qtext = Path(a.queue).read_text(encoding="utf-8")
    entries = json.loads(qtext)
    entries = entries["runs"] if isinstance(entries, dict) else entries
    ok_keys = {k for k in vars(a) if k not in ("queue", "resume")}
    for i, e in enumerate(entries):
        bad = sorted(set(e) - ok_keys)
        if bad:
            sys.exit(f"큐 항목 {i + 1}: 알 수 없는 키 {bad} (인자 이름에서 -를 _로 바꾼 것만 쓸 수 있음)")
    sha = hashlib.sha1(qtext.encode("utf-8")).hexdigest()[:12]
    if a.resume:
        qdir = Path(a.resume)
        sp = qdir / "queue_state.json"
        if not sp.exists():
            sys.exit(f"--resume: {qdir} 에 queue_state.json 이 없습니다(큐 폴더가 아님)")
        state = json.loads(sp.read_text(encoding="utf-8"))
        if state["queue_sha1"] != sha:
            sys.exit("--resume: 큐 파일 내용이 처음과 다릅니다")
        state["resumed_at"].append(now_s())
    else:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        qdir = Path(a.results_root) / f"{stamp}_queue-{Path(a.queue).stem}"
        qdir.mkdir(parents=True, exist_ok=False)
        state = {"queue_file": str(a.queue), "queue_sha1": sha, "started_at": now_s(), "resumed_at": [],
                 "entries": [{"run_id": e.get("run_id"), "status": "pending", "run_dir": None, "note": ""}
                             for e in entries]}
        sp = qdir / "queue_state.json"

    def save():
        tmp = sp.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, sp)

    save()
    for i, e in enumerate(entries):
        st = state["entries"][i]
        if st["status"] == "done":
            continue
        ns = argparse.Namespace(**{**vars(a), **e})
        ns.queue, ns.resume = None, None
        try:
            miss = check_args(ns)
        except TypeError as ex:  # 항목 값의 형식이 틀림(예: repeat 를 문자열로)
            miss = [f"값 형식 오류: {ex}"]
        if miss:
            st.update(status="failed", note="필수 인자 없음: " + ", ".join(miss))
            save()
            continue
        if st.get("run_dir"):  # 한 번이라도 폴더를 만든 항목은 상태(skipped·failed 포함)와 관계없이 그 폴더를 이어 쓴다
            rd = Path(st["run_dir"])
            if (rd / "meta.json").exists():  # 사실은 끝난 run
                st.update(status="done", note="폴더에 meta.json 있음")
                save()
                continue
            ns.resume = str(rd)
        if not ns.mock and not server_up(ns.base):
            st.update(status="skipped", note=f"서버 응답 없음({ns.base}) {now_s()}")
            save()
            print(f"[queue {i + 1}/{len(entries)}] {ns.run_id}: 서버 응답 없음 -> 건너뜀")
            continue
        st.update(status="running", note="")
        save()

        def on_start(out, st=st):
            st["run_dir"] = str(out)
            save()

        print(f"[queue {i + 1}/{len(entries)}] {ns.run_id}: 실행")
        try:
            status, out = run_one(ns, on_start=on_start)
        except (Exception, SystemExit) as ex:  # 다음 항목은 계속 처리한다
            st.update(status="failed", note=f"{type(ex).__name__}: {ex}"[:300])
            save()
            print(f"[queue {i + 1}/{len(entries)}] {ns.run_id}: 실패 -> {st['note']}")
            continue
        st.update(status=status, run_dir=str(out))
        save()
        if status == "stopped":  # Ctrl-C: 큐 전체를 멈춘다(연결 실패 중단은 다음 항목으로 넘어감)
            break
    state["finished_at"] = now_s() if all(s["status"] == "done" for s in state["entries"]) else None
    save()
    print("\n큐 결과: " + ", ".join(f"{s['run_id']}={s['status']}" for s in state["entries"]) + f"\n저장: {qdir}")
    if state["finished_at"] is None:
        print(f"끝나지 않은 항목이 있습니다. 서버를 연 뒤 같은 큐에 --resume \"{qdir}\" 를 붙여 이어 실행하세요.")
    return 0 if state["finished_at"] else 3


def main():
    ap = build_parser()
    a = ap.parse_args()
    if a.queue:
        sys.exit(run_queue(a, ap))
    miss = check_args(a)
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    status, _ = run_one(a)
    sys.exit(0 if status == "done" else 3)


if __name__ == "__main__":
    main()
