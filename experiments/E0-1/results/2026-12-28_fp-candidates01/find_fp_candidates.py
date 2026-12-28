"""yolo11n 이 사람이라 잡은 것 중 사람이 아닐 수 있는 것을 모은다. 원본은 읽기만 하고 결과는 scratchpad 에 쓴다."""
import csv, sys
from pathlib import Path

sys.path.insert(0, r"D:\vlmlab-E0\experiments\E0-1")
sys.path.insert(0, r"D:\vlmlab-E0")
import cv2
import numpy as np
from ultralytics import YOLO
from public_loader import read_caviar_xml, _iou

OUT = Path(__file__).parent / "fp_cand"
OUT.mkdir(exist_ok=True)
DATA = Path(r"D:\vlmlab_data")
model = YOLO(str(DATA / "models" / "yolo11n.pt"))
rows, tiles, skipped = [], {"caviar": [], "meva": []}, []


def run(kind, video, objs, step_sec):
    cap = cv2.VideoCapture(str(video))
    step = max(round((cap.get(cv2.CAP_PROP_FPS) or 25) * step_sec), 1)
    clusters, n = [], 0
    while cap.grab():
        if n % step == 0:
            frame = cap.retrieve()[1]
            r = model.predict(frame, classes=[0], conf=0.25, verbose=False, save=False, device="cpu")[0].boxes
            gt = []
            for o in (objs or {}).values():
                if n in o["boxes"]:
                    xc, yc, w, h = o["boxes"][n]
                    gt.append((xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2))
            for box, conf in zip(r.xyxy.tolist(), r.conf.tolist()):
                if objs is not None and any(_iou(box, g) >= 0.1 for g in gt):
                    continue
                c = next((c for c in clusters if _iou(box, c["box"]) >= 0.5), None)
                if c is None:
                    c = {"box": box, "conf": 0, "count": 0}
                    clusters.append(c)
                c["count"] += 1
                if conf >= c["conf"]:
                    c.update(box=box, conf=conf, frame=n, img=frame.copy())
        n += 1
    cap.release()
    for c in clusters:
        x1, y1, x2, y2 = map(int, c["box"])
        img = c["img"]
        H, W = img.shape[:2]
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), max(W // 600, 1))
        pad = max(x2 - x1, y2 - y1, 60)
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        crop = img[max(cy - pad, 0):cy + pad, max(cx - pad, 0):cx + pad]
        s = min(240 / crop.shape[1], 220 / crop.shape[0])
        crop = cv2.resize(crop, None, fx=s, fy=s)
        tile = np.zeros((240, 240, 3), np.uint8)
        tile[:crop.shape[0], :crop.shape[1]] = crop
        cid = f"{kind[0].upper()}{len(tiles[kind]) + 1:03d}"
        cv2.putText(tile, f"{cid} c{c['conf']:.2f} n{c['count']} h{y2 - y1}", (3, 235), 0, 0.45, (0, 255, 255), 1)
        tiles[kind].append(tile)
        rows.append([cid, kind, str(video.relative_to(DATA)), c["frame"], x1, y1, x2, y2, W, H,
                     round(c["conf"], 3), c["count"]])


for mpg in sorted((DATA / "caviar").rglob("*.mpg")):
    xmls = sorted(mpg.parent.glob("*.xml"))
    if len(list(mpg.parent.glob("*.mpg"))) != 1 or not xmls:
        skipped.append(mpg.name)
        continue
    run("caviar", mpg, read_caviar_xml(xmls[0]), 1.0)
print("caviar done", len(tiles["caviar"]), flush=True)
for v in sorted((DATA / "meva" / "videos").rglob("*.avi")):
    run("meva", v, None, 5.0)
    print(v.name, len(tiles["meva"]), flush=True)

with open(OUT / "candidates.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow("id source video frame x1 y1 x2 y2 width height conf samples_hit".split())
    w.writerows(rows)
for kind, ts in tiles.items():
    for i in range(0, len(ts), 30):
        chunk = ts[i:i + 30] + [np.zeros((240, 240, 3), np.uint8)] * (30 - len(ts[i:i + 30]))
        sheet = np.vstack([np.hstack(chunk[j:j + 6]) for j in range(0, 30, 6)])
        cv2.imwrite(str(OUT / f"{kind}_{i // 30 + 1:02d}.jpg"), sheet)
print("total", {k: len(v) for k, v in tiles.items()}, "skipped", skipped)
