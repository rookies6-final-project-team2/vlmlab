"""experiments/E2/e2_inputs.py - E2 입력 형태: 공용 프롬프트(core.build_quick/clip)의 이미지와 관련 문장만 바꾼다.

형태(form)
  orig    원본 프레임 + bbox 좌표 텍스트 (기준, 명세 4.1 기본안)
  overlay bbox 를 그려 넣은 프레임 (좌표 텍스트 없음, 상자 위에 track_id)
  crop    대상 주변을 잘라낸 프레임 (bbox 텍스트 없음 또는 크롭 기준으로 다시 계산, 명세 3장)
  both    전체 프레임(좌표 텍스트) + 크롭. 시각 N개에 이미지 최대 2N장

프레임은 원본 해상도 JPEG 로 받아야 한다(러너가 E0-1 에 max_side=0 을 넘긴다). 자른 뒤에 --max-side 로 줄인다.
bbox 가 없는 프레임은 보간하지 않고 전체 프레임을 그대로 보낸다(개수를 기록).

데이터셋 ID 에는 동작 이름 등 정답이 들어 있다(예: CAUCAFall:...:Kneel). mock-v0.3 부터 공용 clip 프롬프트는 event_id 를
넣지 않는다. 그래도 공용 함수에는 데이터셋 ID 대신 UUID 를 넘긴다(프롬프트가 다시 바뀌어도 새지 않게).
"""
from __future__ import annotations

import hashlib
import io
import random
import uuid

from vlm import core

FORMS = ("orig", "overlay", "crop", "both")
NOTATIONS = ("T0", "T1", "T2")  # T3(영상 입력)은 프레임별 이미지 조합과 함께 쓸 수 없어 뺐다(DESIGN.md)

QUICK_LEAD = "이 이미지는 무인 현장 카메라의 프레임 1장입니다.\n"
CLIP_TIME_T1 = "- 각 프레임 앞의 [t=+N.Ns] 는 클립 시작 후 경과 시간입니다."
CLIP_BBOX = " bbox 는 0~1000 상대 좌표 [x1,y1,x2,y2] 입니다.\n"
NO_BBOX = "대상 bbox 없음(이 프레임에서 검출되지 않음)"


def neutral_id(event_id):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "vlmlab-e2:" + str(event_id)))


def _replace(text, old, new):
    assert old in text, f"core 의 프롬프트 문구가 바뀌었다: {old!r}"
    return text.replace(old, new, 1)


# --------------------------------------------------------------------------- 이미지
def _open(jpg):
    from PIL import Image
    return Image.open(io.BytesIO(jpg)).convert("RGB")


def _save(im):
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def resize(jpg, max_side):
    return core.prep_image(jpg, max_side)


def draw_box(jpg, bbox, track_id, max_side, color, width):
    """줄인 뒤에 그려 선 두께가 보내는 이미지 기준이 되게 한다."""
    from PIL import ImageDraw, ImageFont
    im = _open(resize(jpg, max_side))
    d = ImageDraw.Draw(im)
    x1, y1, x2, y2 = (round(v * s) for v, s in zip(bbox, (im.width, im.height) * 2))
    d.rectangle([x1, y1, max(x2, x1 + 1), max(y2, y1 + 1)], outline=color, width=width)
    size = max(12, width * 6)
    font = ImageFont.load_default(size=size)
    d.text((x1, max(y1 - size - 2, 0)), str(track_id), fill=color, font=font)
    return _save(im)


def crop_window(bbox, margin, w, h):
    """bbox(0~1) 를 상자 너비·높이의 margin 배만큼 사방으로 넓힌 픽셀 창."""
    x1, y1, x2, y2 = bbox
    mx, my = (x2 - x1) * margin, (y2 - y1) * margin
    left, top = max(int((x1 - mx) * w), 0), max(int((y1 - my) * h), 0)
    right, bottom = min(round((x2 + mx) * w), w), min(round((y2 + my) * h), h)
    left, top = min(left, w - 1), min(top, h - 1)
    return left, top, max(right, left + 1), max(bottom, top + 1)


def union_box(boxes):
    got = [b for b in boxes if b is not None]
    if not got:
        return None
    return [min(b[0] for b in got), min(b[1] for b in got), max(b[2] for b in got), max(b[3] for b in got)]


