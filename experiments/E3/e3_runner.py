#!/usr/bin/env python3
"""experiments/E3/e3_runner.py - E3: 시간 표기 T0~T3 에 따른 시각 오차·순서 정답률 (쓰러짐, bbox 입력)

설계: experiments/E3/DESIGN.md. 명세 4.1·4.2(시간 표기), 8.4(지표). 실행법은 experiments/E3/README.md.
같은 이벤트·같은 프레임에 시간 표기만 바꿔 clip 을 부른다. 판정 시각은 E0-1 과 같은 규칙(PR #75):
entered = 낙상 라벨 시작, started = entered + hold_ms. 구간은 E3 전용(DESIGN.md 11절, 명세의 구간이 아니다):
entered - P ~ started + N', P·N' 은 이벤트마다 --pre-range·--post-range 에서 시드로 정한다.
--mock 결과는 결과가 아니다. 데이터는 읽기만 한다.

  python experiments/E3/e3_runner.py --run-id e3-run01 --mock --split all --notation T0,T1,T2,T3 --cauca-root <폴더>
  python experiments/E3/e3_runner.py --score <run 폴더> --mapping <채운 order_review.csv> --run-id e3-score01
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import math
import random
import statistics
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "E0-1"))
import e0_1_runner as e01  # noqa: E402
import public_loader  # noqa: E402
from vlm import core, dataset, judge  # noqa: E402

PROMPT_VERSION = "e3-v0.4"
NOTATIONS = ("T0", "T1", "T2", "T3")
STEP_HINT = ("- timeline 에는 대상의 행동 단계를 시간 순서대로, 단계마다 한 항목씩 쓰세요. "
             "각 항목의 t_sec 는 그 단계가 시작된 시점입니다. "
             "t_sec 에는 항목 번호를 적지 말고, 그 단계가 시작된 프레임의 시각(초)을 적으세요.\n")
HOLD_SEC = public_loader.HOLD_MS / 1000  # 미확정 임시값
GMNCSA_TUNE_MAX_NO = 13  # 파일 이름의 촬영 번호('01-2' 의 01, 1~25). 1~13 튜닝, 14~ 평가 (DESIGN.md 5절)
REVIEW_COLS = ["review_id", "step_no", "label_step", "model_timeline", "match_index"]
KEY_COLS = ["review_id", "event_id", "notation", "rep"]
SUMMARY_COLS = ["event_id", "source", "split", "notation", "rep", "http", "clip_start_sec", "last_frame_sec", "frames",
                "bbox_frames", "label_start_sec", "label_end_sec", "first_item_sec", "n_timeline", "error"]


# --------------------------------------------------------------------------- 구간
def window(event_id, entered, duration, a):
    """E3 전용 구간 (시작, 끝). 앞뒤를 이벤트마다 다르게 잘라 '끝에서 일정 초' 찍기를 줄인다. 영상 길이를 넘지 않는다."""
    r = random.Random(int(hashlib.sha1(f"{a.jitter_seed}:{event_id}".encode()).hexdigest()[:8], 16))
    pre, post = r.uniform(*a.pre_range), r.uniform(*a.post_range)
    return max(entered - pre, 0.0), min(entered + HOLD_SEC + post, duration)


def nominal_last(start, end, fps):
    """start 부터 1/fps 간격으로 end 전까지 읽을 때의 마지막 프레임 시각(라벨만으로 계산하는 기준선용)."""
    return start + (math.ceil((end - start) * fps - 1e-9) - 1) / fps


# --------------------------------------------------------------------------- 이벤트
def cauca_falls(root):
    """CAUCAFall 낙상(진짜)만. 낙상 시작 = 첫 class 1 프레임, 끝 = 마지막 class 1 프레임. 단계는 1개."""
    evs, skipped = public_loader.cauca_events(root)
    out = []
    for e in evs:
        if e["truth"] != "진짜":
            continue
        fps = dataset.video_info(e["video"])["fps"]
        txts = sorted(t for t in e["video"].parent.glob("*.txt") if t.stem[-5:].isdigit())
        falls = [i for i, t in enumerate(txts) if t.read_text(encoding="utf-8").split()[:1] == ["1"]]
        entered = e["started_sec"] - e["dwell_sec"]
        seg = (entered, (max(falls) + 1) / fps, "낙상")
        out.append(dict(e, entered_sec=entered, fall=seg, segments=[seg]))
    return out, [s for s in skipped if ":Fall" in s["event_id"]]


def gmncsa_falls(root, detect, a):
    """GMNCSA24-FO 의 낙상 영상 1개 = 이벤트 1건(첫 Fall 구간). bbox 는 자동 생성(yolo11n, 0.5초 간격, 구간 안만).

    support=[시작, 끝] 은 1부터 센 프레임 번호."""
    import cv2
    samples = json.loads((Path(root) / "samples.json").read_text(encoding="utf-8"))["samples"]
    videos = {}
    for s in samples:
        videos.setdefault(s["filepath"], []).append((s["support"], s["events"].get("label") or ""))
    evs, skipped = [], []
    for name, segs in sorted(videos.items()):
        falls = sorted(sup for sup, label in segs if label.startswith("Fall"))
        if not falls:
            continue
        eid, video = f"GMNCSA24:{Path(name).stem}:fall", Path(root) / name
        if not video.is_file():
            skipped.append({"event_id": eid, "reason": "영상 없음"})
            continue
        info = dataset.video_info(video)
        fps = info["fps"]
        secs = sorted(((a - 1) / fps, b / fps, label) for (a, b), label in segs)
        entered = (falls[0][0] - 1) / fps
        fall = next(x for x in secs if x[0] == entered and x[2].startswith("Fall"))
        started = entered + HOLD_SEC
        if started >= info["duration_sec"]:
            skipped.append({"event_id": eid, "reason": "영상이 짧아 hold_ms 를 못 채움"})
            continue
        lo, hi = window(eid, entered, info["duration_sec"], a)
        cap, boxes, i = cv2.VideoCapture(str(video)), [], 0
        step = max(round(fps * public_loader.DETECT_STEP_SEC), 1)
        while i <= hi * fps and cap.grab():
            if i >= lo * fps and i % step == 0:
                ok, frame = cap.retrieve()
                box = detect(frame) if ok else None
                if box:
                    boxes.append({"t_sec": i / fps, "bbox": box})
            i += 1
        cap.release()
        if not boxes:
            skipped.append({"event_id": eid, "reason": "탐지 실패: 구간에 사람 상자가 없음"})
            continue
        number = int(Path(name).stem.split("-")[0])
        evs.append({"event_id": eid, "source": "GMNCSA24", "video": video, "boxes": boxes, "started_sec": started,
                    "entered_sec": entered, "dwell_sec": HOLD_SEC, "fall": fall, "segments": secs, "track_id": 1,
                    "camera_id": "c1", "is_ir": public_loader.is_gray(video),
                    "split": "tune" if number <= GMNCSA_TUNE_MAX_NO else "eval"})
    return evs, skipped


def load_events(a):
    evs, skipped = [], []
    if a.cauca_root:
        e, s = cauca_falls(a.cauca_root)
        evs, skipped = evs + e, skipped + s
    if a.gmncsa_root:
        e, s = gmncsa_falls(a.gmncsa_root, public_loader.yolo_detector(a.yolo_model), a)
        evs, skipped = evs + e, skipped + s
    return evs, skipped


# --------------------------------------------------------------------------- 입력
def clip_input(ev, a):
    """흔든 구간을 E0-1 과 같이 1fps 로 읽어 균등 샘플링. 반환 dict(start, end, frames=[(t, jpg, bbox|None)], steps, fall_step)."""
    start, end = window(ev["event_id"], ev["entered_sec"], dataset.video_info(ev["video"])["duration_sec"], a)
    src = dataset.make_frame_source(ev["video"], ev["boxes"], base_ts_ms=e01.BASE_TS_MS, fps=a.fps,
                                    max_side=a.max_side, tol_sec=a.tol_sec)
    got = core.uniform_sample(src({"clip": {"start_ts": e01.BASE_TS_MS + round(start * 1000),
                                            "end_ts": e01.BASE_TS_MS + round(end * 1000)}}), a.clip_frames)
    frames = [((ts - e01.BASE_TS_MS) / 1000, jpg, b) for ts, jpg, b in got]
    if len(frames) < 2:
        raise ValueError("프레임이 2장 미만")
    # 순서 라벨 = 보낸 프레임이 하나라도 든 라벨 구간(낙상 구간은 항상 포함), 이어지는 같은 이름은 합친다
    steps, fall_step = [], None
    for seg in ev["segments"]:
        is_fall = seg == ev["fall"]
        if not is_fall and not any(seg[0] <= t < seg[1] for t, *_ in frames):
            continue
        if steps and steps[-1][2] == seg[2]:
            steps[-1] = (steps[-1][0], seg[1], seg[2])
        else:
            steps.append(seg)
        if is_fall:
            fall_step = len(steps)
    return {"start": start, "end": end, "frames": frames, "steps": steps, "fall_step": fall_step}


def clock(sec: float) -> str:
    s = int(round(sec)) % 86400
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def mp4_data_url(jpgs, fps: float) -> str:
    """T3: 같은 프레임을 fps 메타데이터가 있는 mp4 로 만든다(임시 폴더, 바로 삭제)."""
    import cv2
    import numpy as np
    imgs = [cv2.imdecode(np.frombuffer(j, np.uint8), cv2.IMREAD_COLOR) for j in jpgs]
    h, w = imgs[0].shape[:2]
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "clip.mp4"
        out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        if not out.isOpened():
            raise RuntimeError("mp4 를 쓸 수 없습니다(OpenCV 코덱)")
        for im in imgs:
            out.write(im)
        out.release()
        return "data:video/mp4;base64," + base64.b64encode(path.read_bytes()).decode()


def prompt_id(event_id: str) -> str:
    """모델에 보내는 event_id. 데이터셋 ID 에는 정답 단서(Fall backwards 등)가 있어 UUID 로 바꾼다(ID 에서 결정, 재현됨)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"vlmlab-e3:{event_id}"))


