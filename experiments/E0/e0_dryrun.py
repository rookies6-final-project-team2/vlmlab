#!/usr/bin/env python3
"""experiments/E0/e0_dryrun.py - E0(오탐 원인 분해) 드라이런: mock 이벤트 생성(make) + 집계(analyze)

기준 문서: 12/09 명세 (VLM 설계·실험 계획 v0.9 보완 — 실험 E0~E7)
  E0 = 튜닝셋의 오탐 대상마다 원인을 [감지 단계 오류 / 규칙 오류 / VLM이 고칠 수 있는 오류] 중 하나로 분류하고
       ROI 경계 지표(edge_dist_min, roi_flip_count)와 교차집계한다.
  산출물 = 원인별 비율표, VLM이 고칠 수 있는 오탐 비율(제거율 상한), 유형별 VLM 호출 대상 분해
  (12/05 점수 기반 선별은 폐지됨: quick 은 모든 이벤트, clip 은 배회·쓰러짐만, appearance 는 출동 확정 침입·이탈만)

!! make 가 만드는 값 중 mock_fields 열에 적힌 것은 가짜입니다. 이 도구의 숫자는 E0 결과가 아니라 도구 검증용입니다.
   실제 E0 때는 같은 열 구성의 CSV(아래 COLS)를 팀 라벨로 채워서 analyze 에 넣으면 됩니다.

사용 예
  python experiments/E0/e0_dryrun.py make    --sample-root D:\\gpu_test\\Sample --new-root D:\\gpu_test\\New_Sample --out events_mock.csv
  python experiments/E0/e0_dryrun.py analyze --csv events_mock.csv
  python experiments/E0/e0_dryrun.py analyze --csv events_mock.csv --out e0_report.txt
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
import uuid
from collections import Counter

ASSUMED_FPS = 30.0  # 라벨의 프레임 번호를 초로 바꿀 때 가정한 fps (영상 실제 fps 는 확인 안 함)
CAUSES = ["감지 단계 오류", "규칙 오류", "VLM이 고칠 수 있는 오류"]
# 라벨의 event_class 중 AIVIS 판정 종류(침입/배회/이탈)에 대응되는 것만 '진짜 이벤트' 로 쓴다.
TARGET_MAP = {
    "경계선을 통한 침입": "침입",
    "비정상적인 경로로의 침범": "침입",
    "특정 구역 내 지속 배회": "배회",
    "특정 인물을 뒤따라가며 배회": "배회",
    # 쓰러짐: 데이터셋 라벨 중 쓰러짐에 대응하는 event_class 가 확인되면 여기에 추가 (현재 샘플에서는 미확인)
}
TYPES = ("침입", "배회", "이탈", "쓰러짐")
CLIP_TYPES = ("배회", "쓰러짐")  # 12/09: 구간 판정(clip) 대상 유형
COLS = ["event_id", "source", "video", "view", "type", "truth", "fp_cause", "fp_kind", "is_ir",
        "conf_min", "conf_mean", "edge_dist_min", "roi_flip_count", "start_bbox_h",
        "bbox", "started_at_sec", "src_label", "mock_fields"]
MOCK_METRICS = "conf_min;conf_mean;edge_dist_min;roi_flip_count"


# --------------------------------------------------------------------------- make
def find_labels(root):
    out = []
    for dp, _, fs in os.walk(root):
        if "02.라벨링데이터" not in re.split(r"[\\/]", dp):
            continue
        out += [os.path.join(dp, f) for f in fs if f.lower().endswith(".json")]
    return sorted(out)


def parse_label(path):
    d = json.load(open(path, encoding="utf-8"))
    a = d.get("annotations", {})
    cls = a.get("event_class", "")
    vids = {v.get("view"): v for v in d.get("videos", [])}
    res = []
    for view, ev in (a.get("evidence") or {}).items():
        v = vids.get(view)
        if not v:
            continue
        w, h = v.get("width") or 1920, v.get("height") or 1080
        bb = (ev.get("obj_bbox") or [None])[0]
        nb = None
        if bb:
            nb = [min(max(bb[0] / w, 0), 1), min(max(bb[1] / h, 0), 1),
                  min(max(bb[2] / w, 0), 1), min(max(bb[3] / h, 0), 1)]
        m = re.search(r"프레임 범위 (\d+)~(\d+)", ev.get("evidence_text", ""))
        res.append({"event_class": cls, "video": v.get("filename", ""), "view": view, "bbox": nb,
                    "start_sec": int(m.group(1)) / ASSUMED_FPS if m else None})
    return res


def gen_metrics(rng, truth, cause):
    """원인별로 그럴듯한 (가짜) 엔진 값. 진짜는 대체로 경계에서 멀고 신뢰도 높음."""
    if truth == "진짜":
        flip = 1 if rng.random() < 0.15 else 0
        cmin = rng.uniform(0.40, 0.92)
        edge = rng.uniform(5, 40) if flip else rng.uniform(25, 400)
    elif cause == "감지 단계 오류":
        cmin, flip, edge = rng.uniform(0.18, 0.55), 0, rng.uniform(20, 300)
    elif cause == "규칙 오류":
        cmin, flip, edge = rng.uniform(0.50, 0.92), rng.choice([1, 1, 2, 3, 4]), rng.uniform(2, 45)
    else:
        cmin, flip, edge = rng.uniform(0.55, 0.95), (1 if rng.random() < 0.25 else 0), rng.uniform(15, 350)
    cmean = min(0.99, cmin + rng.uniform(0.03, 0.25))
    return round(cmin, 2), round(cmean, 2), round(edge, 1), flip


def fmt_bbox(b):
    return ",".join(f"{x:.3f}" for x in b) if b else ""


def cmd_make(a):
    rng = random.Random(a.seed)
    rows = []

    def add(**kw):
        r = {c: "" for c in COLS}
        r.update(kw)
        r["event_id"] = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        rows.append(r)

    labels = find_labels(a.sample_root)
    if not labels:
        sys.exit(f"{a.sample_root} 아래에서 02.라벨링데이터 의 라벨 JSON 을 찾지 못했습니다")
    real, other = [], []
    for p in labels:
        for ev in parse_label(p):
            (real if ev["event_class"] in TARGET_MAP else other).append(ev)

    def make_row(ev, source, truth, typ, cause, kind, mock, start_sec, bbox, is_ir=False):
        cmin, cmean, edge, flip = gen_metrics(rng, truth, cause)
        h = (bbox[3] - bbox[1]) if bbox else rng.uniform(0.08, 0.5)
        add(source=source, video=ev["video"], view=ev.get("view", ""), type=typ, truth=truth,
            fp_cause=cause, fp_kind=kind, is_ir=str(is_ir), conf_min=cmin, conf_mean=cmean,
            edge_dist_min=edge, roi_flip_count=flip, start_bbox_h=round(h, 3), bbox=fmt_bbox(bbox),
            started_at_sec=("" if start_sec is None else round(start_sec, 1)),
            src_label=ev.get("event_class", ""), mock_fields=mock)

    # 1) 진짜 이벤트: 라벨(유형·bbox·시작 시각)은 실제 값, 엔진 지표는 가짜
    for ev in real:
        make_row(ev, "sample", "진짜", TARGET_MAP[ev["event_class"]], "", "",
                 MOCK_METRICS + ";is_ir;started_at_sec(가정 fps %g)" % ASSUMED_FPS,
                 ev["start_sec"], ev["bbox"])

    # 2) 오탐 (a): AIVIS 판정 종류가 아닌 행동 영상을 엔진이 침입/배회로 오판정했다고 가정
    typ_w = (["침입"] * 10 + ["배회"] * 7 + ["이탈"] * 2 + ["쓰러짐"] * 1)  # 쓰러짐 가중치는 임의(도구 검증용)
    for ev in other:
        cause = rng.choices(CAUSES, weights=[0.2, 0.4, 0.4])[0]
        make_row(ev, "sample", "오탐", rng.choice(typ_w), cause, "다른 행동 영상을 오판정",
                 "truth;type;fp_cause;fp_kind;" + MOCK_METRICS + ";is_ir", ev["start_sec"], ev["bbox"])

    # 3) 오탐 (b): 진짜 이벤트 영상의 '이벤트 이전' 구간에서 오발화했다고 가정
    for ev in real:
        start = ev["start_sec"] if ev["start_sec"] else 6.0
        t = rng.uniform(1.0, max(1.5, start - 3.0))
        cause = rng.choices(CAUSES, weights=[0.15, 0.55, 0.30])[0]
        make_row(ev, "sample", "오탐", TARGET_MAP[ev["event_class"]], cause, "이벤트 이전 구간 오발화",
                 "truth;fp_cause;fp_kind;" + MOCK_METRICS + ";is_ir;started_at_sec", t, ev["bbox"])

    # 4) 오탐 (c): New_Sample(새벽·야간 포함) 영상 일부를 환경 오탐으로 가정. 라벨 내용은 확인하지 않음.
    pool = []
    if a.new_root and os.path.isdir(a.new_root):
        for dp, _, fs in os.walk(a.new_root):
            if "video" in re.split(r"[\\/]", dp):
                pool += [(os.path.join(dp, f), f) for f in fs if f.lower().endswith(".mp4")]
    pool.sort()
    for path, fname in rng.sample(pool, min(a.new_count, len(pool))):
        x1, y1 = rng.uniform(0.05, 0.6), rng.uniform(0.1, 0.5)
        bbox = [x1, y1, x1 + rng.uniform(0.04, 0.2), y1 + rng.uniform(0.1, 0.45)]
        bbox = [min(v, 1.0) for v in bbox]
        night = "야간" in path
        cause = rng.choices(CAUSES, weights=[0.5, 0.2, 0.3])[0]
        make_row({"video": fname, "view": "", "event_class": ""}, "new_sample", "오탐",
                 rng.choice(typ_w), cause, "야간·새벽 환경 오탐",
                 "truth;type;fp_cause;fp_kind;" + MOCK_METRICS + ";is_ir;bbox;started_at_sec",
                 rng.uniform(2, 15), bbox, is_ir=night)

    rng.shuffle(rows)
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    n_fp = sum(1 for r in rows if r["truth"] == "오탐")
    print(f"mock 이벤트 {len(rows)}건 생성 (진짜 {len(rows) - n_fp}, 오탐 {n_fp}) -> {a.out}")
    print("! mock_fields 열에 적힌 값은 가짜입니다. 다음: python experiments/E0/e0_dryrun.py analyze --csv " + a.out)
    return 0


# --------------------------------------------------------------------------- analyze
def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pct(n, d):
    return f"{n / d * 100:.0f}%" if d else "-"


def is_boundary(r):
    e, f = num(r["edge_dist_min"]), num(r["roi_flip_count"])
    return (e is not None and e < 30) or (f is not None and f >= 1)


def cmd_analyze(a):
    with open(a.csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit("이벤트가 없습니다")
    out = []
    P = out.append
    true_r = [r for r in rows if r["truth"] == "진짜"]
    fp = [r for r in rows if r["truth"] == "오탐"]
    mock = any(r.get("mock_fields") for r in rows)

    P(f"E0 집계: 이벤트 {len(rows)}건 (진짜 {len(true_r)}, 오탐 {len(fp)})  [{a.csv}]")
    if mock:
        P("※ mock_fields 에 적힌 값은 가짜입니다. 아래 수치는 도구 검증용이며 E0 결과로 쓰면 안 됩니다.")
    P("")
    P("1) 구성")
    P("| 유형 | 진짜 | 오탐 |")
    P("|---|---|---|")
    for t in TYPES:
        P(f"| {t} | {sum(r['type'] == t for r in true_r)} | {sum(r['type'] == t for r in fp)} |")

    P("")
    P("2) 오탐 원인별 비율")
    cnt = Counter(r["fp_cause"] or "(미라벨)" for r in fp)
    P("| 원인 | 건수 | 비율 |")
    P("|---|---|---|")
    for c in CAUSES + ["(미라벨)"]:
        if cnt.get(c) or c in CAUSES:
            P(f"| {c} | {cnt.get(c, 0)} | {pct(cnt.get(c, 0), len(fp))} |")
    fixable = cnt.get("VLM이 고칠 수 있는 오류", 0)
    P(f"-> VLM이 고칠 수 있는 오탐 비율(오탐 제거율 상한) = {fixable}/{len(fp)} = {pct(fixable, len(fp))}")
    if cnt.get("(미라벨)"):
        P(f"   (원인 미라벨 {cnt['(미라벨)']}건은 비율 계산에 분모로만 포함됨)")

    P("")
    P("3) ROI 경계 지표 교차집계  (경계 = edge_dist_min < 30px 또는 roi_flip_count >= 1)")
    P("| 구분 | 경계 해당 | 경계 비해당 | 해당 비율 |")
    P("|---|---|---|---|")
    groups = [("진짜 이벤트", true_r)] + [(f"오탐 / {c}", [r for r in fp if r["fp_cause"] == c]) for c in CAUSES] \
        + [("오탐 전체", fp)]
    for name, g in groups:
        b = sum(is_boundary(r) for r in g)
        P(f"| {name} | {b} | {len(g) - b} | {pct(b, len(g))} |")

    P("")
    P("4) 유형별 VLM 호출 대상 (12/09 규칙: quick=전체, clip=배회·쓰러짐만, appearance=출동 확정 침입·이탈만)")
    P("| 유형 | 전체 | 진짜 | 오탐 | quick 호출 | clip 호출 | VLM이 고칠 수 있는 오탐 | 그중 clip 대상 |")
    P("|---|---|---|---|---|---|---|---|")
    fix_r = [r for r in fp if r["fp_cause"] == "VLM이 고칠 수 있는 오류"]
    for t in TYPES:
        g = [r for r in rows if r["type"] == t]
        fx = [r for r in fix_r if r["type"] == t]
        clip_n = len(g) if t in CLIP_TYPES else 0
        P(f"| {t} | {len(g)} | {sum(r['truth'] == '진짜' for r in g)} | {sum(r['truth'] == '오탐' for r in g)} "
          f"| {len(g)} | {clip_n} | {len(fx)} | {len(fx) if t in CLIP_TYPES else 0} |")
    in_clip = sum(r["type"] in CLIP_TYPES for r in fix_r)
    P(f"-> VLM이 고칠 수 있는 오탐 {len(fix_r)}건 중 clip 대상 유형 {in_clip}건 ({pct(in_clip, len(fix_r))}), "
      f"나머지 {len(fix_r) - in_clip}건은 quick(is_person)으로만 걸러짐")
    n_clip = sum(r["type"] in CLIP_TYPES for r in rows)
    P(f"   clip 호출 비율(전체 이벤트 대비) = {n_clip}/{len(rows)} = {pct(n_clip, len(rows))}")
    P("(점수·임계값 선별은 폐지됨. 호출 대상은 유형으로만 결정. 재판단은 기본 꺼짐)")

    text = "\n".join(out)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"\n저장: {a.out}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="E0 오탐 원인 분해 드라이런 (mock 생성 + 집계)",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="mock 이벤트 CSV 생성")
    m.add_argument("--sample-root", default=r"D:\gpu_test\Sample", help="02.라벨링데이터 가 들어 있는 상위 폴더")
    m.add_argument("--new-root", default=r"D:\gpu_test\New_Sample")
    m.add_argument("--new-count", type=int, default=8, help="New_Sample 에서 오탐으로 쓸 영상 수")
    m.add_argument("--seed", type=int, default=20261205)
    m.add_argument("--out", default="events_mock.csv")
    m.set_defaults(func=cmd_make)
    z = sub.add_parser("analyze", help="E0 집계표 출력")
    z.add_argument("--csv", default="events_mock.csv")
    z.add_argument("--out", default=None, help="리포트 텍스트 저장 경로")
    z.set_defaults(func=cmd_analyze)
    a = ap.parse_args()
    sys.exit(a.func(a))


if __name__ == "__main__":
    main()
