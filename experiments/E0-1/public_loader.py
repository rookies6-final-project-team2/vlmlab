"""experiments/E0-1/public_loader.py - 공개 데이터 CAUCAFall·CAVIAR·GMNCSA24-FO 를 E0-1 이벤트로 바꾼다(본 측정 전 준비용).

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
  CAVIARDATA2 이탈: 상점에서 나간 사람(XML 'shop exit')의 상자가 화면 안에 온전히 있고
    높이 20px·너비 10px 이상인 마지막 프레임(크기 기준은 임시값. 선행 침입 조건 없이 이탈로 간주). 영상 끝에서 끊긴 객체는 제외
  GMNCSA24-FO 눕기·읽기: 라벨 구간 안에서 상자 가로/세로 비가 가장 큰 프레임
GMNCSA24-FO 는 bbox 라벨이 없어 탐지 모델로 만든 **자동 생성 bbox** 다(정답 라벨이 아님).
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
CAVIAR_FALL_FRAME = {"Rest_FallOnFloor": 700, "Fight_OneManDown": 332, "Rest_InChair": 450}  # 진짜는 눕기 시작(entered_at, 눈으로 지정)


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


# 판정 시각 규칙의 임시·예시값(이벤트 판정 정의서 6.1·6.2·6.4). 모두 미확정
HOLD_MS, MIN_MS, DWELL_MS = 2000, 1000, 30000


def _event(eid, source, etype, truth, video, boxes, started_frame, fps, note, person=True, **extra):
    """boxes: {프레임 번호: 정규화 xyxy}."""
    return {"event_id": eid, "source": source, "type": etype, "truth": truth, "person_truth": person, "video": video,
            "boxes": [{"t_sec": i / fps, "bbox": boxes[i]} for i in sorted(boxes)],
            "started_sec": started_frame / fps, "track_id": 1, "camera_id": "c1",
            "note": ("구성한 오탐. " if truth == "오탐" else "")
                    + ("started 는 러너 가정. " if truth == "오탐" and etype == "fall" else "") + note, **extra}


CAUCA_TUNE_SUBJECTS = (1, 2, 3, 4, 6)  # 튜닝용. 나머지(5·7~10)는 평가용(총괄 지정 2026-12-23)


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
            extra = {}
            if truth == "진짜":  # 6.4: entered_at = 첫 fall 프레임, started_at = hold_ms 를 채운 프레임
                hold = round(HOLD_MS / 1000 * info["fps"])
                entered = next((i for i in sorted(falls) if i + hold in boxes
                                and all(classes.get(k, "1") == "1" for k in range(i, i + hold + 1))), None)
                if entered is None:
                    skipped.append({"event_id": eid, "reason": "누운 라벨이 hold_ms 만큼 이어지지 않음(영상이 짧음 포함)"})
                    continue
                start, extra["dwell_sec"] = entered + hold, HOLD_MS / 1000
                note = f"entered=fall 라벨 프레임 {entered}, started=entered+hold_ms {HOLD_MS}(미확정)"
            else:
                start = _widest(boxes)
                note = f"{action}. started=상자 가로/세로 비 최대 프레임"
            evs.append(_event(eid, "CAUCAFall", "fall", truth, avis[0], boxes, start, info["fps"], note, is_ir=is_gray(avis[0]),
                              split="tune" if int(sub.name.split(".")[1]) in CAUCA_TUNE_SUBJECTS else "eval", **extra))
            used[action] = used.get(action, 0) + 1
    return evs, skipped


# GMNCSA24-FO 에서 쓰는 동작(둘 다 쓰러짐 오탐). Sitting·Falling 등은 범위 밖
GMNCSA_ACTIONS = ("Sleeping", "Reading")
# 자세(2026-12-23, 선택된 프레임을 눈으로 보고 적음). 키 = "영상번호:구간 시작 프레임"
GMNCSA_POSTURE = {key: name for name, keys in (
    ("바닥에 눕기", "08-3:25 09-3:1"),
    ("침대에 눕기", "01-7:60 02-6:1 02-7:45 03-3:1 03-7:31 03:239 04-7:1 08-5:1 10-5:129 12:90 15-5:48 16-5:87 16:135"),
    ("서서 걸으며 읽기", "09-7:1 10-7:1"),
    ("바닥에 앉아 읽기", "08-2:1 09-4:1 12-5:1 13:31"),
    ("의자에 앉아 읽기", "07-7:1 10-6:1 11-7:149 12-7:1"),
    ("침대에 앉아 읽기", "03-5:114 05-7:179 09-5:1 14:129 15:98 17-4:1 18-5:344"),
    ("침대에 기대거나 누워 읽기", "06-6:90 15-3:1 16:1"),
) for key in keys.split()}
DETECT_STEP_SEC = 0.5  # 탐지 간격. clip 프레임(1fps)에 tol_sec 안의 상자가 붙게 하는 러너 설정


def yolo_detector(model_path, pick="conf"):
    """frame(BGR) -> 가장 확신도 높은(pick="area" 면 가장 큰) 사람 상자(정규화 xyxy) 또는 None. 내려받지 않고 주어진 파일만 쓴다."""
    if not model_path or not Path(model_path).is_file():
        raise SystemExit(f"--yolo-model 파일이 없습니다(내려받지 않음): {model_path}")
    from ultralytics import YOLO
    model = YOLO(str(model_path))

    def detect(frame):
        r = model.predict(frame, classes=[0], verbose=False, save=False, device="cpu")[0].boxes
        if not len(r):
            return None
        i = int((r.xywhn[:, 2] * r.xywhn[:, 3] if pick == "area" else r.conf).argmax())
        return [round(min(max(v, 0.0), 1.0), 4) for v in r.xyxyn[i].tolist()]
    return detect


def gmncsa_events(root, detect, window_sec, limit=None):
    """root = samples.json 과 data/ 가 있는 폴더. support=[시작,끝] 은 1부터 센 프레임 번호. limit 는 동작별 클립 수.

    한 영상에 여러 동작 구간이 있어, 눕기·읽기 뒤에 실제 낙상이 이어지는 영상이 있다. clip 구간(영상 처음~판정 시각+window)에
    Fall 라벨이 겹치면 오탐이 아니므로 뺀다."""
    import cv2
    samples = json.loads((Path(root) / "samples.json").read_text(encoding="utf-8"))["samples"]
    evs, skipped, used, cache = [], [], {}, {}
    for s in sorted(samples, key=lambda x: (x["filepath"], x.get("support") or [0])):
        action = s["events"].get("label")
        if action not in GMNCSA_ACTIONS or (limit and used.get(action, 0) >= limit):
            continue
        a, b = s["support"]
        eid = f"GMNCSA24:{Path(s['filepath']).stem}:{action}:{a}"
        video = Path(root) / s["filepath"]
        if not video.is_file():
            skipped.append({"event_id": eid, "reason": "영상 없음"})
            continue
        info = dataset.video_info(video)
        fps = info["fps"]
        if video not in cache:  # 영상 전체를 DETECT_STEP_SEC 간격으로 한 번만 탐지
            cap, boxes, i, step = cv2.VideoCapture(str(video)), {}, 0, max(round(fps * DETECT_STEP_SEC), 1)
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if i % step == 0:
                    box = detect(frame)
                    if box:
                        boxes[i] = box
                i += 1
            cap.release()
            cache[video] = boxes
        boxes = cache[video]
        inside = {i: v for i, v in boxes.items() if a - 1 <= i <= b - 1}
        if not inside:
            skipped.append({"event_id": eid, "reason": "탐지 실패: 라벨 구간에서 사람 상자가 없음"})
            continue
        start = _widest(inside)
        end = start + window_sec * fps
        if any("Fall" in x["events"].get("label", "") and x["filepath"] == s["filepath"] and x["support"][0] - 1 < end
               for x in samples):
            skipped.append({"event_id": eid, "reason": "clip 구간에 실제 낙상 라벨이 겹침"})
            continue
        evs.append(_event(eid, "GMNCSA24", "fall", "오탐", video, boxes, start, fps,
                          f"{action}({GMNCSA_POSTURE.get(eid.split(':')[1] + ':' + str(a), '자세 미확인')}). 자동 생성 bbox(yolo11n). started=구간 안 상자 가로/세로 비 최대 프레임",
                          is_ir=is_gray(video)))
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
            if truth == "진짜":  # 6.4: 지정한 프레임은 entered_at, started_at = hold_ms 를 채운 프레임
                entered, start = start, start + round(HOLD_MS / 1000 * fps)
                if start not in boxes:
                    skipped.append({"event_id": eid, "reason": "누운 뒤 hold_ms 시점에 대상 상자가 없음"})
                    continue
                extra["dwell_sec"] = HOLD_MS / 1000
                rule = f"entered=눈으로 지정한 눕기 시작 {entered}, started=entered+hold_ms {HOLD_MS}(미확정)"
        elif etype == "loitering":
            dwell = dwell_sec if dwell_sec is not None else DWELL_MS / 1000
            start = first + round(dwell * fps)
            if start not in boxes:
                skipped.append({"event_id": eid, "reason": f"체류 {dwell:g}초를 못 채움(대상이 {(last - first) / fps:.1f}초 보임)"})
                continue
            extra["dwell_sec"] = dwell
            rule = f"대상 첫 등장 + dwell_ms {round(dwell * 1000)}(미확정)"
        else:
            start = first + round(MIN_MS / 1000 * fps)
            if start not in boxes:
                skipped.append({"event_id": eid, "reason": "min_ms 를 못 채움"})
                continue
            rule = f"대상 첫 등장 + min_ms {MIN_MS}(미확정), ROI 없이 화면 전체"
        evs.append(_event(eid, "CAVIAR", etype, truth, video, boxes, start, fps,
                          f"XML {xmls[0].name} 객체 {tid}({how}). started={rule}",
                          person=how != "leaving object", **extra))
        used[(etype, truth)] = used.get((etype, truth), 0) + 1
    return evs, skipped


# 총괄 제안·사용자 수용한 임시값(2026-12-23). 명세 값이 아니다
LEAVING_MIN_H, LEAVING_MIN_W = 20, 10
LEAVING_EDGE_PX = 3  # 결과를 나눠 보는 기준(총괄 제안 임시값, 2026-12-23). 빼지는 않는다


def leaving_events(root, cache, limit=None):
    """root = CAVIARDATA2 폴더. 'shop exit' 태그가 붙은 객체마다 이탈(진짜) 1건. cor·front 는 같은 사건의 다른 화각이다.
    limit 는 장면 폴더 수."""
    if not cache:
        raise SystemExit("CAVIAR 는 --video-cache(원본 밖 임시 폴더)가 필요합니다")
    evs, skipped, used = [], [], 0
    for d in sorted(p for p in Path(root).iterdir() if p.is_dir()):
        mpgs, xmls = sorted(d.glob("*.mpg")), sorted(d.glob("*.xml"))
        if len(mpgs) != 1 or not xmls:
            skipped.append({"event_id": f"CAVIAR2:{d.name}", "reason": "영상이나 XML 이 없음"})
            continue
        objs = read_caviar_xml(xmls[0])
        ids = sorted((i for i in objs if objs[i]["tags"].get("shop exit")), key=int)
        if not ids or (limit and used >= limit):
            continue
        video = reencode(mpgs[0], cache)
        info = dataset.video_info(video)
        W, H, fps = info["width"], info["height"], info["fps"]
        view = "front" if d.name.endswith("front") else "cor" if d.name.endswith("cor") else "?"
        for i in ids:
            eid = f"CAVIAR2:{d.name}:{i}"
            boxes = {n: _norm(x / W, y / H, w / W, h / H) for n, (x, y, w, h) in objs[i]["boxes"].items()}
            if max(boxes) >= info["frames"] - 2:
                skipped.append({"event_id": eid, "reason": "영상 끝에서 끊김(나간 것이 아님)"})
                continue
            ok = [n for n, (x, y, w, h) in objs[i]["boxes"].items()
                  if x - w / 2 > 0 and y - h / 2 > 0 and x + w / 2 < W and y + h / 2 < H
                  and h >= LEAVING_MIN_H and w >= LEAVING_MIN_W]
            if not ok:
                skipped.append({"event_id": eid, "reason": "조건에 맞는 프레임이 없음"})
                continue
            last = max(ok)
            x, y, w, h = objs[i]["boxes"][last]
            edge = min(x - w / 2, y - h / 2, W - (x + w / 2), H - (y + h / 2)) <= LEAVING_EDGE_PX
            evs.append(_event(eid, "CAVIAR2", "leaving", "진짜", video, {last: boxes[last]}, last, fps,
                              f"화각 {view}(cor·front 는 같은 사건). 화면 안에 온전하고 20x10px 이상인 마지막 프레임(임시 기준) / 선행 침입 조건 없이 이탈로 간주", edge3px=edge))
        used += 1
    return evs, skipped


def charades_events(root, detect, window_sec, limit=None):
    """root = charades_selected.csv 와 videos/ 가 있는 폴더. detect 는 yolo_detector(..., pick="area").

    대상: 탐지한 프레임마다 가장 큰 사람 상자(여러 사람이면 도중에 바뀔 수 있다).
    판정 시각: 쓰러짐은 라벨 구간 안 상자 가로/세로 비 최대 프레임, 이탈(문 지나가기)은 구간 안에서
    높이 20px·너비 10px 이상인 상자가 잡힌 마지막 프레임. maybe_fall=Y 는 뺀다. limit 는 상황별 영상 수."""
    import csv
    import cv2
    rows = list(csv.DictReader((Path(root) / "charades_selected.csv").read_text(encoding="utf-8-sig").splitlines()))
    evs, skipped, used = [], [], {}
    for x in rows:
        sit = x["situation"]
        if limit and used.get((sit, x["split"]), 0) >= limit:
            continue
        eid = f"Charades:{x['id']}:{sit}"

        def skip(reason):
            skipped.append({"event_id": eid, "reason": reason, "split": x["split"]})

        if x["maybe_fall"].strip().upper() == "Y":
            skip("maybe_fall=Y")
            continue
        video = Path(root) / x["video"]
        if not video.is_file():
            skip("영상 없음")
            continue
        info = dataset.video_info(video)
        fps, W, H = info["fps"], info["width"], info["height"]
        a, b = float(x["start_sec"]), float(x["end_sec"])
        lo, hi = max(int((a - 40) * fps), 0), int((b + window_sec) * fps)  # clip 이 앞 30초까지 볼 수 있다
        cap, boxes, i, step = cv2.VideoCapture(str(video)), {}, 0, max(round(fps * DETECT_STEP_SEC), 1)
        while i <= hi and cap.grab():
            if i >= lo and i % step == 0:
                ok, frame = cap.retrieve()
                box = detect(frame) if ok else None
                if box:
                    boxes[i] = box
            i += 1
        cap.release()
        inside = {n: v for n, v in boxes.items() if a * fps <= n <= b * fps}
        if x["type"] == "leaving":
            inside = {n: v for n, v in inside.items()
                      if (v[2] - v[0]) * W >= LEAVING_MIN_W and (v[3] - v[1]) * H >= LEAVING_MIN_H}
        if not inside:
            skip("탐지 실패: 라벨 구간에서 조건에 맞는 사람 상자가 없음")
            continue
        start = max(inside) if x["type"] == "leaving" else _widest(inside)
        extra = ("문 지나가기를 이탈로 간주(선행 침입 조건 없음)" if x["type"] == "leaving" else "구성한 쓰러짐 오탐")
        evs.append(_event(eid, "Charades", x["type"], x["truth"], video, boxes, start, fps,
                          f"{sit}. {extra}. 자동 생성 bbox(yolo11n). scene={x['scene']}",
                          is_ir=False, split=x["split"]))
        used[(sit, x["split"])] = used.get((sit, x["split"]), 0) + 1
    return evs, skipped


# MEVA 활동 -> (짧은 이름, 유형, 정답). fp = 본 결과(라벨 상자, 일상 동작을 쓰러짐 오탐으로 둠), door = 참고(출입을 침입·이탈로 가정)
MEVA_ACTS = {
    "fp": {"person_sits_down": ("sit", "fall", "오탐"), "person_picks_up_object": ("pick", "fall", "오탐"),
           "person_puts_down_object": ("put", "fall", "오탐")},
    "door": {"person_enters_scene_through_structure": ("enter", "intrusion", "진짜"),
             "person_exits_scene_through_structure": ("exit", "leaving", "진짜")},
}


# 배회: 엔진 예시값 30초(확정 아님). 트랙은 프레임 간격 MEVA_GAP 이하를 연속으로 본다. 구역은 화면 전체(임시)
MEVA_LOITER_SEC, MEVA_GAP = 30, 30


def yolo_all(model_path):
    """frame(BGR) -> 사람 상자 목록(픽셀 xyxy). 내려받지 않고 주어진 파일만 쓴다."""
    if not model_path or not Path(model_path).is_file():
        raise SystemExit(f"--yolo-model 파일이 없습니다(내려받지 않음): {model_path}")
    from ultralytics import YOLO
    model = YOLO(str(model_path))

    def detect(crop):
        return model.predict(crop, classes=[0], verbose=False, save=False, device="cpu")[0].boxes.xyxy.tolist()
    return detect


def _iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h)


SEEN_STEP, SEEN_IOU = 3, 0.3  # MEVA 문 출입의 '실제로 보이는' 판정(러너 임시값)


def seen_frames(video, wants, detect):
    """wants: {키: {프레임: 라벨 상자 xyxy 픽셀}}. 라벨 상자 주변을 잘라 탐지해 그 자리에 사람이 잡힌 프레임 목록을 돌려준다."""
    import cv2
    todo = {}
    for key, boxes in wants.items():
        for n in sorted(boxes)[::SEEN_STEP]:
            todo.setdefault(n, []).append((key, boxes[n]))
    out = {key: [] for key in wants}
    cap, n = cv2.VideoCapture(str(video)), 0
    while todo and cap.grab():
        if n in todo:
            frame = cap.retrieve()[1]
            for key, (x1, y1, x2, y2) in todo.pop(n):
                px, py = (x2 - x1) // 2, (y2 - y1) // 2
                ox, oy = max(x1 - px, 0), max(y1 - py, 0)
                crop = frame[oy:y2 + py, ox:x2 + px]
                if crop.size and any(_iou((a + ox, b + oy, c + ox, d + oy), (x1, y1, x2, y2)) >= SEEN_IOU
                                     for a, b, c, d in detect(crop)):
                    out[key].append(n)
        n += 1
    cap.release()
    return out


def meva_events(root, mode, per_camera=None, limit=None, detect=None):
    """root = videos/*.avi 와 repo/(kitware 라벨) 가 있는 폴더. mode = "fp" | "door" | "loiter". per_camera=None 이면 fp 는 10, 나머지는 상한 없음.

    카메라·활동마다 per_camera 건까지 시간순 목록에서 고르게 뽑는다(한 카메라 편중 방지). limit 는 활동별 건수.
    판정 시각: 쓰러짐 오탐은 활동 구간 안 상자 가로/세로 비 최대. 이탈(나감)은 구간 안에서 라벨 상자 자리에
    사람이 탐지된 마지막 프레임(started_at = 마지막으로 본 프레임. 라벨 상자는 사람이 사라진 뒤에도 남는다),
    침입(들어옴)은 처음 탐지된 프레임 + min_ms. 탐지는 detect = yolo_all(...).
    배회는 트랙 시작 + 30초 시점. 상자는 라벨 그대로(대상 = 활동의 person actor)."""
    import re
    kit = Path(root) / "repo/annotation/DIVA-phase-2/MEVA/kitware"
    acts = MEVA_ACTS.get(mode, {})
    if per_camera is None:
        per_camera = 10 if mode == "fp" else 10 ** 9
    groups, skipped, geoms, infos = {}, [], {}, {}
    for video in sorted((Path(root) / "videos").glob("*.avi")):
        name = video.name.split(".r13")[0]
        found = sorted(kit.glob(f"**/{name}.activities.yml"))
        if not found:
            skipped.append({"event_id": f"MEVA:{name}", "reason": "라벨 없음"})
            continue
        base = str(found[0])[:-len("activities.yml")]
        cam = name.split(".")[-1]
        persons = set(re.findall(r"id1: (\d+) *, cset3: \{ *person\b", Path(base + "types.yml").read_text(encoding="utf-8"), re.I))
        geom = {}
        for m in re.finditer(r"id1: (\d+) *,[^\n]*?ts0: (\d+) *,[^\n]*?g0: (\d+) (\d+) (\d+) (\d+)",
                             Path(base + "geom.yml").read_text(encoding="utf-8")):
            geom.setdefault(m[1], {})[int(m[2])] = tuple(map(int, m.groups()[2:]))
        geoms[video] = geom
        if mode == "loiter":
            need = None
            for tid in sorted(persons & set(geom), key=int):
                frames = sorted(geom[tid])
                if need is None:
                    infos[video] = dataset.video_info(video)
                    need = round(MEVA_LOITER_SEC * infos[video]["fps"])
                first = prev = frames[0]
                for n in frames[1:] + [None]:
                    if n is None or n - prev > MEVA_GAP:
                        if prev - first >= need:
                            groups.setdefault((cam, ("loiter", "loitering", "진짜")), []).append((first, video, tid, (tid, first, prev)))
                            break
                        first = n
                    prev = n
            continue
        for line in Path(base + "activities.yml").read_text(encoding="utf-8").splitlines():
            m = re.search(r"act2: \{ *'?([A-Za-z_]+)'?:", line)
            if not m or m[1] not in acts:
                continue
            aid = re.search(r"id2: (\d+)", line)
            actors = re.findall(r"id1: (\d+) *,[^\[]*?timespan: \[ *\{ *tsr0: \[ *(\d+) *, *(\d+) *\]", line)
            actor = next(((i, int(a), int(b)) for i, a, b in actors if i in persons), None)
            if actor is None or aid is None:
                skipped.append({"event_id": f"MEVA:{name}:{m[1]}", "reason": "person actor 를 못 찾음"})
                continue
            groups.setdefault((cam, acts[m[1]]), []).append((actor[1], video, aid[1], actor))
    seen = {}
    if mode == "door":
        if detect is None:
            raise SystemExit("meva-door 는 --yolo-model 이 필요합니다")
        wants = {}
        for items in groups.values():
            for _, video, aid, (tid, a, b) in items:
                wants.setdefault(video, {})[aid, tid] = {n: v for n, v in geoms[video].get(tid, {}).items() if a <= n <= b}
        for video, w in wants.items():
            seen.update({(video,) + k: v for k, v in seen_frames(video, w, detect).items()})
    evs, used = [], {}
    for (cam, (short, etype, truth)), items in sorted(groups.items()):
        items.sort(key=lambda x: (x[1].name, x[0], x[2]))
        if len(items) > per_camera:
            items = [items[int((k + 0.5) * len(items) / per_camera)] for k in range(per_camera)]
        for _, video, aid, (tid, a, b) in items:
            if limit and used.get(short, 0) >= limit:
                break
            eid = f"MEVA:{video.name.split('.r13')[0]}:{short}:{aid}"
            if video not in infos:
                infos[video] = dataset.video_info(video)
            info = infos[video]
            W, H, fps = info["width"], info["height"], info["fps"]
            boxes = {n: _norm((x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H)
                     for n, (x1, y1, x2, y2) in geoms[video].get(tid, {}).items() if n < info["frames"]}
            inside = {n: v for n, v in boxes.items() if a <= n <= b and v[2] > v[0] and v[3] > v[1]}
            if etype in ("intrusion", "leaving"):
                hits = [n for n in seen[video, aid, tid] if n in inside]
                if not hits:
                    skipped.append({"event_id": eid, "reason": "라벨 상자 자리에서 사람이 한 번도 탐지되지 않음"})
                    continue
                if etype == "intrusion":
                    at = min(hits) + round(MIN_MS / 1000 * fps)
                    near = min(boxes, key=lambda n: abs(n - at))
                    if abs(near - at) > SEEN_STEP:
                        skipped.append({"event_id": eid, "reason": "처음 탐지 + min_ms 시점에 라벨 상자가 없음"})
                        continue
                    inside = {near: boxes[near]}
                else:
                    inside = {max(hits): inside[max(hits)]}
            if not inside:
                skipped.append({"event_id": eid, "reason": "활동 구간에 조건에 맞는 라벨 상자가 없음"})
                continue
            if etype == "fall":
                start = _widest(inside)
            elif etype == "loitering":
                start = min(inside, key=lambda n: abs(n - (a + MEVA_LOITER_SEC * fps)))
            else:
                start = next(iter(inside))
            h = round((inside[start][3] - inside[start][1]) * H)
            note = {"fall": "일상 동작을 쓰러짐 오탐으로 둠", "intrusion": "문 출입을 침입으로 간주(선행 조건 없음)",
                    "leaving": "문 출입을 이탈로 간주(선행 침입 조건 없음)",
                    "loitering": "트랙 30초 이상(엔진 예시값, 확정 아님), 구역은 화면 전체(임시), 정상 대기 여부는 안 따짐"}[etype]
            evs.append(_event(eid, {"fp": "MEVA", "door": "MEVA-door", "loiter": "MEVA-loiter"}[mode], etype, truth, video, boxes, start, fps,
                              f"{short}. camera={cam}. box_h={h}px. {note}. 라벨 bbox", is_ir=False, split="tune" if cam in MEVA_TUNE_CAMS else "eval",
                              **({"dwell_sec": MEVA_LOITER_SEC} if etype == "loitering" else {})))
            used[short] = used.get(short, 0) + 1
    return evs, skipped


# ---- 배회 구성 오탐(2026-12-28). 기준: 사람이 아니거나, 같은 사람이 아니면 오탐(사용자 결정, 명세에 정의 없음) ----
# 튜닝용 = 2026-12-23 에 이미 VLM 응답을 본 10대. 나머지(12-28 에 받은 10대)는 평가용.
MEVA_TUNE_CAMS = ("G328", "G329", "G330", "G336", "G339", "G419", "G420", "G421", "G423", "G638")
MEVA_SEG_SEC = 8  # 이어 붙일 때 한 사람이 최소로 보이는 시간(러너 설정). clip 8장이 약 4초 간격이라 구간마다 1장 이상
MEVA_NEAR = 1.0  # 바꿔 붙일 때 두 상자 중심 거리 상한(앞 상자 높이의 배수, 러너 설정)
# 사람이 아닌 것으로 눈으로 확인한 고정 물체(results/2026-12-28_fp-candidates01/picked.csv). (픽셀 xyxy, 본 프레임, 설명)은 거기서 읽는다.
MEVA_STATIC_CSV = Path(__file__).parent / "results/2026-12-28_fp-candidates01/picked.csv"
MEVA_STATIC_IDS = ("M514", "M815", "M271")


def _center(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _distinct(a, b, min_frames):
    """두 트랙이 확실히 다른 사람인가: 같은 프레임에 min_frames 이상 함께 있고 그때 상자가 거의 안 겹친다.

    라벨은 한 사람에게 ID 를 둘 주기도 해서(12-28 눈 확인), ID 가 다른 것만으로는 다른 사람이라 할 수 없다."""
    both = sorted(a.keys() & b.keys())
    if len(both) < min_frames:
        return False
    return sorted(_iou(a[n], b[n]) for n in both)[len(both) * 9 // 10] < 0.3


def switch_chains(tracks, need, seg, near=MEVA_NEAR):
    """tracks = {id: {프레임: xyxy}}. 가까이 있는 다른 ID 로 바꿔 이어 붙여 need 프레임 이상인 가짜 트랙을 만든다.

    반환 [(쓴 id 목록, 바뀐 프레임 목록, {프레임: xyxy})]. 한 id 는 한 가짜 트랙에만 쓴다."""
    out, used = [], set()
    pairs = {}

    def two_people(a, b):  # 트랙 쌍마다 한 번만 계산한다
        if (a, b) not in pairs:
            common = tracks[a].keys() & tracks[b].keys()
            same = any(_iou(tracks[a][n], tracks[b][n]) >= 0.3 for n in common)
            pairs[a, b] = pairs[b, a] = _distinct(tracks[a], tracks[b], seg // 8), same
        return pairs[a, b]
    order = sorted(tracks, key=lambda t: (min(tracks[t]), str(t)))
    for first in order:
        if first in used:
            continue
        cur, n0, start = first, min(tracks[first]), min(tracks[first])
        ids, cuts, boxes = [first], [], {}
        while True:
            switch = None
            for s in sorted(n for n in tracks[cur] if n0 + seg <= n <= start + need - seg):  # 바뀌는 지점이 구간 안
                a = tracks[cur][s]
                for u in order:
                    if u in used or u in ids or s not in tracks[u] or max(tracks[u]) - s < seg:
                        continue
                    if not two_people(ids[-1], u)[0] or any(two_people(i, u)[1] for i in ids):
                        continue
                    (ax, ay), (bx, by) = _center(a), _center(tracks[u][s])
                    if ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 <= near * (a[3] - a[1]):
                        switch = (s, u)
                        break
                if switch:
                    break
            end = switch[0] if switch else max(tracks[cur]) + 1
            boxes.update({n: v for n, v in tracks[cur].items() if n0 <= n < end})
            if not switch or end - start >= need and len(ids) > 1:
                break
            cur, n0 = switch[1], switch[0]
            ids.append(cur)
            cuts.append(n0)
        if len(ids) > 1 and max(boxes) - start >= need:
            used.update(ids)
            out.append((ids, cuts, {n: v for n, v in boxes.items() if n <= start + need}))
    return out


def meva_loiter_fp(root, window_sec, detect, limit=None):
    """배회 구성 오탐 3종: (1) switch 다른 ID 를 이어 붙임, (2) vehicle 30초 넘는 차량, (3) object/background 사람 없는 고정 상자.

    person_truth 는 상자 안에 사람이 있는지(switch 만 True). 판정 시각 = 구성한 트랙 시작 + 30초."""
    import csv
    import re
    kit = Path(root) / "repo/annotation/DIVA-phase-2/MEVA/kitware"
    with open(MEVA_STATIC_CSV, encoding="utf-8-sig") as f:
        static = {re.search(r"\.(G\d+)\.", r["video"])[1]: r for r in csv.DictReader(f) if r["id"] in MEVA_STATIC_IDS}
    evs, skipped, used = [], [], {}
    for video in sorted((Path(root) / "videos").glob("*.avi")):
        name = video.name.split(".r13")[0]
        cam = name.split(".")[-1]
        found = sorted(kit.glob(f"**/{name}.activities.yml"))
        if not found:
            skipped.append({"event_id": f"MEVA:{name}", "reason": "라벨 없음"})
            continue
        base = str(found[0])[:-len("activities.yml")]
        types = Path(base + "types.yml").read_text(encoding="utf-8")
        ids = {k: set(re.findall(r"id1: (\d+) *, cset3: \{ *" + k + r"\b", types, re.I)) for k in ("person", "vehicle")}
        geom = {}
        for m in re.finditer(r"id1: (\d+) *,[^\n]*?ts0: (\d+) *,[^\n]*?g0: (\d+) (\d+) (\d+) (\d+)",
                             Path(base + "geom.yml").read_text(encoding="utf-8")):
            box = tuple(map(int, m.groups()[2:]))
            if box[2] > box[0] and box[3] > box[1]:
                geom.setdefault(m[1], {})[int(m[2])] = box
        info = dataset.video_info(video)
        W, H, fps, total = info["width"], info["height"], info["fps"], info["frames"]
        need = round((MEVA_LOITER_SEC + window_sec) * fps)

        def add(kind, key, boxes, person, what):
            if limit and used.get(kind, 0) >= limit:
                return
            used[kind] = used.get(kind, 0) + 1
            norm = {n: _norm((x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H)
                    for n, (x1, y1, x2, y2) in boxes.items() if n < total}
            at = min(boxes) + round(MEVA_LOITER_SEC * fps)
            start = min(norm, key=lambda n: abs(n - at))
            h = round((norm[start][3] - norm[start][1]) * H)
            evs.append(_event(f"MEVA:{name}:{kind}:{key}", "MEVA-loiter-fp", "loitering", "오탐", video, norm, start, fps,
                              f"{kind}. camera={cam}. box_h={h}px. {what}", person=person, is_ir=False,
                              dwell_sec=MEVA_LOITER_SEC, split="tune" if cam in MEVA_TUNE_CAMS else "eval"))

        people = {t: geom[t] for t in ids["person"] if t in geom}
        for chain, cuts, boxes in switch_chains(people, need, round(MEVA_SEG_SEC * fps)):
            add("switch", "-".join(chain), boxes, True,
                f"라벨 사람 ID {','.join(chain)} 를 프레임 {','.join(map(str, cuts))} 에서 바꿔 이어 붙임")
        for t in sorted(ids["vehicle"] & set(geom), key=int):
            frames = sorted(geom[t])
            if frames[-1] - frames[0] >= need:
                add("vehicle", t, {n: v for n, v in geom[t].items() if n <= frames[0] + need}, False, "라벨 차량 상자")
        r = static.get(cam)
        if r and r["video"].replace("\\", "/").endswith(video.name):
            a = max(0, min(int(r["frame"]) - need // 2, total - need - 1))
            box = tuple(int(r[k]) for k in ("x1", "y1", "x2", "y2"))
            add("object", r["id"], {n: box for n in range(a, a + need + 1)}, False, f"고정 물체({r['what']}), 탐지 모델이 사람으로 잡은 상자")
            continue
        # 빈 배경: 이 영상의 사람 상자 하나를 골라, 그 자리에 라벨 사람도 탐지 결과도 없는 구간에 고정해 둔다
        ref = next((geom[t][min(geom[t])] for t in sorted(people, key=int)), None)
        for a in range(0, total - need, round(MEVA_LOITER_SEC * fps)) if ref else ():
            if any(_iou(ref, v) > 0.02 for t in people for n, v in people[t].items() if a <= n <= a + need):
                continue
            fixed = {n: ref for n in range(a, a + need + 1)}
            probe = {n: ref for n in range(a, a + need + 1, max(need // 24, 1))}
            if seen_frames(video, {"bg": probe}, detect)["bg"]:
                continue
            add("background", a, fixed, False, "라벨·탐지에 사람이 없는 자리의 고정 상자")
            break
        else:
            skipped.append({"event_id": f"MEVA:{name}:background", "reason": "빈 자리를 못 찾음"})
    return evs, skipped


# ---- 팀 쓰러짐 평가셋(2026-12-28, 팀장 제공). 원본은 읽기만 하고, 만든 상자는 평가셋 밖 파일에 둔다 ----
# 라벨 상자가 없어 팀 탐지 모델(명세 12/09 채택본 V3 yolo26s-person, imgsz 960, conf 0.10)로 만든다. E1 도 같은 상자 파일을 쓴다.
TEAM_IMGSZ, TEAM_CONF = 960, 0.10
TEAM_PICK_CONF = 0.25  # 대상·시점을 고를 때만 쓰는 값(러너 설정). conf 0.10~0.25 에는 의자 같은 오탐지가 섞인다
TEAM_SPLITS = {"조정용": "tune", "평가용": "eval"}
TEAM_KINDS = {"쓰러짐": ("진짜", "쓰러짐"), "쓰러짐 아님(헷갈림)": ("오탐", "헷갈림"), "쓰러짐 아님(평범)": ("오탐", "평범")}


def team_manifest(root):
    import csv
    with open(Path(root) / "manifest.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build_team_boxes(root, model_path, out):
    """클립마다 DETECT_STEP_SEC 간격으로 사람(class 0)을 탐지해 out(JSON)에 둔다. 이미 있으면 덮어쓰지 않는다."""
    import cv2
    out, root = Path(out), Path(root)
    if out.exists():
        raise SystemExit(f"상자 파일이 이미 있습니다(덮어쓰지 않음): {out}")
    if root.resolve() in out.resolve().parents:
        raise SystemExit("상자 파일은 평가셋 폴더 밖에 둡니다(원본은 읽기만)")
    if not model_path or not Path(model_path).is_file():
        raise SystemExit(f"--yolo-model 파일이 없습니다(내려받지 않음): {model_path}")
    from ultralytics import YOLO
    model = YOLO(str(model_path))
    clips = {}
    for k, r in enumerate(team_manifest(root)):
        video = root / r["clip"]
        info = dataset.video_info(video)
        step, dets, i = max(round(info["fps"] * DETECT_STEP_SEC), 1), {}, 0
        cap = cv2.VideoCapture(str(video))
        while cap.grab():
            if i % step == 0:
                b = model.predict(cap.retrieve()[1], classes=[0], imgsz=TEAM_IMGSZ, conf=TEAM_CONF, verbose=False, save=False, device="cpu")[0].boxes
                dets[i] = [[round(min(max(v, 0.0), 1.0), 4) for v in xy] + [round(c, 3)] for xy, c in zip(b.xyxyn.tolist(), b.conf.tolist())]
            i += 1
        cap.release()
        clips[r["clip"]] = {"fps": info["fps"], "frames": i, "width": info["width"], "height": info["height"], "dets": dets}
        print(f"[boxes] {k + 1} {r['clip']}", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(Path(model_path).read_bytes()).hexdigest()[:16]
    out.write_text(json.dumps({"model": Path(model_path).name, "sha256_16": sha, "imgsz": TEAM_IMGSZ, "conf": TEAM_CONF,
                               "step_sec": DETECT_STEP_SEC, "clips": clips}), encoding="utf-8")


def link_tracks(dets, fps):
    """프레임별 탐지 [x1,y1,x2,y2,conf] 를 가까운 것끼리 이어 [{프레임: xyxy}] 로. 2초 넘게 끊기면 새 트랙."""
    tracks = []
    for n in sorted(dets, key=int):
        i, free = int(n), list(tracks)
        for d in sorted(dets[n], key=lambda d: -d[4]):
            box = d[:4]

            def score(t):
                last = t[max(t)]
                (ax, ay), (bx, by) = _center(last), _center(box)
                near = ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 <= 0.6 * max(last[2] - last[0], last[3] - last[1])
                return _iou(last, box) + (0.01 if near else 0.0)
            open_ = [t for t in free if i - max(t) <= 2 * fps and score(t) > 0]
            if open_:
                t = max(open_, key=score)
                free.remove(t)
            else:
                t = {}
                tracks.append(t)
            t[i] = box
    return tracks


def _aspect(box, W, H):
    return (box[2] - box[0]) * W / max((box[3] - box[1]) * H, 1e-6)


def team_target(clip, fall_start_sec):
    """대상 트랙과 '가장 가로로 긴' 프레임. 쓰러짐 시작이 있으면 시작 -1초 ~ +5초 안에서만 고른다. 탐지가 없으면 None."""
    fps, W, H = clip["fps"], clip["width"], clip["height"]
    tracks = link_tracks(clip["dets"], fps)
    lo, hi = (0, 10 ** 9) if fall_start_sec is None else ((fall_start_sec - 1) * fps, (fall_start_sec + 5) * fps)
    strong = {(int(n), tuple(d[:4])) for n, v in clip["dets"].items() for d in v if d[4] >= TEAM_PICK_CONF}
    for keep in (strong, None):  # 대상 구간에 그런 상자가 하나도 없을 때만 전체에서 고른다
        cand = [(t, [n for n in t if lo <= n <= hi and (keep is None or (n, tuple(t[n])) in keep)]) for t in tracks]
        cand = [(t, ns) for t, ns in cand if ns]
        if cand:
            break
    long_ = [(t, ns) for t, ns in cand if len(t) >= 4]  # 2초 이상 잡힌 트랙 우선
    if not cand:
        return None
    if fall_start_sec is None:  # 시작 시각이 없으면 주된 사람(상자 넓이 x 신뢰도 합이 가장 큰 트랙)
        conf = {(int(n), tuple(d[:4])): d[4] for n, v in clip["dets"].items() for d in v}
        key = lambda x: sum((b[2] - b[0]) * (b[3] - b[1]) * max(conf[n, tuple(b)] - TEAM_PICK_CONF, 0) for n, b in x[0].items())
    else:  # 시작 시각이 있으면 그 구간에서 가장 가로로 누운 트랙
        key = lambda x: max(_aspect(x[0][n], W, H) for n in x[1])
    track, ns = max(long_ or cand, key=key)
    return track, max(ns, key=lambda n: _aspect(track[n], W, H))


def team_box_info(boxes_json):
    """상자 파일을 만든 모델 정보(meta.json 기록용)."""
    d = json.loads(Path(boxes_json).read_text(encoding="utf-8"))
    return {k: d.get(k) for k in ("model", "sha256_16", "imgsz", "conf", "step_sec")}


def team_fall_events(root, boxes_json, limit=None, human_json=None):
    """전부 쓰러짐 이벤트. 진짜=쓰러짐, 오탐=헷갈림·평범(kind 열로 구분). 조정용=tune, 평가용=eval.

    판정 시각: manifest 에 쓰러짐 시작 초가 있으면 시작 + hold_ms(부딪혀 넘어짐 등 '아님'도 같음).
    없으면(헷갈림·평범) 대상 상자가 가장 가로로 긴 시점(기존 구성 오탐과 같은 규칙)."""
    root = Path(root)
    store = json.loads(Path(boxes_json).read_text(encoding="utf-8"))["clips"]
    human = json.loads(Path(human_json).read_text(encoding="utf-8"))["clips"] if human_json else {}
    evs, skipped, used = [], [], {}
    for r in team_manifest(root):
        truth, kind = TEAM_KINDS[r["정답"]]
        split, eid = TEAM_SPLITS[r["분할"]], f"TEAM:{Path(r['clip']).stem}"
        if limit and used.get((kind, split), 0) >= limit:
            continue
        clip = store.get(r["clip"])
        s = r["클립 안 쓰러짐 시작(초)"].strip()
        s = float(s) if s else None
        drawn = human.get(r["clip"])  # 탐지 모델이 놓쳐 사람이 그린 상자(draw_boxes.py)
        found = team_target(clip, s) if clip else None
        if drawn and clip:
            t = {int(n): b for n, b in drawn["boxes"].items()}
            found = t, min(t)
        if not found:
            skipped.append({"event_id": eid, "reason": "대상 구간에서 사람이 탐지되지 않음", "split": split})
            continue
        used[kind, split] = used.get((kind, split), 0) + 1
        track, widest = found
        fps = clip["fps"]
        start = min(round((s + HOLD_MS / 1000) * fps), clip["frames"] - 1) if s is not None else widest
        gap = min(abs(n - start) for n in track) / fps
        missing = f" 판정 시각 상자 없음({gap:.1f}초 떨어진 상자를 씀)." if gap > 0.5 else ""
        seen = " CAUCAFall S08~S10 은 이미 본 데이터." if r["출처"].startswith("CAUCA") else ""
        evs.append(_event(eid, "TeamFall", "fall", truth, root / r["clip"], {n: track[n] for n in track if n < clip["frames"]}, start, fps,
                          f"{kind}. 출처={r['출처']}. 밝기={r['밝기']}. 장면={r['장면']}. " + ("사람이 그린 상자. " if drawn else "자동 생성 bbox(팀 탐지 V3). ")
                          + (f"시작 {s}초+hold" if s is not None else "가장 가로로 긴 시점") + "." + missing + seen,
                          person=True, is_ir="IR" in r["밝기"], split=split, kind=kind))
    return evs, skipped


def fingerprint(root, name):
    """8.6 데이터셋 버전: 파일의 (상대 경로, 크기) 해시. 내용은 읽지 않는다."""
    base = Path(root)
    items = sorted((p.relative_to(base).as_posix(), p.stat().st_size) for p in base.rglob("*") if p.is_file())
    return {"dataset": name, "files": len(items), "sha1": hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]}