def make_build_clip(notation: str, clock_sec: float, fps: float):
    """core.build_clip 자리에 끼울 함수. 규칙 충족 시각·hold_ms·N 은 넣지 않는다(낙상 시작이 계산된다)."""
    def build(frames, bbox, is_ir, ev, etype, started_rel=None, schema=None, concise=False,
              track_id=1, frame_bboxes=None):
        t0 = frames[0][0]
        rel = [(ts - t0) / 1000 for ts, _ in frames]
        wall0 = clock_sec + (t0 - e01.BASE_TS_MS) / 1000  # 클립 첫 프레임의 현지 시각(이벤트별 임의 시각 + 영상 위치)
        how = {"T0": "- 프레임은 시간 순서대로 주어집니다. timeline 의 t_sec 는 클립 시작 후 경과 초입니다.\n",
               "T1": "- 각 프레임 앞의 [t=+N.Ns] 는 클립 시작 후 경과 시간입니다. timeline 의 t_sec 도 같은 기준입니다.\n",
               "T2": "- 각 프레임 앞의 [HH:MM:SS] 는 촬영 현지 시각입니다. timeline 의 t_sec 는 첫 프레임 시각부터의 경과 초입니다.\n",
               "T3": "- 프레임은 영상으로 주어집니다. timeline 의 t_sec 는 영상 시작 후 경과 초입니다.\n"}[notation]
        head = (
            "규칙(ROI RULE)이 아래 이벤트를 판정했습니다. 시간 순서대로 주어진 프레임을 보고 이 이벤트가 실제 상황인지 확인하세요.\n"
            f"- 이벤트 종류: {etype}\n- 대상 event_id: {prompt_id(ev)}, track_id: {track_id}\n"
            "- bbox 는 0~1000 상대 좌표 [x1,y1,x2,y2] 입니다.\n"
            f"{how}{STEP_HINT}{core.TYPE_GUIDE[etype]}\n{core.ir_note(is_ir)}"
            "- 근거가 부족하면 억지로 판정하지 말고 confidence 를 낮추거나 needs_more_frames 를 true 로 하세요.\n"
            "- 설명은 한국어, 시간 순서대로 쓰세요."
        )
        tags = []
        for i, b in enumerate(frame_bboxes):
            when = {"T1": f"[t=+{rel[i]:.1f}s] ", "T2": f"[{clock(wall0 + rel[i])}] "}.get(notation, "")
            shown = f"bbox {core.bbox_1000(b)}" if b is not None else "대상 bbox 없음(이 프레임에서 검출되지 않음)"
            tags.append(f"{when}프레임 {i + 1}/{len(frames)}, {shown}")
        content = [{"type": "text", "text": head}]
        if notation == "T3":
            content.append({"type": "video_url", "video_url": {"url": mp4_data_url([j for _, j in frames], fps)}})
            content.append({"type": "text", "text": "영상 프레임별 대상 위치:\n" + "\n".join(tags)})
        else:
            for tag, (_, jpg) in zip(tags, frames):
                content.append({"type": "text", "text": tag})
                content.append({"type": "image_url", "image_url": {"url": core.data_url(jpg)}})
        content.append({"type": "text", "text": "JSON만 출력하세요:\n" + (schema or core.CLIP_SCHEMA)})
        return [{"role": "system", "content": "당신은 무인 영상 관제 보조입니다. 지시한 JSON만 출력합니다."},
                {"role": "user", "content": content}]
    return build


