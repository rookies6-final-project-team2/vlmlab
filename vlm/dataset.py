"""vlm/dataset.py - 로컬 `datasets/` 의 영상·라벨을 코드가 읽는 입구 (구조는 docs/datasets.md).

데이터 파일은 git 에 없다. 이 모듈은 폴더를 훑고(scan_*), 라벨을 해석하고(evidence_boxes, fall_interval),
영상에서 프레임을 뽑는다(read_frames). 모델 호출·평가는 하지 않는다.

정하지 않은 것(호출하는 쪽이 넘긴다):
  - Sample2 근거 frame_id 의 fps: 영상 1개로 15fps 라고 추정만 했다(docs/datasets.md). label_fps 필수 인자, 기본값 없음.
  - 정답 이벤트 시각, 평가 대상 폴더: 결정 #5 미정. 이 모듈은 라벨에 적힌 값을 그대로 돌려줄 뿐이다.
폴더 이름 -> 명세 유형 매핑(SAMPLE2_TYPE)은 명세에 있는 유형 중 뜻이 분명한 것만 넣었다. 나머지는 None.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from vlm import core

# Sample2 세부 이벤트 폴더 이름 -> 명세 유형(영문). 싸움·이륜차 등 명세에 없는 유형과
# '뒤따라가며 배회'(명세의 배회와 같은지 판단 보류)는 넣지 않았다 -> None.
SAMPLE2_TYPE = {
    "특정 구역 내 지속 배회": "loitering",
    "경계선을 통한 침입": "intrusion",
    "비정상적인 경로로의 침범": "intrusion",
}


def load_json(path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- 좌표·시각
def bbox_norm(box, width: int, height: int) -> list:
    """픽셀 x1,y1,x2,y2 -> 0~1 (명세 bbox). 범위 밖이면 ValueError (명세: 범위 밖은 400 대상)."""
    if len(box) != 4 or width <= 0 or height <= 0:
        raise ValueError(f"bbox/해상도가 이상함: {box}, {width}x{height}")
    x1, y1, x2, y2 = box
    out = [x1 / width, y1 / height, x2 / width, y2 / height]
    if any(v < 0 or v > 1 for v in out):
        raise ValueError(f"bbox 가 0~1 범위 밖: {box} / {width}x{height}")
    return out


def evidence_boxes(label: dict, view: str, *, label_fps: float) -> list:
    """Sample2 근거 -> [{"t_sec", "label_frame", "obj_id", "obj_label", "bbox_px"}] (시각 순).

    t_sec = frame_id / label_fps (영상 시작 기준 초). label_fps 는 미정이라 필수 인자다.
    """
    if label_fps <= 0:
        raise ValueError("label_fps 는 양수여야 한다")
    ev = label["annotations"]["evidence"].get(view)
    if ev is None:
        raise KeyError(f"근거에 시점 {view!r} 이 없다: {list(label['annotations']['evidence'])}")
    n = len(ev["frame_id"])
    if not (len(ev["obj_id"]) == len(ev["obj_label"]) == len(ev["obj_bbox"]) == n):
        raise ValueError("근거 목록 길이가 서로 다르다")
    rows = [{"t_sec": ev["frame_id"][i] / label_fps, "label_frame": ev["frame_id"][i], "obj_id": ev["obj_id"][i],
             "obj_label": ev["obj_label"][i], "bbox_px": ev["obj_bbox"][i]} for i in range(n)]
    return sorted(rows, key=lambda r: r["t_sec"])


def fall_interval(label: dict, *, fps: float):
    """Sample 낙상 라벨 -> (시작 초, 종료 초). 비낙상이면 None. 프레임 번호는 영상 프레임(scene_length 기준)."""
    if fps <= 0:
        raise ValueError("fps 는 양수여야 한다")
    if label["scene_info"]["scene_IsFall"] != "낙상":
        return None
    sd = label["sensordata"]
    return sd["fall_start_frame"] / fps, sd["fall_end_frame"] / fps


# --------------------------------------------------------------------------- 폴더 훑기
def scan_sample2(root) -> list:
    """Sample2 -> [{"dataset","id","category","event","type"|None,"label","videos":{view: path}}]."""
    base = Path(root) / "Sample2"
    out = []
    for lab in sorted(base.glob("02.라벨링데이터/*/*/*/*.json")):
        cat, event, scene = lab.relative_to(base / "02.라벨링데이터").parts[:3]
        d = load_json(lab)
        videos = {v["view"]: base / "01.원천데이터" / cat / event / scene / v["filename"] for v in d["videos"]}
        out.append({"dataset": "Sample2", "id": scene, "category": cat, "event": event,
                    "type": SAMPLE2_TYPE.get(event), "label": lab, "videos": videos})
    return out


def scan_sample(root) -> list:
    """Sample(낙상) -> [{"dataset","id","type"("fall"|None),"label","video","fall_frames"((시작,종료)|None)}]."""
    base = Path(root) / "Sample"
    out = []
    for lab in sorted(base.glob("02.라벨링데이터/영상/*/*/*/*.json")):
        rel = lab.relative_to(base / "02.라벨링데이터")
        d = load_json(lab)
        is_fall = d["scene_info"]["scene_IsFall"] == "낙상"
        sd = d["sensordata"]
        out.append({"dataset": "Sample", "id": d["metadata"]["scene_id"], "type": "fall" if is_fall else None,
                    "label": lab, "video": base / "01.원천데이터" / rel.with_suffix(".mp4"),
                    "fall_frames": (sd["fall_start_frame"], sd["fall_end_frame"]) if is_fall else None})
    return out


# --------------------------------------------------------------------------- 프레임
def video_info(path) -> dict:
    """{"fps","frames","width","height","duration_sec"} (OpenCV 가 알려 주는 값)."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise FileNotFoundError(f"영상을 열 수 없다: {path}")
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        return {"fps": fps, "frames": n, "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)), "duration_sec": n / fps if fps else 0.0}
    finally:
        cap.release()


def read_frames(path, start_sec: float, end_sec: float, fps: float, max_side: int) -> list:
    """[start_sec, end_sec) 를 fps 간격으로 뽑아 [(t_sec, jpg_bytes)] (긴 변을 max_side 로 줄임)."""
    import cv2
    if fps <= 0 or end_sec <= start_sec or start_sec < 0:
        raise ValueError(f"구간이 이상함: {start_sec}~{end_sec}s, fps={fps}")
    info = video_info(path)
    if not info["fps"]:
        raise ValueError(f"영상 fps 를 알 수 없다: {path}")
    cap = cv2.VideoCapture(str(path))
    out = []
    try:
        i = 0
        while True:
            t = start_sec + i / fps
            if t >= end_sec or t >= info["duration_sec"]:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * info["fps"]))
            ok, fr = cap.read()
            if not ok:
                break
            ok2, buf = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ok2:
                out.append((t, core.prep_image(buf.tobytes(), max_side)))
            i += 1
    finally:
        cap.release()
    return out