def crop(jpg, bbox, window_box, margin, max_side):
    """window_box 를 기준으로 잘라 (jpg, 크롭 기준 bbox, 원본 픽셀 크기)."""
    im = _open(jpg)
    w, h = im.size
    left, top, right, bottom = crop_window(window_box, margin, w, h)
    cw, ch = right - left, bottom - top
    rel = [min(max(v, 0.0), 1.0) for v in ((bbox[0] * w - left) / cw, (bbox[1] * h - top) / ch,
                                           (bbox[2] * w - left) / cw, (bbox[3] * h - top) / ch)]
    return resize(_save(im.crop((left, top, right, bottom))), max_side), rel, (cw, ch)


# --------------------------------------------------------------------------- 시각
def clock_start(event_id, seed):
    """공개 데이터에는 촬영 시각이 없어 이벤트마다 시드로 정한 임의 시각(초)."""
    digest = hashlib.sha1(f"{seed}:{event_id}".encode()).hexdigest()[:8]
    return random.Random(int(digest, 16)).randrange(86400)


def hms(sec):
    s = int(sec) % 86400
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


# --------------------------------------------------------------------------- 프롬프트
def make_builders(cond, base_quick, base_clip, log):
    """cond: {"form","notation","max_side","crop_margin","crop_mode","crop_text","box_color","box_width","t2_seed","track_id"}.
    log(dict) 는 보낸 입력 기록(이미지 없이 크기와 글)."""
    form, notation, side = cond["form"], cond["notation"], cond["max_side"]

    def sizes(images):
        return [list(_open(j).size) for j in images]

    def record(stage, event_id, content, images, **more):
        log(dict(stage=stage, event_id=event_id, prompt_event_id=neutral_id(event_id), n_images=len(images),
                 image_sizes=sizes(images), texts=[c["text"] for c in content if c["type"] == "text"], **more))

    def image_part(jpg):
        return {"type": "image_url", "image_url": {"url": core.data_url(jpg)}}

    def build_quick(frames, bbox, is_ir, ev):
        msgs = base_quick(frames, bbox, is_ir, neutral_id(ev))
        jpg = frames[0][1]
        text = msgs[1]["content"][-1]["text"]
        coords = f"bbox {core.bbox_1000(bbox)} (0~1000 상대 좌표, [x1,y1,x2,y2]) 영역의 대상이 '사람'인지 판단하세요.\n"
        more = {"bbox_norm": [round(v, 4) for v in bbox]}
        if form == "orig":
            images = [resize(jpg, side)]
        elif form == "overlay":
            images = [draw_box(jpg, bbox, cond["track_id"], side, cond["box_color"], cond["box_width"])]
            text = _replace(text, coords, "이미지에 상자로 표시한 대상이 '사람'인지 판단하세요.\n")
        else:
            small, rel, px = crop(jpg, bbox, bbox, cond["crop_margin"], side)
            more["crop_px"] = [list(px)]
            if form == "crop":
                images = [small]
                text = _replace(text, QUICK_LEAD, "이 이미지는 무인 현장 카메라 프레임 1장에서 대상 주변을 잘라낸 것입니다.\n")
                text = _replace(text, coords,
                                f"bbox {core.bbox_1000(rel)} (0~1000 상대 좌표, 잘라낸 이미지 기준 [x1,y1,x2,y2]) "
                                "영역의 대상이 '사람'인지 판단하세요.\n" if cond["crop_text"] == "recalc"
                                else "가운데 있는 대상이 '사람'인지 판단하세요.\n")
            else:
                images = [resize(jpg, side), small]
                text = _replace(text, QUICK_LEAD, "무인 현장 카메라의 프레임 1장입니다. 첫 이미지는 전체 프레임, "
                                "둘째 이미지는 같은 프레임에서 대상 주변을 잘라낸 것입니다.\n")
        content = [image_part(j) for j in images] + [{"type": "text", "text": text}]
        msgs[1]["content"] = content
        record("quick", ev, content, images, **more)
        return msgs

    def build_clip(frames, bbox, is_ir, ev, etype, started_rel=None, schema=None, concise=False,
                   track_id=1, frame_bboxes=None, **extra):  # extra: rule 처럼 공용 함수가 받는 나머지 인자
        boxes = frame_bboxes if frame_bboxes is not None else [bbox] * len(frames)
        t0 = frames[0][0]
        rel_t = [(ts - t0) / 1000 for ts, _ in frames]
        msgs = base_clip(frames, bbox, is_ir, neutral_id(ev), etype, started_rel=started_rel, schema=schema,
                         concise=concise, track_id=track_id, frame_bboxes=boxes, **extra)
        head, tail = msgs[1]["content"][0]["text"], msgs[1]["content"][-1]

        wall = clock_start(ev, cond["t2_seed"]) if notation == "T2" else 0
        time_line = {
            "T0": "- 프레임은 시간 순서대로 주어집니다. timeline 의 t_sec 는 클립 시작 후 경과 초입니다.",
            "T1": CLIP_TIME_T1,
            "T2": "- 각 프레임 앞의 [HH:MM:SS] 는 촬영 현지 시각입니다. timeline 의 t_sec 는 첫 프레임 시각부터의 경과 초입니다.",
        }[notation]
        form_line = {
            "orig": CLIP_BBOX,
            "overlay": " 대상은 프레임에 상자와 번호(track_id)로 표시했습니다.\n",
            "crop": " 각 프레임은 대상 주변을 잘라낸 것입니다."
                    + (" bbox 는 잘라낸 이미지 기준 0~1000 상대 좌표 [x1,y1,x2,y2] 입니다.\n"
                       if cond["crop_text"] == "recalc" else "\n"),
            "both": " 시각마다 전체 프레임과, 같은 프레임에서 대상 주변을 잘라낸 이미지를 차례로 줍니다. "
                    "bbox 는 전체 프레임 기준 0~1000 상대 좌표 [x1,y1,x2,y2] 입니다.\n",
        }[form]
        head = _replace(head, CLIP_TIME_T1 + CLIP_BBOX, time_line + form_line)
        if notation != "T1":
            start = started_rel if started_rel is not None else 0.0
            line = f"- 규칙 충족 시각(클립 기준 상대 초): {start:.1f}\n"
            head = _replace(head, line, "" if notation == "T0" else f"- 규칙 충족 시각: {hms(wall + start)}\n")

        window = union_box(boxes) if form in ("crop", "both") and cond["crop_mode"] == "union" else None
        content, images, crops = [{"type": "text", "text": head}], [], []
        for i, ((_, jpg), box) in enumerate(zip(frames, boxes)):
            when = {"T0": "", "T1": f"[t=+{rel_t[i]:.1f}s] ", "T2": f"[{hms(wall + rel_t[i])}] "}[notation]
            name = f"{when}프레임 {i + 1}/{len(frames)}"
            coords = f"bbox {core.bbox_1000(box)}" if box is not None else NO_BBOX
            if form == "orig":
                parts = [(f"{name}, {coords}", resize(jpg, side))]
            elif form == "overlay":
                parts = [(name, draw_box(jpg, box, track_id, side, cond["box_color"], cond["box_width"]))
                         if box is not None else (f"{name}, {NO_BBOX}", resize(jpg, side))]
            else:
                parts = []
                # union: bbox 가 없는 프레임도 같은 창으로 자른다. frame: 그 프레임은 전체를 보낸다
                win = window if window is not None else box
                if form == "both":
                    parts.append((f"{name} 전체, {coords}", resize(jpg, side)))
                if win is not None:
                    small, rel, px = crop(jpg, box if box is not None else win, win, cond["crop_margin"], side)
                    crops.append(list(px))
                    note = "" if form == "both" else (
                        f", {NO_BBOX}" if box is None else
                        f", bbox {core.bbox_1000(rel)}" if cond["crop_text"] == "recalc" else "")
                    parts.append((f"{name} 크롭{note}", small))
                elif form == "crop":
                    parts.append((f"{name}, {NO_BBOX}, 잘라내지 않은 전체 프레임", resize(jpg, side)))
            for label, image in parts:
                content += [{"type": "text", "text": label}, image_part(image)]
                images.append(image)
        content.append(tail)
        msgs[1]["content"] = content
        record("clip", ev, content, images, n_times=len(frames), frames_no_bbox=sum(b is None for b in boxes),
               crop_px=crops)
        return msgs

    return build_quick, build_clip
