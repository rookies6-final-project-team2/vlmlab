"""experiments/E0-1/public_loader.py - 공개 데이터 CAUCAFall·CAVIAR 를 E0-1 이벤트로 바꾼다(본 측정 전 준비용).

이 데이터의 '오탐'은 **구성한 오탐**이다(앉기·물건 상자 등을 사건처럼 넣은 것). 엔진이 실제로 틀린 사례가 아니다.
원본은 읽기만 한다. CAVIAR 의 .mpg 는 OpenCV 프레임 탐색이 몇 프레임 어긋나서, 처음부터 순서대로 읽어
--video-cache(원본 밖)에 다시 저장한 사본을 쓴다.

판정 시각(started_sec)은 두 데이터에 엔진 기준이 없어 아래처럼 러너가 정했다(명세 값 아님, note 에 기록).
  CAUCAFall 낙상: 라벨 class 가 처음 1(fall)이 된 프레임
  CAUCAFall 앉기·줍기·무릎: 대상 상자의 가로/세로 비가 가장 큰 프레임
  CAVIAR 쓰러짐(진짜·오탐): 영상을 보고 지정한 프레임(CAVIAR_FALL_FRAME). 위에서 내려다보는 화면이라 가로/세로 비로는
    누운 순간을 고를 수 없다(걷는 장면·화면 가장자리 조각이 골라짐)
  CAVIAR 배회: 대상이 처음 나온 시각 + 체류(--dwell-sec, 없으면 core 기본), 대상이 있는 마지막 시각을 넘지 않음
  CAVIAR 침입·물건: 대상이 있는 구간의 가운데
"""
from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from vlm import core, dataset

# CAUCAFall 동작 -> 정답. 걷기(Walk)·뛰기(Hop)는 쓰지 않는다.
CAUCA_ACTIONS = {"Fall backwards": "진짜", "Fall forward": "진짜", "Fall left": "진짜", "Fall right": "진짜",
                 "Fall sitting": "진짜", "Sit down": "오탐", "Pick up object": "오탐", "Kneel": "오탐"}

# CAVIARDATA1 장면 -> (유형, 정답, 대상 고르는 법). Rest_SlumpOnFloor 는 영상 확인 전이라 뺀다.
CAVIAR_SCENES = {
    **{s: ("loitering", "진짜", "browser") for s in
       ("Browse1", "Browse2", "Browse3", "Browse4", "Browse_WhileWaiting1", "Browse_WhileWaiting2")},
    **{s: ("intrusion", "진짜", "walker") for s in ("Walk1", "Walk2", "Walk3")},
    "Rest_FallOnFloor": ("fall", "진짜", "drop down"),
    "Fight_OneManDown": ("fall", "진짜", "drop down"),
    "Rest_InChair": ("fall", "오탐", "inactive"),
    **{s: ("intrusion", "오탐", "leaving object") for s in ("LeftBag", "LeftBag_AtChair", "LeftBag_PickedUp", "LeftBox")},
}


# 영상을 보고 지정(2026-12-23): 바닥에 누운 프레임 2개, 의자에 앉는 모습이 보이는 프레임 1개
CAVIAR_FALL_FRAME = {"Rest_FallOnFloor": 780, "Fight_OneManDown": 412, "Rest_InChair": 450}


