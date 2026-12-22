#!/usr/bin/env python3
"""experiments/E3/e3_runner.py - E3: 시간 표기 T0~T3 에 따른 시각 오차·순서 정답률 (라벨 bbox 입력 기준)

기준: 12/09 명세 4.1·4.2(시간 표기), 8.4(시각 오차·순서 정답률). 실행법·라벨·해석은 experiments/E3/README.md.
  시각 오차 = |모델이 말한 사건 시각 - 라벨 시각|(초), 중앙값과 최대값
  순서 정답률 = timeline 사건 순서가 라벨과 일치한 사건 비율 (사람이 order_review.csv 를 채운 뒤 --score 로 계산)

같은 이벤트·같은 프레임에 시간 표기만 바꿔 clip 을 부른다. --mock 결과는 결과가 아니다. 데이터는 읽기만 한다.

  python experiments/E3/e3_runner.py --run-id e3-run01 --mock --notation T0,T1,T2,T3 --pad-sec 3
  python experiments/E3/e3_runner.py --score <run 폴더> --mapping <채운 order_review.csv> --run-id e3-order01
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import re
import statistics
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "E0-1"))
import cctv_loader  # noqa: E402
import e0_1_runner as e01  # noqa: E402
from vlm import contract, core, dataset, judge  # noqa: E402

PROMPT_VERSION = "e3-v0.1"
NOTATIONS = ("T0", "T1", "T2", "T3")
LABEL_FPS = 30.0  # '프레임 범위'의 fps. 범위 길이/캡션의 초에서 30 으로 확인(제공처 문서로는 확인 못 함, README)
RANGE_RE = re.compile(r"프레임 범위\s*(\d+)\s*~\s*(\d+)")
STEP_HINT = ("- timeline 에는 대상의 행동 단계를 시간 순서대로 쓰세요. 첫 항목의 t_sec 는 대상의 행동이 시작된 시점, "
             "마지막 항목의 t_sec 는 그 행동이 끝난 시점입니다.\n")
REVIEW_COLS = ["event_id", "notation", "rep", "step_no", "label_step", "model_timeline", "match_index"]
SUMMARY_COLS = ["event_id", "notation", "rep", "http", "clip_start_sec", "clip_end_sec", "frames", "bbox_frames",
                "label_start_sec", "label_end_sec", "model_start_sec", "model_end_sec", "start_err_sec",
                "end_err_sec", "n_timeline", "error"]


# --------------------------------------------------------------------------- 라벨
def hint_times(hints, lo, hi):
    """근거 frame_id -> 영상 초(못 정하면 None). 라벨에 30fps 번호와 절반(15fps) 번호가 섞여 있어 '프레임 범위' 안에 드는 쪽을 고른다."""
    inside = lambda f: lo - 1 <= f <= hi + 1  # noqa: E731
    for k in (1, 2):  # 근거 전체가 한 기준으로 맞으면 그 기준
        if all(inside(h * k) for h in hints):
            return [h * k / LABEL_FPS for h in hints]
    return [h / LABEL_FPS if inside(h) else h * 2 / LABEL_FPS if inside(h * 2) else None for h in hints]


def label_event(label, view):
    """라벨 1개 시점 -> {start, end, steps, hints:[(t, bbox_px)], clock_sec} 또는 (None, 사유)."""
    ann = label["annotations"]
    ev = ann["evidence"].get(view)
    cap = ann["caption"].get(view)
    if ev is None or cap is None:
        return None, "근거나 캡션에 이 시점이 없음"
    m = RANGE_RE.search(ev.get("evidence_text", ""))
    if not m or int(m[2]) <= int(m[1]):
        return None, "evidence_text 에 '프레임 범위 a~b' 가 없음"
    tids = {str(x) for x in ev["obj_id"]}
    if len(tids) != 1 or "," in next(iter(tids)):
        return None, f"obj_id 가 하나가 아님: {sorted(tids)}"
    lo, hi = int(m[1]), int(m[2])
    hints = [(t, b) for t, b in zip(hint_times(ev["frame_id"], lo, hi), ev["obj_bbox"]) if t is not None]
    if not hints:
        return None, "범위 안에 드는 근거 frame_id 가 없음"
    video = next(v for v in label["videos"] if v["view"] == view)
    h, mi, s = map(int, video["time"].split(":"))
    return {"start": lo / LABEL_FPS, "end": hi / LABEL_FPS, "steps": [cap["cot"][k] for k in sorted(cap["cot"])],
            "hints": hints, "track_id": int(next(iter(tids))), "clock_sec": h * 3600 + mi * 60 + s}, None


def candidates(a):
    """(event_id, 시점, 라벨, 영상 경로를 돌려주는 함수|None). clip 대상인 배회만(쓰러짐 라벨은 README)."""
    if a.dataset == "sample2":
        for s in dataset.scan_sample2(a.datasets_root):
            if s["type"] != "loitering":
                continue
            label = dataset.load_json(s["label"])
            for view, video in sorted(s["videos"].items()):
                yield f"Sample2:{s['id']}:{view}", view, label, (lambda p=video: p) if video.exists() else None
        return
    labels = cctv_loader.read_labels(a.cctv_root, a.cctv_split)
    if not labels:
        sys.exit(f"라벨 zip 이 없습니다: {Path(a.cctv_root) / a.cctv_split / '02.라벨링데이터'}")
    near = set()
    if a.cctv_split == "Training":
        evaluation = cctv_loader.read_labels(a.cctv_root, "Validation")
        if not evaluation:
            sys.exit("Validation 라벨이 없어 평가용과 가까운 촬영을 뺄 수 없습니다. VL_*.zip 을 함께 두세요")
        near = cctv_loader.near_evaluation(labels, evaluation)
    if a.video_cache:
        cctv_loader.check_cache(a.video_cache, [a.cctv_root, ROOT / "datasets", a.datasets_root])
    videos = cctv_loader.Videos(a.cctv_root, a.cctv_split, a.video_cache)
    used = 0
    for etype, sid, label in labels:
        if etype != "loitering" or sid in near:
            continue
        if a.limit and used >= a.limit:
            break
        names = sorted((v["view"], v["filename"]) for v in label["videos"])
        used += any(videos.has(n) for _, n in names)
        for view, name in names:
            yield (f"CCTV:{a.cctv_split}:{sid}:{view}", view, label,
                   (lambda n=name: videos.path(n)) if videos.has(name) else None)


def events(a):
    evs, skipped = [], []
    for eid, view, label, video in candidates(a):
        lab, why = label_event(label, view)
        if lab and video is None:
            lab, why = None, "영상 없음"
        if not lab:
            skipped.append({"event_id": eid, "reason": why})
            continue
        evs.append(dict(lab, event_id=eid, camera_id=view, video=video()))
    return evs, skipped


# --------------------------------------------------------------------------- 입력
def clip_input(ev, a):
    """라벨 구간 앞뒤 pad 초를 같은 간격의 프레임 clip_frames 장으로. 반환 (시작, 끝, fps, [(t, jpg, bbox|None)])."""
    info = dataset.video_info(ev["video"])
    start, end = max(ev["start"] - a.pad_sec, 0.0), min(ev["end"] + a.pad_sec, info["duration_sec"])
    fps = a.clip_frames / (end - start)
    frames = dataset.read_frames(ev["video"], start, end, fps, a.max_side)[: a.clip_frames]
    boxes = [None] * len(frames)
    for t, px in ev["hints"]:  # 근거 박스는 가장 가까운 프레임에만 (보간하지 않음)
        i = min(range(len(frames)), key=lambda k: abs(frames[k][0] - t), default=None)
        if i is not None and abs(frames[i][0] - t) <= max(a.tol_sec, 0.5 / fps):
            boxes[i] = dataset.bbox_norm(px, info["width"], info["height"])
    return start, end, fps, [(t, jpg, b) for (t, jpg), b in zip(frames, boxes)]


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


def make_build_clip(notation: str, clock_sec: float, fps: float):
    """core.build_clip 자리에 끼울 함수. 규칙 충족 시각(started_rel)은 라벨 시작 시각이 새지 않게 넣지 않는다."""
    def build(frames, bbox, is_ir, ev, etype, started_rel=None, schema=None, concise=False,
              track_id=1, frame_bboxes=None):
        t0 = frames[0][0]
        rel = [(ts - t0) / 1000 for ts, _ in frames]
        wall0 = clock_sec + (t0 - e01.BASE_TS_MS) / 1000  # 클립 첫 프레임의 현지 시각(라벨의 촬영 시각 + 영상 위치)
        how = {"T0": "- 프레임은 시간 순서대로 주어집니다. timeline 의 t_sec 는 클립 시작 후 경과 초입니다.\n",
               "T1": "- 각 프레임 앞의 [t=+N.Ns] 는 클립 시작 후 경과 시간입니다. timeline 의 t_sec 도 같은 기준입니다.\n",
               "T2": "- 각 프레임 앞의 [HH:MM:SS] 는 촬영 현지 시각입니다. timeline 의 t_sec 는 첫 프레임 시각부터의 경과 초입니다.\n",
               "T3": "- 프레임은 영상으로 주어집니다. timeline 의 t_sec 는 영상 시작 후 경과 초입니다.\n"}[notation]
        head = (
            "규칙(ROI RULE)이 아래 이벤트를 판정했습니다. 시간 순서대로 주어진 프레임을 보고 이 이벤트가 실제 상황인지 확인하세요.\n"
            f"- 이벤트 종류: {etype}\n- 대상 event_id: {ev}, track_id: {track_id}\n"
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
    """--mock: E0-1 의 가짜 응답에 timeline 3개만 채운다(시각 오차·순서 채점 배관용, 값은 가짜)."""
    r = e01.mock_call_vlm(cfg, messages, max_tokens, timeout)
    j = json.loads(r["text"])
    j["timeline"] = [{"t_sec": t, "note": f"mock {i}"} for i, t in enumerate((1.0, 2.0, 3.0), 1)]
    return dict(r, text=json.dumps(j, ensure_ascii=False))


def call_clip(ev, a, cfg, notation, clip):
    start, end, fps, frames = clip
    ms = lambda t: e01.BASE_TS_MS + round(t * 1000)  # noqa: E731
    first = next((b for _, _, b in frames if b is not None), None)
    req = {"event_id": ev["event_id"], "type": "loitering", "is_ir": False, "attempt": 1, "stage": "clip",
           # started_at·entered_at 은 요청 검증용 값이다(프롬프트에 넣지 않는다)
           "started_at": ms(ev["start"]), "entered_at": ms(start), "track_id": ev["track_id"], "rule": {},
           "camera_id": ev["camera_id"], "clip": {"start_ts": ms(start), "end_ts": ms(end)},
           "frames": [{"ts": ms(ev["start"]), "objects": [{"track_id": ev["track_id"], "bbox": first or [0, 0, 1, 1]}]}]}
    original = core.build_clip
    core.build_clip = make_build_clip(notation, ev["clock_sec"], fps)
    try:
        return judge.judge(req, cfg, load_image=lambda f: b"",
                           frame_source=lambda r: [(ms(t), jpg, b) for t, jpg, b in frames],
                           timeout=a.timeout, quick_max_tokens=1, clip_max_tokens=a.clip_max_tokens)
    finally:
        core.build_clip = original


def make_row(ev, notation, rep, rec):
    body = rec.get("response") or {}
    tl = body.get("timeline") or [] if rec.get("http") == 200 else []
    times = [(x["ts"] - e01.BASE_TS_MS) / 1000 for x in tl]
    row = {"event_id": ev["event_id"], "notation": notation, "rep": rep, "http": rec.get("http") or "",
           "clip_start_sec": rec.get("clip_start_sec", ""), "clip_end_sec": rec.get("clip_end_sec", ""),
           "frames": rec.get("frames", ""), "bbox_frames": rec.get("bbox_frames", ""),
           "label_start_sec": round(ev["start"], 3), "label_end_sec": round(ev["end"], 3),
           "model_start_sec": "", "model_end_sec": "", "start_err_sec": "", "end_err_sec": "",
           "n_timeline": len(tl),
           "error": "" if rec.get("http") == 200 else str(rec.get("error") or body.get("error") or body)[:300]}
    if times:
        row.update(model_start_sec=round(times[0], 3), model_end_sec=round(times[-1], 3),
                   start_err_sec=round(abs(times[0] - ev["start"]), 3), end_err_sec=round(abs(times[-1] - ev["end"]), 3))
    return row


def stat(vals):
    return f"{statistics.median(vals):.2f} / {max(vals):.2f} (n={len(vals)})" if vals else "산출 불가 (n=0)"


def summarize(rows, skipped, notations, mock):
    P = ["E3 집계 (라벨 bbox 입력 기준). 합격선 미정이라 판정하지 않음."]
    if mock:
        P.append("※ --mock: 모델 응답이 가짜다. 아래 숫자는 배관 확인용이며 결과가 아니다.")
    P += ["시각 오차(초) = 중앙값 / 최대값. 시작 = timeline 첫 항목, 끝 = 마지막 항목 (1회차만, E3 의 해석).", "",
          "| 표기 | 시작 시각 오차 | 끝 시각 오차 | timeline 없음·호출 실패 |", "|---|---|---|---|"]
    first = [r for r in rows if r["rep"] == 1]
    for n in notations:
        g = [r for r in first if r["notation"] == n]
        ok = [r for r in g if r["start_err_sec"] != ""]
        P.append(f"| {n} | {stat([r['start_err_sec'] for r in ok])} | {stat([r['end_err_sec'] for r in ok])} "
                 f"| {len(g) - len(ok)}/{len(g)} |")
    one = [r for r in first if r["notation"] == notations[0] and r["clip_start_sec"] != ""]
    P.append(f"| (기준선: 클립 처음·끝을 그대로 답함) | {stat([r['label_start_sec'] - r['clip_start_sec'] for r in one])} "
             f"| {stat([r['clip_end_sec'] - r['label_end_sec'] for r in one])} | - |")
    P += ["", "순서 정답률: order_review.csv 의 match_index 를 채운 뒤 --score 로 계산한다(자동 채점하지 않음)."]
    if "T0" in notations:
        P.append("T0 는 시간 정보가 없어 t_sec 가 추측이다. 순서 비교가 주 용도다.")
    if skipped:
        reasons = {}
        for s in skipped:
            key = s["reason"].split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
        P.append("제외(사유별 건수, 목록은 meta.json): " + ", ".join(f"{k} {v}" for k, v in reasons.items()))
    return "\n".join(P)


def write_csv(path, cols, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def new_dir(a):
    out = Path(a.results_root) / f"{datetime.now():%Y-%m-%d_%H%M}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다
    return out


def run(a, notations):
    evs, skipped = events(a)
    if not evs:
        sys.exit("이벤트가 없습니다: " + "; ".join(f"{s['event_id']} {s['reason']}" for s in skipped[:5]))
    core.call_vlm = mock_call_vlm if a.mock else e01.REAL_CALL_VLM
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}
    core.PROMPT_VERSION = PROMPT_VERSION
    out, rows, review = new_dir(a), [], []
    with open(out / "calls.jsonl", "w", encoding="utf-8") as f:
        for rep in range(1, a.repeat + 1):
            for ev in evs:
                try:
                    clip, err = clip_input(ev, a), None
                except Exception as e:
                    clip, err = None, f"{type(e).__name__}: {e}"
                for n in notations:  # 같은 프레임을 표기만 바꿔 연달아 부른다
                    rec = {"http": None, "error": err}
                    if clip:
                        rec = {"clip_start_sec": round(clip[0], 3), "clip_end_sec": round(clip[1], 3),
                               "frames": len(clip[3]), "bbox_frames": sum(b is not None for *_, b in clip[3])}
                        try:
                            rec["http"], rec["response"] = call_clip(ev, a, cfg, n, clip)
                        except Exception as e:  # 한 호출의 실패가 전체를 멈추지 않게
                            rec.update(http=None, error=f"{type(e).__name__}: {e}")
                    f.write(json.dumps({"event_id": ev["event_id"], "notation": n, "rep": rep, **rec},
                                       ensure_ascii=False) + "\n")
                    f.flush()
                    row = make_row(ev, n, rep, rec)
                    rows.append(row)
                    tl = (rec.get("response") or {}).get("timeline") or [] if rec.get("http") == 200 else []
                    shown = " | ".join(f"{i}) {x['note']}" for i, x in enumerate(tl, 1))
                    review += [{"event_id": ev["event_id"], "notation": n, "rep": rep, "step_no": i, "label_step": s,
                                "model_timeline": shown, "match_index": ""} for i, s in enumerate(ev["steps"], 1)]
                    print(f"[rep {rep}] {ev['event_id']} {n}: http={row['http']} 시작 오차={row['start_err_sec']}")
    write_csv(out / "summary.csv", SUMMARY_COLS, rows)
    write_csv(out / "order_review.csv", REVIEW_COLS, review)
    text = summarize(rows, skipped, notations, a.mock)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    meta = {"experiment": "E3", "run_id": a.run_id, "mock": a.mock, "git_rev": e01.git_rev(), "model": cfg["model"],
            "model_revision": a.model_revision, "precision": a.precision, "serving_image": a.serving_image,
            "serving_note": a.serving_note, "gpu": a.gpu, "base": a.base, "prompt_version": PROMPT_VERSION,
            "input_kind": "라벨 bbox 입력 기준(이상적 입력)", "notations": notations,
            "dataset": a.dataset if a.dataset == "sample2" else f"cctv-{a.cctv_split}",
            "dataset_version": (e01.dataset_fingerprint(a.datasets_root) if a.dataset == "sample2"
                                else cctv_loader.fingerprint(a.cctv_root, a.cctv_split)),
            "pad_sec": a.pad_sec, "clip_frames": a.clip_frames, "max_side": a.max_side, "tol_sec": a.tol_sec,
            "clip_max_tokens": a.clip_max_tokens, "timeout": a.timeout, "repeat": a.repeat, "limit": a.limit,
            "label_fps": LABEL_FPS,
            "assumptions": {"label_time": "evidence_text 의 '프레임 범위' / 30 (제공처 문서 미확인)",
                            "window": "라벨 시작-pad ~ 라벨 끝+pad (명세의 clip 구간 공식이 아님)",
                            "rule_time": "규칙 충족 시각은 프롬프트에 넣지 않음",
                            "model_time": "timeline 첫 항목 = 시작, 마지막 항목 = 끝",
                            "T2_clock": "라벨 videos[].time + 영상 위치"},
            "n_events": len(evs), "skipped": skipped}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")


# --------------------------------------------------------------------------- 순서 채점
def score_order(rows):
    """채운 order_review 행 -> {표기: {"ok","n","unreviewed"}}. 1회차만.
    match_index = 라벨 단계에 해당하는 timeline 항목 번호(1부터), 없으면 0. 빈 칸이 있는 이벤트는 '미검토'로 뺀다.
    이벤트 1건의 정답 = 모든 단계가 서로 다른 항목에 연결되고 번호가 라벨 순서대로 커짐."""
    groups = {}
    for r in rows:
        if int(r["rep"]) == 1:
            groups.setdefault((r["notation"], r["event_id"]), []).append(r)
    res = {}
    for (n, eid), g in groups.items():
        x = res.setdefault(n, {"ok": 0, "n": 0, "unreviewed": 0})
        g.sort(key=lambda r: int(r["step_no"]))
        raw = [str(r["match_index"]).strip() for r in g]
        if not all(raw):
            x["unreviewed"] += 1
            continue
        idx = [int(v) for v in raw]
        items = len(re.findall(r"(?:^| \| )\d+\) ", g[0]["model_timeline"]))
        if any(v < 0 or v > items for v in idx):
            raise SystemExit(f"{eid} {n}: match_index 는 0~{items} 이어야 합니다: {idx}")
        x["n"] += 1
        x["ok"] += all(v > 0 for v in idx) and all(p < q for p, q in zip(idx, idx[1:]))
    return res


def score(a):
    src = Path(a.score)
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    with open(a.mapping, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    res = score_order(rows)
    P = [f"E3 순서 정답률 (원본 run: {src.name}, mock={meta['mock']}). 합격선 미정이라 판정하지 않음.", "",
         "| 표기 | 순서 정답 (분자/분모) | 미검토 |", "|---|---|---|"]
    P += [f"| {n} | {r['ok']}/{r['n']} | {r['unreviewed']} |" for n, r in sorted(res.items())]
    out = new_dir(a)
    write_csv(out / "order_review.csv", REVIEW_COLS, rows)
    (out / "summary.txt").write_text("\n".join(P) + "\n", encoding="utf-8")
    print("\n".join(P) + f"\n\n저장: {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--notation", default="T1", help="쉼표로 여러 개: T0,T1,T2,T3 (기본 T1 = 명세 기본안)")
    ap.add_argument("--mock", action="store_true", help="모델 호출만 가짜(배관 점검, 결과 아님)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default=None)
    ap.add_argument("--key", default=None)
    ap.add_argument("--dataset", choices=["sample2", "cctv"], default="sample2")
    ap.add_argument("--datasets-root", default=str(ROOT / "datasets"))
    ap.add_argument("--cctv-root", default=None, help="다각도 데이터의 '2.데이터(NIA)' 폴더(읽기만 함)")
    ap.add_argument("--cctv-split", choices=["Training", "Validation"], default="Training")
    ap.add_argument("--video-cache", default=None, help="zip 안의 영상을 풀 임시 폴더(원본 밖)")
    ap.add_argument("--limit", type=int, default=None, help="cctv: 앞(장면 ID 순)에서 쓸 배회 장면 수")
    ap.add_argument("--pad-sec", type=float, default=None, help="라벨 구간 앞뒤에 붙일 초 (명세에 없음, 직접 정함)")
    ap.add_argument("--clip-frames", type=int, default=8, help="러너 설정(명세 미정)")
    ap.add_argument("--max-side", type=int, default=640, help="러너 설정(E5 에서 정함)")
    ap.add_argument("--tol-sec", type=float, default=1.0, help="근거 bbox 를 프레임에 붙일 허용 시각 차")
    ap.add_argument("--clip-max-tokens", type=int, default=900)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--repeat", type=int, default=1, help="같은 입력 반복(집계는 1회차만)")
    ap.add_argument("--gpu", default=None)
    ap.add_argument("--model-revision", default=None)
    ap.add_argument("--precision", default=None)
    ap.add_argument("--serving-image", default=None)
    ap.add_argument("--serving-note", default=None)
    ap.add_argument("--results-root", default=str(HERE / "results"))
    ap.add_argument("--score", default=None, metavar="RUN_DIR", help="순서 채점: 끝난 run 폴더(읽기만 함)")
    ap.add_argument("--mapping", default=None, help="--score: match_index 를 채운 order_review.csv 복사본")
    a = ap.parse_args()
    if a.score:
        if not a.mapping:
            ap.error("--score 에는 --mapping 이 필요합니다")
        return score(a)
    notations = [x.strip().upper() for x in a.notation.split(",") if x.strip()]
    if not notations or set(notations) - set(NOTATIONS) or len(set(notations)) != len(notations):
        ap.error(f"--notation 은 {','.join(NOTATIONS)} 중에서 겹치지 않게")
    miss = [n for n, ok in (("--pad-sec", a.pad_sec is not None and a.pad_sec >= 0),
                            ("--model", a.mock or a.model), ("--cctv-root", a.dataset == "sample2" or a.cctv_root),
                            ("--repeat>=1", a.repeat >= 1), ("--clip-frames>=2", a.clip_frames >= 2)) if not ok]
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    run(a, notations)


if __name__ == "__main__":
    main()