def attach_bboxes(frames, boxes, tol_sec: float) -> list:
    """[(t_sec, jpg)] + 정규화 박스 [{"t_sec","bbox"}] -> [(t_sec, jpg, bbox|None)].

    tol_sec 안에 라벨이 없는 프레임은 None (보간하지 않는다: build_clip 이 '대상 bbox 없음'으로 처리)."""
    out = []
    for t, jpg in frames:
        best = min(boxes, key=lambda b: abs(b["t_sec"] - t), default=None)
        out.append((t, jpg, best["bbox"] if best is not None and abs(best["t_sec"] - t) <= tol_sec else None))
    return out


def make_frame_source(path, boxes, *, base_ts_ms: int, fps: float, max_side: int, tol_sec: float) -> Callable[[dict], list]:
    """judge(frame_source=...) 용: req["clip"] 의 start_ts/end_ts(epoch ms) 구간을 영상에서 읽어 [(ts_ms, jpg, bbox|None)].

    영상 0초 = base_ts_ms. boxes 는 [{"t_sec","bbox"(0~1)}]."""
    def source(req: dict) -> list:
        clip = req["clip"]
        start = max((clip["start_ts"] - base_ts_ms) / 1000.0, 0.0)
        end = (clip["end_ts"] - base_ts_ms) / 1000.0
        frames = attach_bboxes(read_frames(path, start, end, fps, max_side), boxes, tol_sec)
        return [(base_ts_ms + round(t * 1000), jpg, bbox) for t, jpg, bbox in frames]
    return source