# --------------------------------------------------------------------------- 호출
def mock_call_vlm(cfg, messages, max_tokens, timeout):
    """--mock: E0-1 의 가짜 응답에 timeline 3개만 채운다(배관용, 값은 가짜)."""
    r = e01.mock_call_vlm(cfg, messages, max_tokens, timeout)
    j = json.loads(r["text"])
    j["timeline"] = [{"t_sec": t, "note": f"mock {i}"} for i, t in enumerate((1.0, 2.0, 3.0), 1)]
    return dict(r, text=json.dumps(j, ensure_ascii=False))


def event_clock(event_id: str, seed: int) -> int:
    """T2 의 임의 현지 시각(클립과 무관한 영상 0초의 시각). 이벤트마다 시드로 고정."""
    return int(hashlib.sha1(f"{seed}:{event_id}".encode()).hexdigest()[:8], 16) % 86400


def video_fps_for(frames) -> float:
    """T3 mp4 의 fps: 첫·마지막 프레임 시각이 맞게."""
    return (len(frames) - 1) / (frames[-1][0] - frames[0][0])


def call_clip(ev, a, cfg, notation, clip):
    frames = clip["frames"]
    ms = lambda t: e01.BASE_TS_MS + round(t * 1000)  # noqa: E731
    first = next((b for _, _, b in frames if b is not None), None)
    req = {"event_id": ev["event_id"], "type": "fall", "is_ir": ev.get("is_ir", False), "attempt": 1, "stage": "clip",
           # started_at·entered_at 은 요청 검증용 값이다(프롬프트에 넣지 않는다)
           "started_at": ms(ev["started_sec"]), "entered_at": ms(ev["entered_sec"]), "track_id": ev["track_id"],
           "rule": {}, "camera_id": ev["camera_id"],
           "clip": {"start_ts": ms(clip["start"]), "end_ts": ms(clip["end"])},
           "frames": [{"ts": ms(ev["started_sec"]),
                       "objects": [{"track_id": ev["track_id"], "bbox": first or [0, 0, 1, 1]}]}]}
    original = core.build_clip
    core.build_clip = make_build_clip(notation, event_clock(ev["event_id"], a.t2_seed), video_fps_for(frames))
    try:
        return judge.judge(req, cfg, load_image=lambda f: b"",
                           frame_source=lambda r: [(ms(t), jpg, b) for t, jpg, b in frames],
                           timeout=a.timeout, quick_max_tokens=1, clip_max_tokens=a.clip_max_tokens)
    finally:
        core.build_clip = original


