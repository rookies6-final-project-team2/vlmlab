"""experiments/E0-1/review_loiter.py - MEVA 배회 구성 오탐(튜닝 카메라)을 사람이 눈으로 확인한다.

왼쪽 위: 30초 구간 재생(약 4배속, 반복) / 오른쪽 위: 상자 확대 / 아래: 모델이 보게 될 8장의 상자 부분.
  1: 오탐 맞음(상자 안 사람이 바뀌었거나 사람이 아님)   2: 오탐 아님(같은 사람으로 보임)   3: 눈으로 구분 불가
  b: 이전 것 다시 / 스페이스: 일시정지 / q: 저장하고 끝(다시 실행하면 이어서)
MEVA 원본은 읽기만 하고, 판정은 --out(레포·데이터 폴더 밖 파일)에 건마다 저장한다.

  python experiments/E0-1/review_loiter.py --meva-root <MEVA> --yolo-model <yolo11n.pt> --cache <목록.json> --out <판정.json> [--build-only]
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_loader as pl
from vlm import core, dataset

WINDOW_SEC, STEP = 3.0, 3  # clip 끝 = 판정 + 3초(임시), 재생은 3프레임마다
VW, VH, ZW, CW, CH = 960, 540, 480, 180, 270
KEYS = {ord("1"): "fp", ord("2"): "not_fp", ord("3"): "unsure"}


def build(a):
    cache = Path(a.cache)
    if cache.is_file():
        return json.loads(cache.read_text(encoding="utf-8"))
    evs, _ = pl.meva_loiter_fp(a.meva_root, WINDOW_SEC, pl.yolo_all(a.yolo_model))
    out = [{**e, "video": str(e["video"])} for e in evs if e["split"] == "tune"]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def load(cv2, ev):
    """구간 프레임(줄인 것), 확대 조각, 모델이 볼 8장 조각 띠, 바뀌는 시각."""
    import numpy as np
    fps = dataset.video_info(Path(ev["video"]))["fps"]
    boxes = {round(b["t_sec"] * fps): b["bbox"] for b in ev["boxes"]}
    keys = sorted(boxes)
    t0 = ev["started_sec"]
    lo, hi = max(t0 - core.clip_pre_sec(pl.MEVA_LOITER_SEC), 0.0), t0 + WINDOW_SEC
    picks = [round((lo + (hi - lo) * i / 7) * fps) for i in range(8)]
    first, last = min(keys[0], picks[0]), max(keys[-1], picks[-1])
    m = re.search(r"를 프레임 ([\d,]+) 에서", ev["note"])
    cuts = [int(x) / fps for x in m[1].split(",")] if m else []

    def crop(img, box, w, h):
        H, W = img.shape[:2]
        x1, y1, x2, y2 = box[0] * W, box[1] * H, box[2] * W, box[3] * H
        half_h = max((y2 - y1) * 0.65, (x2 - x1) * 0.65 * h / w, 20)
        half_w = half_h * w / h
        M = np.float32([[w / (2 * half_w), 0, -((x1 + x2) / 2 - half_w) * w / (2 * half_w)],
                        [0, h / (2 * half_h), -((y1 + y2) / 2 - half_h) * h / (2 * half_h)]])
        return cv2.warpAffine(img, M, (w, h))

    def near(n):
        return boxes[min(keys, key=lambda k: abs(k - n))]

    cap = cv2.VideoCapture(ev["video"])
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    frames, stills = [], {}
    for n in range(first, last + 1):
        ok, img = cap.read()
        if not ok:
            break
        box = near(n)
        H, W = img.shape[:2]
        marked = img.copy()  # 확대·8장 조각에도 어느 사람이 상자 안인지 보이게 표시
        cv2.rectangle(marked, (int(box[0] * W), int(box[1] * H)), (int(box[2] * W), int(box[3] * H)), (0, 0, 255), 1)
        for i, p in enumerate(picks):
            if p == n:
                c = crop(marked, box, CW, CH)
                cv2.putText(c, f"{i + 1}: {n / fps - first / fps:.0f}s", (6, 22), 0, 0.6, (0, 255, 255), 2)
                stills[i] = c
        if (n - first) % STEP == 0:
            zoom = crop(marked, box, ZW, VH)
            small = cv2.resize(img, (VW, VH))
            cv2.rectangle(small, (int(box[0] * VW), int(box[1] * VH)), (int(box[2] * VW), int(box[3] * VH)), (0, 0, 255), 2)
            frames.append((n / fps, np.hstack([small, zoom])))
    cap.release()
    strip = np.hstack([stills.get(i, np.zeros((CH, CW, 3), np.uint8)) for i in range(8)])
    return frames, strip, cuts, first / fps


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--meva-root", required=True)
    ap.add_argument("--yolo-model", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args(argv)
    for p in (a.cache, a.out):
        if Path(a.meva_root).resolve() in Path(p).resolve().parents:
            raise SystemExit("--cache·--out 은 MEVA 폴더 밖이어야 합니다")
    evs = build(a)
    kinds = {}
    for e in evs:
        k = e["event_id"].split(":")[2]
        kinds[k] = kinds.get(k, 0) + 1
    print(f"튜닝용 {len(evs)}건: {kinds}")
    if a.build_only:
        return
    import cv2
    import numpy as np
    out = Path(a.out)
    done = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    cv2.namedWindow("loiter review", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("loiter review", VW + ZW, VH + CH)
    i = next((k for k, e in enumerate(evs) if e["event_id"] not in done), len(evs))
    while i < len(evs):
        ev = evs[i]
        kind = ev["event_id"].split(":")[2]
        print(f"[{i + 1}/{len(evs)}] {kind}  {ev['event_id']} 불러오는 중…", flush=True)
        frames, strip, cuts, t_first = load(cv2, ev)
        j, paused, verdict = 0, False, None
        while verdict is None:
            t, top = frames[j]
            img = np.vstack([top, strip])
            label = f"[{i + 1}/{len(evs)}] {kind}  t={t - t_first:.0f}s   1=FALSE POSITIVE  2=SAME/REAL  3=CANNOT TELL  b=back q=quit"
            cv2.putText(img, label, (10, 26), 0, 0.7, (0, 255, 255), 2)
            if any(0 <= t - c < 2 for c in cuts):
                cv2.putText(img, "<< SWITCH POINT >>", (10, 60), 0, 1.0, (0, 0, 255), 3)
            cv2.imshow("loiter review", img)
            key = cv2.waitKey(25) & 0xFF
            if key in KEYS:
                verdict = KEYS[key]
            elif key in (ord("b"), ord("q")):
                verdict = chr(key)
            elif key == ord(" "):
                paused = not paused
            if not paused:
                j = (j + 1) % len(frames)
        if verdict == "q":
            break
        if verdict == "b":
            i = max(i - 1, 0)
            continue
        done[ev["event_id"]] = verdict
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        i += 1
    cv2.destroyAllWindows()
    count = {v: list(done.values()).count(v) for v in ("fp", "not_fp", "unsure")}
    print(f"저장: {out}  (판정 {len(done)}/{len(evs)}: {count})")


if __name__ == "__main__":
    main()