def is_gray(video):
    """첫 프레임의 평균 채도가 25 미만이면 흑백(IR 촬영)으로 본다. CAUCAFall 실측: IR 10~14, 컬러 41~58."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    ok, frame = cap.read()
    cap.release()
    return bool(ok) and float(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)[:, :, 1].mean()) < 25.0


def _norm(cx, cy, w, h):
    """중심·크기(0~1) -> x1,y1,x2,y2 (0~1 로 자름)."""
    c = lambda v: round(min(max(v, 0.0), 1.0), 4)  # noqa: E731
    return [c(cx - w / 2), c(cy - h / 2), c(cx + w / 2), c(cy + h / 2)]


def _widest(boxes):
    """(프레임 번호 -> 상자) 에서 가로/세로 비(화면 비율 반영 전 상자 그대로)가 가장 큰 프레임."""
    return max(boxes, key=lambda i: (boxes[i][2] - boxes[i][0]) / max(boxes[i][3] - boxes[i][1], 1e-6))


def _event(eid, source, etype, truth, video, boxes, started_frame, fps, note, person=True, **extra):
    """boxes: {프레임 번호: 정규화 xyxy}."""
    return {"event_id": eid, "source": source, "type": etype, "truth": truth, "person_truth": person, "video": video,
            "boxes": [{"t_sec": i / fps, "bbox": boxes[i]} for i in sorted(boxes)],
            "started_sec": started_frame / fps, "track_id": 1, "camera_id": "c1",
            "note": ("구성한 오탐. " if truth == "오탐" else "") + note, **extra}


def cauca_events(root, limit=None):
    """root 아래 'Subject.*/<동작>/' 폴더(.avi + 프레임별 .txt)를 읽는다. limit 는 동작별 피험자 수."""
    evs, skipped, used = [], [], {}
    subjects = sorted((p for p in Path(root).rglob("Subject.*") if p.is_dir()), key=lambda p: int(p.name.split(".")[1]))
    for sub in subjects:
        for action, truth in CAUCA_ACTIONS.items():
            d = sub / action
            if not d.is_dir() or (limit and used.get(action, 0) >= limit):
                continue
            eid = f"CAUCAFall:{sub.name}:{action}"
            avis = sorted(d.glob("*.avi"))
            txts = sorted(t for t in d.glob("*.txt") if t.stem[-5:].isdigit())
            if len(avis) != 1 or not txts:
                skipped.append({"event_id": eid, "reason": f"avi {len(avis)}개, 라벨 {len(txts)}개"})
                continue
            info = dataset.video_info(avis[0])
            # 라벨 파일 순번 = 영상 프레임 번호(Subject.1 의 세 동작에서 png 와 영상을 대조, 0~2 프레임 차)
            boxes, classes = {}, {}
            for i, t in enumerate(txts):
                rows = t.read_text(encoding="utf-8").split("\n")
                rows = [r.split() for r in rows if r.strip()]
                if len(rows) != 1:
                    continue
                classes[i] = rows[0][0]
                boxes[i] = _norm(*map(float, rows[0][1:5]))
            falls = [i for i, c in classes.items() if c == "1"]
            if not boxes or (truth == "진짜" and not falls):
                skipped.append({"event_id": eid, "reason": "라벨 상자가 없거나 낙상 class 프레임이 없음"})
                continue
            start = min(falls) if truth == "진짜" else _widest(boxes)
            note = "started=첫 fall 라벨 프레임" if truth == "진짜" else f"{action}. started=상자 가로/세로 비 최대 프레임"
            evs.append(_event(eid, "CAUCAFall", "fall", truth, avis[0], boxes, start, info["fps"], note, is_ir=is_gray(avis[0])))
            used[action] = used.get(action, 0) + 1
    return evs, skipped


def read_caviar_xml(path):
    """{객체 id: {"boxes": {프레임: (xc,yc,w,h 픽셀)}, "tags": {이름: 프레임 수}}}"""
    objs = {}
    for fr in ET.parse(path).getroot().findall("frame"):
        n = int(fr.get("number"))
        for o in fr.findall("objectlist/object"):
            b = o.find("box")
            if b is None:
                continue
            e = objs.setdefault(o.get("id"), {"boxes": {}, "tags": {}})
            e["boxes"][n] = tuple(float(b.get(k)) for k in ("xc", "yc", "w", "h"))
            for el in o.iter():
                if el.tag in ("role", "context", "movement") and el.text:
                    k = el.text.strip()
                    e["tags"][k] = e["tags"].get(k, 0) + 1
    return objs


def pick_target(objs, how):
    """해당 태그가 가장 많은 객체 id. walker 는 'walking' 동작이 가장 많은 객체. 없으면 None."""
    tag = "walking" if how == "walker" else how
    best = max(sorted(objs, key=int), key=lambda i: objs[i]["tags"].get(tag, 0), default=None)
    return best if best is not None and objs[best]["tags"].get(tag, 0) else None


def reencode(src, cache):
    """src 를 처음부터 순서대로 읽어 cache 에 MJPG avi 로 저장(프레임 번호로 정확히 찾을 수 있게)."""
    import cv2
    out = Path(cache) / (Path(src).stem + ".avi")
    if out.exists():
        return out
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise FileNotFoundError(f"영상을 열 수 없다: {src}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.avi")
    w = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    w.set(cv2.VIDEOWRITER_PROP_QUALITY, 95)
    try:
        if not w.isOpened():
            raise RuntimeError(f"임시 영상을 쓸 수 없다: {tmp}")
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            w.write(frame)
    finally:
        cap.release()
        w.release()
    tmp.replace(out)
    return out


def caviar_events(root, cache, dwell_sec=None, limit=None):
    """root = CAVIARDATA1 폴더(장면별 폴더에 .mpg 와 XML). limit 는 (유형, 정답)별 장면 수."""
    if not cache:
        raise SystemExit("CAVIAR 는 --video-cache(원본 밖 임시 폴더)가 필요합니다")
    evs, skipped, used = [], [], {}
    for scene, (etype, truth, how) in CAVIAR_SCENES.items():
        d = Path(root) / scene
        eid = f"CAVIAR:{scene}"
        if limit and used.get((etype, truth), 0) >= limit:
            continue
        mpgs, xmls = sorted(d.glob("*.mpg")), sorted(d.glob("*.xml"))  # 주석자가 여럿이면 첫 파일(gt1)
        if len(mpgs) != 1 or not xmls:
            skipped.append({"event_id": eid, "reason": "영상이나 XML 이 없음"})
            continue
        objs = read_caviar_xml(xmls[0])
        tid = pick_target(objs, how)
        if tid is None:
            skipped.append({"event_id": eid, "reason": f"대상 객체가 없음({how})"})
            continue
        video = reencode(mpgs[0], cache)
        info = dataset.video_info(video)
        W, H, fps = info["width"], info["height"], info["fps"]
        px = objs[tid]["boxes"]
        boxes = {i: _norm(x / W, y / H, w / W, h / H) for i, (x, y, w, h) in px.items()}
        first, last = min(boxes), max(boxes)
        extra = {}
        if etype == "fall":
            start = CAVIAR_FALL_FRAME[scene]
            if start not in boxes:
                skipped.append({"event_id": eid, "reason": f"지정 프레임 {start} 에 대상 상자가 없음"})
                continue
            rule = f"영상 보고 지정한 프레임 {start}"
        elif etype == "loitering":
            dwell = dwell_sec if dwell_sec is not None else core.DEFAULT_DWELL_SEC["배회"]
            start = min(first + round(dwell * fps), last)
            extra["dwell_sec"] = round((start - first) / fps, 3)
            rule = "대상 첫 등장 + 체류"
        else:
            start = sorted(boxes)[len(boxes) // 2]
            rule = "대상 구간 가운데"
        evs.append(_event(eid, "CAVIAR", etype, truth, video, boxes, start, fps,
                          f"XML {xmls[0].name} 객체 {tid}({how}). started={rule}",
                          person=how != "leaving object", **extra))
        used[(etype, truth)] = used.get((etype, truth), 0) + 1
    return evs, skipped


def fingerprint(root, name):
    """8.6 데이터셋 버전: 파일의 (상대 경로, 크기) 해시. 내용은 읽지 않는다."""
    base = Path(root)
    items = sorted((p.relative_to(base).as_posix(), p.stat().st_size) for p in base.rglob("*") if p.is_file())
    return {"dataset": name, "files": len(items), "sha1": hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]}
