#!/usr/bin/env python3
"""experiments/E0-1/e0_1_runner.py - E0-1: VLM 자체의 오탐 제거율·VLM 미탐률 (라벨 bbox 입력 기준, 이 레포 단독)

기준: 12/09 명세 8.4. 합격선은 미정(1/9)이라 판정하지 않고 분자/분모만 적는다.
  오탐 제거율 = (진짜 오탐 중 VLM 이 오탐으로 판정한 수) / (전체 진짜 오탐 수)
  VLM 미탐률 = (진짜 대상 중 VLM 이 오탐으로 판정한 수)   / (전체 진짜 대상 수)
  VLM 의 오탐 판정 = clip: is_false_positive=true, quick: is_person=false (8.4 '우선 확인할 이벤트 수'와 같은 기준).
  구간 판정(clip) 결과가 있으면 그것이 우선이고, clip 은 배회·쓰러짐만 부른다(침입은 quick 만).

입력: Sample2 근거 bbox(라벨), 선택적으로 --extra-csv(오탐 등 라벨을 따로 붙인 영상). 이 결과는 "라벨 bbox 입력 기준
(이상적 입력)"이다. 엔진 입력(E0-2)과 한 표에 섞지 않는다. datasets/ 는 읽기만 한다.

정하지 않은 것(명세 미정, 인자로 받는다): --label-fps(근거 frame_id 의 fps, 15fps 추정은 미확정), --window-sec(clip 길이 N).
  label-fps 로 만든 시각은 정답 이벤트 시각이 아니라 입력 구간을 잡는 위치일 뿐이다.

--mock 은 모델 호출만 가짜 응답으로 바꿔 배관(영상 읽기·요청 조립·판정·집계·저장)이 도는지 본다. mock 결과는 결과가 아니다.

--extra-csv 열: event_id,video,type(loitering|intrusion|fall),truth(진짜|오탐),started_sec,bbox(x1;y1;x2;y2 0~1),note
  video 는 --datasets-root 기준 상대 경로. bbox 는 영상 내내 같은 값으로 쓴다.

사용 예
  python experiments/E0-1/e0_1_runner.py --run-id e0-1-run01 --mock --label-fps 15 --window-sec 3
  python experiments/E0-1/e0_1_runner.py --run-id e0-1-run02 --base http://127.0.0.1:8000/v1 --model qwen3-vl-4b --label-fps 15 --window-sec 3
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from vlm import contract, core, dataset, judge  # noqa: E402

BASE_TS_MS = 1_700_000_000_000  # 영상 0초에 대응하는 가짜 epoch ms (시각 계산용 기준, 의미 없음)
SUMMARY_COLS = ["event_id", "rep", "source", "type", "truth", "clip_called", "quick_http", "clip_http",
                "quick_is_person", "quick_confidence", "clip_is_false_positive", "clip_dispatch_needed",
                "clip_needs_more_frames", "clip_confidence", "vlm_says_fp", "decided_by", "error", "note"]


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
    items = sorted((str(p.relative_to(base)), p.stat().st_size) for p in base.rglob("*") if p.is_file())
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
            rows = dataset.evidence_boxes(label, view, label_fps=label_fps)
            tids = {str(r["obj_id"]) for r in rows}
            if len(tids) != 1 or "," in next(iter(tids)):
                skipped.append({"event_id": eid, "reason": f"obj_id 가 하나가 아님: {sorted(tids)}"})
                continue
            info = dataset.video_info(video)
            boxes = [{"t_sec": r["t_sec"], "bbox": dataset.bbox_norm(r["bbox_px"], info["width"], info["height"])}
                     for r in rows]
            evs.append({"event_id": eid, "source": "Sample2", "type": s["type"], "truth": "진짜", "video": video,
                        "boxes": boxes, "started_sec": boxes[0]["t_sec"], "track_id": int(next(iter(tids))),
                        "camera_id": view, "note": "started_sec=첫 근거 frame_id/label_fps (입력 위치, 정답 시각 아님)"})
    return evs, skipped


def extra_events(csv_path, root):
    evs = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            bb = [float(x) for x in r["bbox"].split(";")]
            evs.append({"event_id": r["event_id"], "source": "extra", "type": r["type"], "truth": r["truth"],
                        "video": Path(root) / r["video"], "boxes": [{"t_sec": 0.0, "bbox": bb}],
                        "started_sec": float(r["started_sec"]), "track_id": 1, "camera_id": "c1",
                        "note": r.get("note", ""), "static_bbox": True})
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
    base_req = {"event_id": ev["event_id"], "type": ev["type"], "is_ir": False, "attempt": 1,
                "started_at": started_ts, "track_id": ev["track_id"], "rule": {}}
    jpgs = {"q": q_frames[0][1]}
    req_q = dict(base_req, stage="quick", frames=[{"ts": started_ts, "image": "q",
                 "objects": [{"track_id": ev["track_id"], "bbox": box}]}])
    out = []
    code, body = judge.judge(req_q, cfg, load_image=lambda f: jpgs[f["image"]], timeout=a.timeout,
                             quick_max_tokens=a.quick_max_tokens, clip_max_tokens=a.clip_max_tokens)
    out.append({"stage": "quick", "http": code, "response": body})

    if ev["type"] in contract.CLIP_TYPES_EN:
        etype_ko = contract.TYPE_EN_TO_KO[ev["type"]]
        # 명세 구간 시작 = max(entered_at-10초, started_at-30초), entered_at = started_at - 체류. 체류는 라벨에 없어
        # --dwell-sec 로 받고, 없으면 core 의 유형별 기본 체류(규칙 값 아님)를 쓴다. 요청 entered_at 도 같은 값으로 맞춘다.
        dwell = a.dwell_sec if a.dwell_sec is not None else core.DEFAULT_DWELL_SEC[etype_ko]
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
        src = lambda req: core.uniform_sample(src_all(req), a.clip_frames)  # noqa: E731
        req_c = dict(base_req, stage="clip", entered_at=started_ts - round(dwell * 1000), camera_id=ev["camera_id"],
                     clip={"start_ts": BASE_TS_MS + round(start * 1000), "end_ts": BASE_TS_MS + round(end * 1000)},
                     frames=[{"ts": started_ts, "objects": [{"track_id": ev["track_id"], "bbox": box}]}])
        code, body = judge.judge(req_c, cfg, load_image=lambda f: b"", frame_source=src, timeout=a.timeout,
                                 quick_max_tokens=a.quick_max_tokens, clip_max_tokens=a.clip_max_tokens)
        out.append({"stage": "clip", "http": code, "response": body,
                    "window_sec": [round(start, 3), round(end, 3)], "dwell_sec": dwell})
    return out


def mock_call_vlm(cfg, messages, max_tokens, timeout):
    """--mock: 모델 호출만 대체. 값은 가짜(항상 사람임·오탐 아님)라 결과가 아니다."""
    text = json.dumps({"is_person": True, "confidence": 0.5, "summary": "mock", "description": "mock",
                       "action": "mock", "is_false_positive": False, "dispatch_needed": True,
                       "needs_more_frames": False, "reasons": [], "appearance": None, "timeline": []},
                      ensure_ascii=False)
    return {"text": text, "total_ms": 1.0, "ttft_ms": 1.0, "prompt_tokens": None, "completion_tokens": None}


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


def summarize(rows, skipped, mock):
    P = []
    fp = [r for r in rows if r["truth"] == "오탐"]
    tr = [r for r in rows if r["truth"] == "진짜"]
    P.append("E0-1 집계 (라벨 bbox 입력 기준, 이상적 입력). 합격선 미정이라 판정하지 않음.")
    if mock:
        P.append("※ --mock: 모델 응답이 가짜다. 아래 숫자는 배관 확인용이며 결과가 아니다.")
    P.append(f"이벤트 {len(rows)}건 (진짜 {len(tr)}, 오탐 {len(fp)}), 판정 실패 {sum(r['vlm_says_fp'] == '' for r in rows)}건, "
             f"제외 {len(skipped)}건")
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
    if skipped:
        P.append("")
        P.append("제외한 이벤트: " + "; ".join(f"{s['event_id']} ({s['reason']})" for s in skipped))
    return "\n".join(P)


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True, help="결과 폴더 이름에 쓰임. 단계 이름을 앞에 붙인다(e0-1-run01)")
    ap.add_argument("--mock", action="store_true", help="모델 호출을 가짜로 대체(배관 점검, 결과 아님)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1", help="OpenAI 호환 /v1 (SSH 터널 -L 8000)")
    ap.add_argument("--model", default=None, help="서빙 모델 이름(--mock 이 아니면 필수)")
    ap.add_argument("--key", default=None)
    ap.add_argument("--datasets-root", default=str(ROOT / "datasets"), help="datasets/ 위치 (읽기만 함)")
    ap.add_argument("--extra-csv", default=None, help="오탐 등 라벨을 따로 붙인 영상 목록 (열은 위 설명)")
    ap.add_argument("--label-fps", type=float, required=True, help="Sample2 근거 frame_id 의 fps (미정, 추정값을 넘기면 meta 에 기록)")
    ap.add_argument("--window-sec", type=float, required=True, help="clip 구간 길이 N초 (E7 에서 정함, 미정)")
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
    a = ap.parse_args()
    if not a.mock and not a.model:
        sys.exit("--model 이 필요합니다 (--mock 이면 생략 가능)")

    evs, skipped = sample2_events(a.datasets_root, a.label_fps)
    if a.extra_csv:
        evs += extra_events(a.extra_csv, a.datasets_root)
    if not evs:
        sys.exit("이벤트가 없습니다")
    if a.mock:
        core.call_vlm = mock_call_vlm
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    out = Path(a.results_root) / f"{stamp}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다

    rows, t_start = [], time.time()
    with open(out / "calls.jsonl", "w", encoding="utf-8") as f:
        for rep in range(1, a.repeat + 1):
            for ev in evs:
                try:
                    calls = judge_event(ev, a, cfg)
                except Exception as e:  # 한 이벤트의 실패가 전체를 멈추지 않게
                    calls = [{"stage": "quick", "http": None, "error": f"{type(e).__name__}: {e}"}]
                for c in calls:
                    f.write(json.dumps({"event_id": ev["event_id"], "rep": rep, **c}, ensure_ascii=False) + "\n")
                v, by, qp, cf = verdict(calls)
                g = lambda s: next((c.get("http") for c in calls if c["stage"] == s), "")  # noqa: E731
                qr = next((c["response"] for c in calls if c["stage"] == "quick" and c.get("http") == 200), {})
                cr = next((c["response"] for c in calls if c["stage"] == "clip" and c.get("http") == 200), {})
                nz = lambda x: "" if x is None else x  # noqa: E731
                rows.append({"event_id": ev["event_id"], "rep": rep, "source": ev["source"], "type": ev["type"],
                             "truth": ev["truth"], "clip_called": any(c["stage"] == "clip" for c in calls),
                             "quick_http": g("quick"), "clip_http": g("clip"), "quick_is_person": nz(qp),
                             "quick_confidence": nz(qr.get("confidence")), "clip_is_false_positive": nz(cf),
                             "clip_dispatch_needed": nz(cr.get("dispatch_needed")),
                             "clip_needs_more_frames": nz(cr.get("needs_more_frames")),
                             "clip_confidence": nz(cr.get("confidence")),
                             "vlm_says_fp": nz(v), "decided_by": by or "",
                             "error": "; ".join(f"{c['stage']}: {c.get('error') or c['response'].get('error', c['response'])}"
                                                for c in calls if c.get("http") != 200),
                             "note": ev["note"]})
                print(f"[rep {rep}] {ev['event_id']}: quick={g('quick')} clip={g('clip')} -> vlm_says_fp={rows[-1]['vlm_says_fp']}")

    with open(out / "summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLS)
        w.writeheader()
        w.writerows(rows)
    text = summarize([r for r in rows if r["rep"] == 1], skipped, a.mock)
    if a.repeat > 1:
        text += f"\n(반복 {a.repeat}회: 위 집계는 1회차만. 반복 간 비교는 compare_runs.py)"
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    meta = {"experiment": "E0-1", "run_id": a.run_id, "mock": a.mock, "git_rev": git_rev(),
            "input_kind": "라벨 bbox 입력 기준(이상적 입력)", "model": cfg["model"], "base": a.base,
            "prompt_version": core.PROMPT_VERSION, "datasets": ["Sample2"] + (["extra-csv"] if a.extra_csv else []),
            "label_fps": a.label_fps,
            "label_fps_note": "근거 frame_id 의 fps 는 미확정, 시점별로 다를 수 있음. 15fps 는 lo_e1281 c1 영상 1개로 한 추정이고 "
                              "반례 3건(lo_e1281 c2, bl_e0272 c1·c2: frame_id/15 가 영상 길이 초과)이 있다. 입력 구간 위치에만 사용, 정답 시각 아님",
            "dataset_version": dataset_fingerprint(a.datasets_root),
            "model_revision": a.model_revision, "precision": a.precision, "serving_image": a.serving_image,
            "clip_frames": a.clip_frames, "dwell_sec": a.dwell_sec,
            "assumptions": {"is_ir": False, "rule": "{} (엔진 규칙 값 없음, 공용 코드가 프롬프트에 쓰지 않음)",
                            "dwell": "--dwell-sec 또는 core.DEFAULT_DWELL_SEC(규칙 값 아님)",
                            "quick_frame": "started_sec 시점 프레임 1장, 가장 가까운 근거 bbox(보간 안 함)",
                            "prompt": "core.PROMPT_VERSION 은 mock 단계 프롬프트(튜닝 전)"},
            "judgement_basis": BASIS,
            "judgement_basis_note": "배회·쓰러짐은 8.4 그대로(clip is_false_positive, clip 결과 우선). 침입·이탈의 quick is_person=false "
                                    "는 8.4 가 직접 정의하지 않는 E0-1 의 해석이라 유형별로 따로 집계하고 한 비율로 합치지 않는다. 최종 확인은 사용자",
            "window_sec": a.window_sec, "window_sec_note": "임시. 명세에 확정값 없음, E7 에서 3/5/10초 비교 후 확정(adopted.yaml 제안 3)", "fps": a.fps, "max_side": a.max_side, "tol_sec": a.tol_sec,
            "max_tokens": {"quick": a.quick_max_tokens, "clip": a.clip_max_tokens}, "timeout": a.timeout,
            "n_events": len(evs), "repeat": a.repeat, "gpu": a.gpu, "serving_note": a.serving_note,
            "n_rows(이벤트 x 반복)": len(rows), "skipped": skipped, "elapsed_sec": round(time.time() - t_start, 1),
            "note": "합격선 미정이라 판정하지 않음. GPU 는 5080(호스트 0번)만 지정(gpu=all 금지), 서버 설정은 --serving-note·사용자가 확인해 기록"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")


if __name__ == "__main__":
    main()
