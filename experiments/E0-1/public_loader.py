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
                              f"{short}. camera={cam}. box_h={h}px. {note}. 라벨 bbox", is_ir=False,
                              **({"dwell_sec": MEVA_LOITER_SEC} if etype == "loitering" else {})))
            used[short] = used.get(short, 0) + 1
    return evs, skipped


def fingerprint(root, name):
    """8.6 데이터셋 버전: 파일의 (상대 경로, 크기) 해시. 내용은 읽지 않는다."""
    base = Path(root)
    items = sorted((p.relative_to(base).as_posix(), p.stat().st_size) for p in base.rglob("*") if p.is_file())
    return {"dataset": name, "files": len(items), "sha1": hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]}
