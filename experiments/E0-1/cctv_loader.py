"""experiments/E0-1/cctv_loader.py - 다각도 CCTV 생활안전 데이터(AI Hub) 입력을 E0-1 이벤트로 바꾼다.

폴더 구조(내려받은 그대로, --cctv-root 는 '2.데이터(NIA)' 폴더):
  <root>/<Training|Validation>/02.라벨링데이터/TL_*.zip | VL_*.zip   라벨. 풀지 않고 메모리에서 읽는다
  <root>/<Training|Validation>/01.원천데이터/*.zip 또는 *.mp4        영상. zip 이면 필요한 파일만 --video-cache 에 푼다
원본은 읽기만 한다. 분리(2026-12-22 사용자 결정): Validation = 평가용, Training = 프롬프트 튜닝용이며
튜닝용에서는 평가용과 같은 날짜·CCTV 배치에서 10분 이내에 찍힌 장면을 뺀다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

from vlm import dataset

# 라벨 zip 이름의 일부 -> 명세 유형. '특정 인물을 뒤따라가며 배회'는 추적 대상이 여럿이라 넣지 않는다.
ZIP_TYPES = {"침입_경계선을통한침입": "intrusion", "침입_비정상적인경로로의침범": "intrusion",
             "스토킹_특정구역내지속배회": "loitering"}
GAP_SEC = 600


def label_zips(root, split):
    return sorted((Path(root) / split / "02.라벨링데이터").glob("*.zip"))


def read_labels(root, split):
    """[(유형, 장면 ID, 라벨 dict)] 장면 ID 순."""
    out = []
    for zp in label_zips(root, split):
        etype = next((t for k, t in ZIP_TYPES.items() if k in zp.name), None)
        if etype is None:
            continue
        with zipfile.ZipFile(zp) as z:
            for n in z.namelist():
                if n.endswith(".json"):
                    out.append((etype, Path(n).stem, json.loads(z.read(n).decode("utf-8-sig"))))
    return sorted(out, key=lambda x: (x[0], x[1]))


def _captures(label):
    for v in label["videos"]:
        h, m, s = map(int, v["time"].split(":"))
        yield (v["date"], v["cctv_distribution"]), h * 3600 + m * 60 + s


def near_evaluation(labels, eval_labels, gap=GAP_SEC):
    """labels 중 평가용 촬영과 같은 날짜·배치에서 gap 초 이내인 장면 ID 집합."""
    idx = defaultdict(list)
    for _, _, lb in eval_labels:
        for k, t in _captures(lb):
            idx[k].append(t)
    return {sid for _, sid, lb in labels if any(abs(t - u) <= gap for k, t in _captures(lb) for u in idx.get(k, []))}


UNDECIDED = "frame_id 의 fps 를 판정할 수 없음"
SLACK = 1  # "프레임 범위" 양 끝에서 허용하는 프레임 수(반올림 오차)


def view_fps(label, view, video_fps, label_fps):
    """이 시점의 frame_id 에 쓸 fps. label_fps 가 숫자면 그 값, "auto" 면 시점마다 판정하고 못 하면 None.

    판정(명세에 없는 방법, 2026-12-22 채택): 근거 문장의 "프레임 범위 a~b" 는 영상 프레임 번호로 본다(범위 길이 ÷
    캡션의 초가 약 30). frame_id 가 모두 범위 안이면 영상 fps, 모두 2배 해야 범위 안이면 그 절반.
    둘 다 맞거나, 섞였거나, 어느 쪽도 아니거나, 범위가 없으면 None(그 시점은 제외). 범위 양 끝에 SLACK 프레임을 허용한다.
    프레임마다 따로 고르지 않는다(섞인 시점에서 빗나간 박스가 나온 사례가 있음).
    """
    if label_fps != "auto":
        return label_fps
    ev = label["annotations"]["evidence"].get(view) or {}
    m = re.search(r"프레임 범위\s*(\d+)\s*~\s*(\d+)", ev.get("evidence_text", ""))
    ids = ev.get("frame_id") or []
    if not m or not ids or not video_fps:
        return None
    a, b = int(m[1]) - SLACK, int(m[2]) + SLACK
    full = all(a <= f <= b for f in ids)
    half = all(a <= 2 * f <= b for f in ids)
    if full == half:
        return None
    return video_fps if full else video_fps / 2


def check_cache(cache, forbidden):
    """영상을 푸는 폴더가 원본 데이터 폴더(그 자체나 안쪽)면 거부한다. 원본은 읽기만 한다."""
    norm = lambda p: os.path.normcase(os.path.realpath(p))  # noqa: E731
    c = norm(cache)
    for f in forbidden:
        f = norm(f)
        if c == f or c.startswith(f.rstrip(os.sep) + os.sep):
            raise SystemExit(f"--video-cache 는 원본 데이터 폴더 안에 둘 수 없습니다(읽기 전용): {cache}")


class Videos:
    """파일 이름으로 영상을 찾는다. 낱개 mp4 는 그대로, zip 안의 것은 cache 폴더에 그 파일만 푼다."""

    def __init__(self, root, split, cache):
        src = Path(root) / split / "01.원천데이터"
        self.cache = Path(cache) if cache else None
        self.loose = {p.name: p for p in src.rglob("*.mp4")} if src.exists() else {}
        self.zipped = {}
        for zp in sorted(src.glob("*.zip")) if src.exists() else []:
            with zipfile.ZipFile(zp) as z:
                for n in z.namelist():
                    if n.lower().endswith(".mp4"):
                        self.zipped[Path(n).name] = (zp, n)

    def has(self, name):
        return name in self.loose or name in self.zipped

    def path(self, name):
        if name in self.loose:
            return self.loose[name]
        zp, member = self.zipped[name]
        if self.cache is None:
            raise SystemExit("영상이 zip 안에 있습니다. 풀어 둘 임시 폴더를 --video-cache 로 주세요(datasets/ 밖)")
        out = self.cache / name  # 파일 이름만 써서 zip 안의 경로로 폴더 밖에 쓰지 않게 한다
        with zipfile.ZipFile(zp) as z:
            info = z.getinfo(member)
            if out.exists() and out.stat().st_size == info.file_size:
                return out
            self.cache.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".part")
            with z.open(info) as src, open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
            tmp.replace(out)
        return out


def events(root, split, label_fps, cache, limit=None, forbidden=()):
    """(이벤트, 제외 목록). limit 는 유형별로 앞(장면 ID 순)에서 쓸 장면 수."""
    labels = read_labels(root, split)
    if not labels:
        raise SystemExit(f"라벨 zip 이 없습니다: {Path(root) / split / '02.라벨링데이터'}")
    if cache:
        check_cache(cache, [root, *forbidden])
    near = set()
    if split == "Training":
        eval_labels = read_labels(root, "Validation")
        if not eval_labels:  # 평가용을 모르면 가까운 촬영을 못 빼서 튜닝용에 평가용 장면이 섞일 수 있다
            raise SystemExit(f"Validation 라벨 zip 이 없어 평가용과 가까운 촬영을 뺄 수 없습니다: {Path(root) / 'Validation' / '02.라벨링데이터'}")
        near = near_evaluation(labels, eval_labels)
    videos = Videos(root, split, cache)
    evs, skipped, used = [], [], defaultdict(int)
    for etype, sid, label in labels:
        if sid in near:
            continue  # 튜닝용에서 평가용과 가까운 촬영은 뺀다
        if limit and used[etype] >= limit:
            continue
        names = {v["view"]: v["filename"] for v in label["videos"]}
        added = False
        for view, name in sorted(names.items()):
            eid = f"CCTV:{split}:{sid}:{view}"
            rows = dataset.evidence_boxes(label, view, label_fps=1.0)  # obj_id 확인용. 시각은 아래에서 다시 계산
            tids = {str(r["obj_id"]) for r in rows}
            if len(tids) != 1 or "," in next(iter(tids)):
                skipped.append({"event_id": eid, "reason": f"obj_id 가 하나가 아님: {sorted(tids)}"})
                continue
            if not videos.has(name):
                skipped.append({"event_id": eid, "reason": "영상 없음"})
                continue
            path = videos.path(name)
            info = dataset.video_info(path)
            fps = view_fps(label, view, info["fps"], label_fps)
            if fps is None:
                skipped.append({"event_id": eid, "reason": UNDECIDED})
                continue
            rows = dataset.evidence_boxes(label, view, label_fps=fps)
            boxes = [{"t_sec": r["t_sec"], "bbox": dataset.bbox_norm(r["bbox_px"], info["width"], info["height"])}
                     for r in rows]
            evs.append({"event_id": eid, "source": f"cctv-{split}", "type": etype, "truth": "진짜",
                        "person_truth": True, "video": path, "boxes": boxes, "started_sec": boxes[0]["t_sec"],
                        "track_id": int(next(iter(tids))), "camera_id": view,
                        "note": f"started_sec=첫 근거 frame_id/{fps:g} (입력 위치, 정답 시각 아님)"})
            added = True
        used[etype] += added
    return evs, skipped


def fingerprint(root, split):
    """8.6 데이터셋 버전: 라벨·영상 파일의 (상대 경로, 크기) 해시. 파일은 읽지 않는다."""
    import hashlib
    base = Path(root) / split
    items = sorted((p.relative_to(base).as_posix(), p.stat().st_size) for p in base.rglob("*") if p.is_file())
    return {"dataset": f"다각도 CCTV 생활안전 {split}", "files": len(items),
            "sha1": hashlib.sha1(json.dumps(items).encode()).hexdigest()[:12]}