def timeline_of(rec):
    """응답 timeline -> [(시각(영상 초)|None, note)]. 실패한 호출은 []."""
    if rec.get("http") != 200:
        return []
    return [((x["ts"] - e01.BASE_TS_MS) / 1000 if "ts" in x else None, str(x.get("note", "")))
            for x in (rec.get("response") or {}).get("timeline") or [] if isinstance(x, dict)]


# --------------------------------------------------------------------------- 집계
def stat(vals):
    return f"{statistics.median(vals):.2f} / {max(vals):.2f} (n={len(vals)})" if vals else "산출 불가 (n=0)"


def baselines(events, offsets):
    """모델 없이 낼 수 있는 시작 오차. events = events.json 의 항목, offsets = 튜닝용 라벨에서 정한 상수."""
    rows = [("① 클립 첫 프레임", [abs(e["first_frame"] - e["fall_start"]) for e in events])]
    if offsets:
        rows += [("② 마지막 프레임 - c", [abs(e["last_frame"] - offsets["from_last"] - e["fall_start"]) for e in events]),
                 ("③ 첫 프레임 + c", [abs(e["first_frame"] + offsets["from_first"] - e["fall_start"]) for e in events])]
    return rows


def summarize(rows, events, skipped, notations, offsets, mock):
    P = ["E3 실행 집계. 합격선 미정이라 판정하지 않음.",
         "시각 오차·순서 정답률은 order_review.csv 를 채운 뒤 --score 로 계산한다(낙상 단계에 해당하는 항목을 사람이 고른다)."]
    if mock:
        P.append("※ --mock: 모델 응답이 가짜다. 아래 숫자는 배관 확인용이며 결과가 아니다.")
    P += ["", "| 표기 | 호출 | 실패 | timeline 없음 |", "|---|---|---|---|"]
    for n in notations:
        g = [r for r in rows if r["notation"] == n and r["rep"] == 1]
        P.append(f"| {n} | {len(g)} | {sum(r['http'] != 200 for r in g)} "
                 f"| {sum(r['http'] == 200 and not r['n_timeline'] for r in g)} |")
    P += ["", "| 기준선(모델 없음) | 낙상 시작 오차 중앙값 / 최대값(초) |", "|---|---|"]
    P += [f"| {name} | {stat(v)} |" for name, v in baselines(events, offsets)]
    n_order = sum(e["n_steps"] >= 2 for e in events)
    P += ["", f"이벤트 {len(events)}건(순서 평가 대상 {n_order}건), 제외 {len(skipped)}건(목록은 meta.json)."]
    return "\n".join(P)


def write_csv(path, cols, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def new_dir(a):
    out = Path(a.results_root) / f"{datetime.now():%Y-%m-%d_%H%M}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다
    return out


def run(a, notations):
    evs, skipped = load_events(a)
    ends = []  # 기준선의 c: 튜닝용에서 (마지막 프레임 - 낙상 시작), (낙상 시작 - 첫 프레임)의 중앙값 (라벨만 사용)
    for e in evs:
        if e["split"] == "tune":
            start, end = window(e["event_id"], e["entered_sec"], dataset.video_info(e["video"])["duration_sec"], a)
            ends.append((nominal_last(start, end, a.fps) - e["entered_sec"], e["entered_sec"] - start))
    offsets = {"from_last": statistics.median(x for x, _ in ends),
               "from_first": statistics.median(y for _, y in ends)} if ends else None
    evs = [e for e in evs if a.split == "all" or e["split"] == a.split]
    if a.limit:
        evs = [e for src in ("CAUCAFall", "GMNCSA24") for e in [x for x in evs if x["source"] == src][: a.limit]]
    if not evs:
        sys.exit("이벤트가 없습니다: " + "; ".join(f"{s['event_id']} {s['reason']}" for s in skipped[:5]))
    core.call_vlm = mock_call_vlm if a.mock else e01.REAL_CALL_VLM
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}
    core.PROMPT_VERSION = PROMPT_VERSION
    out, rows, reviews, labels = new_dir(a), [], [], {}
    with open(out / "calls.jsonl", "w", encoding="utf-8") as f:
        for rep in range(1, a.repeat + 1):
            for ev in evs:
                try:
                    clip, err = clip_input(ev, a), None
                except Exception as e:
                    clip, err = None, f"{type(e).__name__}: {e}"
                    if rep == 1:
                        skipped.append({"event_id": ev["event_id"], "reason": err})
                if not clip:
                    continue
                times = [t for t, *_ in clip["frames"]]
                labels[ev["event_id"]] = {
                    "event_id": ev["event_id"], "prompt_event_id": prompt_id(ev["event_id"]),
                    "source": ev["source"], "split": ev["split"],
                    "clip_end": round(clip["end"], 3), "first_frame": round(times[0], 3),
                    "last_frame": round(times[-1], 3), "clip_start": round(clip["start"], 3),
                    "fall_start": round(ev["fall"][0], 3), "fall_end": round(ev["fall"][1], 3),
                    # 낙상 라벨이 영상 끝까지 이어지면 끝 시각이 아니라 잘린 것이고, 구간 밖이면 모델이 볼 수 없다
                    "end_valid": ev["fall"][1] < min(clip["end"], dataset.video_info(ev["video"])["duration_sec"] - 0.11),
                    "fall_step": clip["fall_step"], "n_steps": len(clip["steps"]),
                    "steps": [s[2] for s in clip["steps"]], "frame_times": [round(t, 3) for t in times]}
                for n in notations:  # 같은 프레임을 표기만 바꿔 연달아 부른다
                    try:
                        code, body = call_clip(ev, a, cfg, n, clip)
                        rec = {"http": code, "response": body}
                    except Exception as e:  # 한 호출의 실패가 전체를 멈추지 않게
                        rec = {"http": None, "error": f"{type(e).__name__}: {e}"}
                    f.write(json.dumps({"event_id": ev["event_id"], "prompt_event_id": prompt_id(ev["event_id"]),
                                        "notation": n, "rep": rep, **rec},
                                       ensure_ascii=False) + "\n")
                    f.flush()
                    tl = timeline_of(rec)
                    lab = labels[ev["event_id"]]
                    rows.append({"event_id": ev["event_id"], "source": ev["source"], "split": ev["split"],
                                 "notation": n, "rep": rep, "http": rec.get("http") or "",
                                 "clip_start_sec": round(clip["start"], 3), "last_frame_sec": lab["last_frame"],
                                 "frames": len(times), "bbox_frames": sum(b is not None for *_, b in clip["frames"]),
                                 "label_start_sec": lab["fall_start"], "label_end_sec": lab["fall_end"],
                                 "first_item_sec": tl[0][0] if tl else "", "n_timeline": len(tl),
                                 "error": "" if rec.get("http") == 200 else
                                 str(rec.get("error") or rec.get("response"))[:300]})
                    if rep == 1:
                        reviews.append((ev["event_id"], n, rep, lab["steps"],
                                        " | ".join(f"{i}) {note}" for i, (_, note) in enumerate(tl, 1))))
                    print(f"[rep {rep}] {ev['event_id']} {n}: http={rec.get('http')} timeline={len(tl)}")
    # 채점표는 표기를 가리고 섞는다. 무엇이 어느 표기인지는 order_key.csv (채점하는 사람은 열지 않는다)
    random.Random(a.t2_seed).shuffle(reviews)
    key, review = [], []
    for i, (eid, n, rep, steps, shown) in enumerate(reviews, 1):
        rid = f"R{i:04d}"
        key.append({"review_id": rid, "event_id": eid, "notation": n, "rep": rep})
        review += [{"review_id": rid, "step_no": k, "label_step": s, "model_timeline": shown, "match_index": ""}
                   for k, s in enumerate(steps, 1)]
    write_csv(out / "summary.csv", SUMMARY_COLS, rows)
    write_csv(out / "order_review.csv", REVIEW_COLS, review)
    write_csv(out / "order_key.csv", KEY_COLS, key)
    events = list(labels.values())
    (out / "events.json").write_text(json.dumps({"tune_offsets": offsets, "events": events},
                                                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    text = summarize(rows, events, skipped, notations, offsets, a.mock)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    versions = [public_loader.fingerprint(r, name) for r, name in
                ((a.cauca_root, "CAUCAFall"), (a.gmncsa_root, "GMNCSA24")) if r]
    meta = {"experiment": "E3", "run_id": a.run_id, "mock": a.mock, "git_rev": e01.git_rev(), "model": cfg["model"],
            "model_revision": a.model_revision, "precision": a.precision, "serving_image": a.serving_image,
            "serving_note": a.serving_note, "gpu": a.gpu, "base": a.base, "prompt_version": PROMPT_VERSION,
            "input_kind": "CAUCAFall 은 라벨 bbox, GMNCSA24 는 자동 생성 bbox(yolo11n)", "notations": notations,
            "split": a.split, "dataset_version": versions, "pre_range": a.pre_range, "post_range": a.post_range,
            "jitter_seed": a.jitter_seed, "hold_sec": HOLD_SEC,
            "fps": a.fps, "clip_frames": a.clip_frames, "max_side": a.max_side, "tol_sec": a.tol_sec,
            "t2_seed": a.t2_seed, "clip_max_tokens": a.clip_max_tokens, "timeout": a.timeout, "repeat": a.repeat,
            "limit": a.limit,
            "assumptions": {"rule_values": "hold_ms 2000: 미확정 임시값",
                            "window": "E3 전용: entered-P ~ entered+hold+N' (P·N' 균등, 명세 구간이 아님)",
                            "rule_time": "규칙 충족 시각·hold_ms·P·N' 은 프롬프트에 넣지 않음",
                            "T2_clock": "촬영 시각이 없어 이벤트마다 시드로 정한 임의 시각",
                            "T3_fps": "(프레임 수-1)/(마지막-첫 프레임 시각). 균등 샘플링이라 실제 간격은 frame_times 참조",
                            "split": f"CAUCAFall 은 E0-1 지정, GMNCSA24 는 촬영 번호 {GMNCSA_TUNE_MAX_NO} 이하 튜닝"},
            "n_events": len(events), "skipped": skipped}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")


# --------------------------------------------------------------------------- 채점
def score_rows(review, key, events, calls):
    """채운 채점표 -> {(event_id, notation): {"order": True/False/None, "start_err": x|None, "end_err": x|None}}.

    match_index = 라벨 단계에 해당하는 timeline 항목 번호(1부터), 없으면 0. 빈 칸이 있으면 '미검토'(결과에 없음).
    순서 정답 = 모든 단계가 서로 다른 항목에 연결되고 번호가 라벨 순서대로 커짐(단계 2개 이상만).
    시작 오차 = 낙상 단계에 연결한 항목의 시각 - 라벨 시작. 끝 오차 = 그다음 항목의 시각 - 라벨 끝
    (라벨 끝이 구간 안이고 영상 끝에서 잘리지 않았을 때만)."""
    groups = {}
    for r in review:
        groups.setdefault(r["review_id"], []).append(r)
    res = {}
    for k in key:
        eid, n, g = k["event_id"], k["notation"], sorted(groups.get(k["review_id"], []), key=lambda r: int(r["step_no"]))
        raw = [str(r["match_index"]).strip() for r in g]
        if not g or not all(raw):
            continue
        idx, tl, lab = [int(v) for v in raw], timeline_of(calls[eid, n]), events[eid]
        if any(v < 0 or v > len(tl) for v in idx):
            raise SystemExit(f"{k['review_id']}: match_index 는 0~{len(tl)} 이어야 합니다: {idx}")
        order = None
        if len(idx) >= 2:
            order = all(v > 0 for v in idx) and all(p < q for p, q in zip(idx, idx[1:]))
        m = idx[lab["fall_step"] - 1]
        start = tl[m - 1][0] if m else None
        nxt = tl[m][0] if m and m < len(tl) else None
        res[eid, n] = {
            "order": order,
            "start_err": None if start is None else abs(start - lab["fall_start"]),
            "end_err": None if nxt is None or not lab["end_valid"] else abs(nxt - lab["fall_end"])}
    return res


def score_table(res, events, offsets):
    notations = sorted({n for _, n in res})
    P = ["| 표기 | 낙상 시작 오차 중앙값 / 최대값(초) | 끝 오차 | 순서 정답 | 채점한 이벤트 |", "|---|---|---|---|---|"]
    for n in notations:
        g = [v for (_, m), v in res.items() if m == n]
        o = [v["order"] for v in g if v["order"] is not None]
        P.append(f"| {n} | {stat([v['start_err'] for v in g if v['start_err'] is not None])} "
                 f"| {stat([v['end_err'] for v in g if v['end_err'] is not None])} | {sum(o)}/{len(o)} | {len(g)} |")
    P += ["", "| 기준선(모델 없음) | 낙상 시작 오차 |", "|---|---|"]
    P += [f"| {name} | {stat(v)} |" for name, v in baselines(list(events.values()), offsets)]
    base = "T1" if "T1" in notations else None
    if base and len(notations) > 1:
        P += ["", "| T1 대비 이벤트별 시작 오차 | 더 나음 | 같음 | 더 나쁨 |", "|---|---|---|---|"]
        for n in notations:
            if n == base:
                continue
            pairs = [(res[e, n]["start_err"], res[e, base]["start_err"]) for e, m in res
                     if m == n and (e, base) in res]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            P.append(f"| {n} | {sum(x < y for x, y in pairs)} | {sum(x == y for x, y in pairs)} "
                     f"| {sum(x > y for x, y in pairs)} |")
    return "\n".join(P)


def score(a):
    src = Path(a.score)
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    data = json.loads((src / "events.json").read_text(encoding="utf-8"))
    events = {e["event_id"]: e for e in data["events"]}
    calls = {}
    for line in (src / "calls.jsonl").read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        if c["rep"] == 1:
            calls[c["event_id"], c["notation"]] = c
    review, key = read_csv(a.mapping), read_csv(src / "order_key.csv")
    res = score_rows(review, key, events, calls)
    P = [f"E3 채점 (원본 run: {src.name}, mock={meta['mock']}, split={meta['split']}). 합격선 미정이라 판정하지 않음.",
         f"채점: {a.grader}",
         f"미검토 {len(key) - len(res)}/{len(key)}", "", score_table(res, events, data["tune_offsets"])]
    out = new_dir(a)
    write_csv(out / "order_review.csv", REVIEW_COLS, review)
    (out / "summary.txt").write_text("\n".join(P) + "\n", encoding="utf-8")
    print("\n".join(P) + f"\n\n저장: {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--notation", default="T1", help="쉼표로 여러 개: T0,T1,T2,T3 (기본 T1 = 명세 기본안)")
    ap.add_argument("--split", choices=["tune", "eval", "all"], default=None, help="all 은 --mock 에서만")
    ap.add_argument("--mock", action="store_true", help="모델 호출만 가짜(배관 점검, 결과 아님)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default=None)
    ap.add_argument("--key", default=None)
    ap.add_argument("--cauca-root", default=None, help="CAUCAFall 폴더(읽기만 함)")
    ap.add_argument("--gmncsa-root", default=None, help="GMNCSA24-FO 폴더(samples.json, data/)")
    ap.add_argument("--yolo-model", default=None, help="GMNCSA24 bbox 생성용 yolo11n.pt (내려받지 않음)")
    ap.add_argument("--limit", type=int, default=None, help="데이터셋별 앞에서 N건(스모크)")
    ap.add_argument("--pre-range", type=float, nargs=2, default=[1.0, 8.0], metavar=("최소", "최대"),
                    help="구간 시작 = entered - P 의 P 범위(초). E3 전용")
    ap.add_argument("--post-range", type=float, nargs=2, default=[1.0, 8.0], metavar=("최소", "최대"),
                    help="구간 끝 = started + N' 의 N' 범위(초). E3 전용")
    ap.add_argument("--jitter-seed", type=int, default=0, help="구간을 정하는 시드")
    ap.add_argument("--fps", type=float, default=1.0, help="구간에서 읽는 간격(E0-1 과 같음)")
    ap.add_argument("--clip-frames", type=int, default=8)
    ap.add_argument("--max-side", type=int, default=640)
    ap.add_argument("--tol-sec", type=float, default=1.0, help="bbox 를 프레임에 붙일 허용 시각 차")
    ap.add_argument("--t2-seed", type=int, default=0, help="T2 임의 시각·채점표 섞기 시드")
    ap.add_argument("--clip-max-tokens", type=int, default=900)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--repeat", type=int, default=1, help="같은 입력 반복(채점은 1회차만)")
    ap.add_argument("--gpu", default=None)
    ap.add_argument("--model-revision", default=None)
    ap.add_argument("--precision", default=None)
    ap.add_argument("--serving-image", default=None)
    ap.add_argument("--serving-note", default=None)
    ap.add_argument("--results-root", default=str(HERE / "results"))
    ap.add_argument("--score", default=None, metavar="RUN_DIR", help="채점: 끝난 run 폴더(읽기만 함)")
    ap.add_argument("--mapping", default=None, help="--score: match_index 를 채운 order_review.csv 복사본")
    ap.add_argument("--grader", default="AI 초안 채점(사람 확인 전)",
                    help="--score: 누가 연결했는지. 결과 머리에 적는다(DESIGN 11.7)")
    a = ap.parse_args()
    if a.score:
        if not a.mapping:
            ap.error("--score 에는 --mapping 이 필요합니다")
        return score(a)
    notations = [x.strip().upper() for x in a.notation.split(",") if x.strip()]
    if not notations or set(notations) - set(NOTATIONS) or len(set(notations)) != len(notations):
        ap.error(f"--notation 은 {','.join(NOTATIONS)} 중에서 겹치지 않게")
    miss = [n for n, ok in (("--split (all 은 --mock 만)", a.split and (a.split != "all" or a.mock)),
                            ("--model", a.mock or a.model), ("--cauca-root 또는 --gmncsa-root", a.cauca_root or a.gmncsa_root),
                            ("--yolo-model", not a.gmncsa_root or a.yolo_model), ("--pre-range/--post-range 는 0 < 최소 <= 최대",
                             all(0 < lo <= hi for lo, hi in (a.pre_range, a.post_range))),
                            ("--repeat>=1", a.repeat >= 1), ("--clip-frames>=2", a.clip_frames >= 2)) if not ok]
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    run(a, notations)


if __name__ == "__main__":
    main()
