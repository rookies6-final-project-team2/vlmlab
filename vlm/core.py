#!/usr/bin/env python3
"""vlm/core.py - AIVIS VLM 호출 지연 측정용 mock (즉시 quick / 구간 clip / 인상착의 appearance)

기준 문서: 12/09 명세 (VLM 입출력 명세 v0.8, VLM 설계·실험 계획 v0.9 보완, 이벤트 판정 정의서 v0.9, API 설계서 v0.7 보완)
  - 이벤트 단위: 사건(incident) 묶음 없음. 요청 1건 = 이벤트 1건(appearance 만 출동 1건)
  - 유형별 호출 (점수 선별 폐지, 12/05):
      quick      모든 이벤트: 근거 프레임 1장 + 대상 bbox -> is_person / confidence / summary(40자)
      clip       배회·쓰러짐만: 시간순 프레임 + bbox -> summary, description, action, is_false_positive,
                 reasons, appearance, dispatch_needed, confidence, needs_more_frames, timeline
                 (배회: ROI 안 행동 묘사 / 쓰러짐: 실제 쓰러짐 검증, 앉기·숙이기·스스로 눕기는 오탐 의심)
      appearance 출동 확정된 침입·이탈만, 출동 1건당 한 번: targets[{event_id, appearance}]
  - clip 구간: 시작 = max(entered_at-10초, started_at-30초), 끝 = started_at + N초 (N 기본 3)
      -> 시작점은 started_at 보다 min(dwell+10, 30)초 앞 (dwell = entered_at~started_at, --dwell-sec)
  - 재판단 기본 끔(attempt 항상 1). 아래 "규격 위반 1회 재시도"는 재판단과 별개인 VLM 서버의 JSON 검증 재시도
  - 지연 정의: quick = start 수신~quick 응답
               clip  = started_at~clip 응답 (= 구간 끝까지 대기 N초 + 호출 시간)
               appearance = 출동 확정~appearance 응답 (호출 시간)
  - 실제 시스템에서는 VLM 이 수집 MediaMTX Playback(/get)에서 프레임을 직접 읽고(12/07), 이 mock 은 영상 파일에서 대신 읽는다

백엔드 (둘 다 OpenAI 호환 /chat/completions 로 호출, 같은 입력으로 비교 가능)
  ollama : 로컬 또는 GPU 서버의 Ollama (OLLAMA_HOST 로 원격 지정)
  api    : 외부 API (환경변수 QWEN_API_KEY / QWEN_API_BASE / QWEN_API_MODEL)

사용 예
  python -m vlm.core setup                                  # Ollama 확인 + 모델 pull
  python -m vlm.core run --demo --repeat 3 --type 배회         # 합성 프레임으로 배관 점검
  python -m vlm.core run --video clip.mp4 --type 쓰러짐 --dwell-sec 2
  python -m vlm.core run --video clip.mp4 --type 침입           # quick + appearance (clip 없음)
  python -m vlm.core run --frames ./frames --type 배회 --overlap-quick 5   # clip 처리 중 quick 지연
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("requests 가 필요합니다: pip install requests")

PROMPT_VERSION = "mock-v0.4"  # 12/09 명세. v0.3: clip 에서 event_id 제거, v0.4: 규칙 기준값·dispatch_needed·다시 일어남·배회 오탐 기준
# 주의: Ollama 의 'qwen3-vl:4b' 기본 태그는 thinking 계열이라 추론 토큰 때문에 지연이 크게 늘고
# JSON-only 출력이 깨질 수 있다. 지연 측정에는 instruct 태그를 쓴다.
# 이 값은 Ollama 모델 태그다(setup·run 의 기본 backend 가 ollama). vLLM 서버(served-model-name qwen3-vl-4b)에 붙일 때는
# 기본값을 쓰면 모델 이름이 맞지 않으니 반드시 --model qwen3-vl-4b 를 명시한다.
DEFAULT_MODEL = "qwen3-vl:4b-instruct"
MIN_OLLAMA = (0, 12, 7)  # Qwen3-VL 최소 Ollama 버전


# --------------------------------------------------------------------------- 공통 유틸
def ollama_base(host: str | None = None) -> str:
    h = host or os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434"
    if not re.match(r"^https?://", h):
        h = "http://" + h
    if not re.search(r":\d+(/|$)", h.split("://", 1)[1]):
        h += ":11434"
    return h.rstrip("/")


def pct(vals, p):
    s = sorted(v for v in vals if v is not None)
    if not s:
        return None
    k = (len(s) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def mime_of(b: bytes) -> str:
    return "image/png" if b[:4] == b"\x89PNG" else "image/jpeg"


def data_url(b: bytes) -> str:
    return f"data:{mime_of(b)};base64,{base64.b64encode(b).decode()}"


def prep_image(b: bytes, max_side: int) -> bytes:
    """긴 변을 max_side 로 줄여 JPEG 로 재인코딩 (Pillow 없으면 원본)."""
    if max_side <= 0:
        return b
    try:
        from PIL import Image
    except ImportError:
        return b
    im = Image.open(io.BytesIO(b)).convert("RGB")
    w, h = im.size
    s = max(w, h)
    if s > max_side:
        im = im.resize((round(w * max_side / s), round(h * max_side / s)))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def parse_bbox(s: str):
    v = [float(x) for x in s.split(",")]
    if len(v) != 4 or not (0 <= v[0] < v[2] <= 1 and 0 <= v[1] < v[3] <= 1):
        raise SystemExit("--bbox 는 0~1 정규화 [x1,y1,x2,y2] (x1<x2, y1<y2) 이어야 합니다")
    return v


def bbox_1000(b):  # Qwen3-VL 은 0~1000 상대 좌표 (명세 4-3)
    return [round(x * 1000) for x in b]


def parse_json(text: str):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        i, j = t.find("{"), t.rfind("}")
        if i >= 0 and j > i:
            try:
                return json.loads(t[i : j + 1])
            except Exception:
                return None
    return None


# --------------------------------------------------------------------------- 프레임 로딩
def demo_frames(a):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise SystemExit("--demo 는 Pillow 가 필요합니다: pip install pillow")
    n = max(a.clip_frames, 8)
    W, H = 640, 360
    base = int(time.time() * 1000)
    out = []
    for i in range(n):
        im = Image.new("RGB", (W, H), (70, 74, 80))
        d = ImageDraw.Draw(im)
        d.rectangle([0, int(H * 0.85), W, H], fill=(55, 58, 62))
        x = int(W * (0.1 + 0.6 * i / max(n - 1, 1)))
        d.ellipse([x + 20, int(H * 0.22), x + 52, int(H * 0.22) + 32], fill=(220, 190, 160))
        d.rectangle([x + 10, int(H * 0.22) + 34, x + 62, int(H * 0.88)], fill=(40, 90, 160))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        out.append((base + round(i * 1000 / a.fps), buf.getvalue()))
    return out


def load_frames(a):
    if a.demo:
        return demo_frames(a)
    if a.frames:
        files = sorted(p for p in Path(a.frames).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        if not files:
            raise SystemExit(f"{a.frames} 에 이미지가 없습니다")
        base = int(time.time() * 1000)
        out = []
        for i, p in enumerate(files):
            ts = int(p.stem) if p.stem.isdigit() and len(p.stem) >= 12 else base + round(i * 1000 / a.fps)
            out.append((ts, p.read_bytes()))
        return out
    if a.video:
        try:
            import cv2
        except ImportError:
            raise SystemExit("--video 는 opencv 가 필요합니다: pip install opencv-python")
        cap = cv2.VideoCapture(a.video)
        vfps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        step = max(int(round(vfps / a.fps)), 1)
        base = int(time.time() * 1000)
        out, idx = [], 0
        while True:
            ok, fr = cap.read()
            if not ok or idx / vfps > a.max_seconds:
                break
            if idx % step == 0:
                ok2, buf = cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 90])
                if ok2:
                    out.append((base + round(idx / vfps * 1000), buf.tobytes()))
            idx += 1
        cap.release()
        if not out:
            raise SystemExit("영상에서 프레임을 읽지 못했습니다")
        return out
    raise SystemExit("--frames DIR, --video FILE, --demo 중 하나가 필요합니다")


def uniform_sample(frames, n):
    if len(frames) <= n or n < 2:
        return frames[: max(n, 1)] if n < 2 else frames
    idx = sorted({round(i * (len(frames) - 1) / (n - 1)) for i in range(n)})
    return [frames[i] for i in idx]


# --------------------------------------------------------------------------- 프롬프트 / 검증
def ir_note(is_ir: bool) -> str:
    return ("- 이 영상은 야간 적외선(IR) 영상입니다. 색 정보로 판단하지 마세요(인상착의에 색 사용 금지).\n"
            if is_ir else "")


TYPES = ["침입", "배회", "이탈", "쓰러짐"]
CLIP_TYPES = ("배회", "쓰러짐")      # 구간 판정(clip)은 배회·쓰러짐 이벤트만 (12/05)
APPEARANCE_TYPES = ("침입", "이탈")  # 인상착의는 출동 확정된 침입·이탈 이벤트만 (배회·쓰러짐은 clip 결과를 씀)
# entered_at -> started_at 가정(초). 침입 min_ms, 배회 dwell_ms, 쓰러짐 hold_ms 부근의 임시값
DEFAULT_DWELL_SEC = {"침입": 1.0, "배회": 20.0, "이탈": 1.0, "쓰러짐": 2.0}


def clip_pre_sec(dwell_sec: float) -> float:
    """clip 시작 = max(entered_at-10초, started_at-30초) -> started_at 보다 이만큼 앞."""
    return min(dwell_sec + 10.0, 30.0)


CLIP_SCHEMA = """{
  "summary": "한 줄 요약",
  "description": "상황 상세 설명(시간 순서)",
  "action": "대상의 행동 한 문장",
  "is_false_positive": true 또는 false,
  "reasons": ["근거 한 줄", "근거 한 줄"],
  "appearance": "출동이 필요하면 인상착의(옷 종류·소지품·체형만, 얼굴·나이·성별·신원 추정 금지), 아니면 null",
  "dispatch_needed": true 또는 false,
  "confidence": 0~1 숫자,
  "needs_more_frames": true 또는 false,
  "timeline": [{"t_sec": 클립 기준 상대 초(숫자), "note": "해당 시점 장면"}]
}"""

APPEARANCE_SCHEMA = """{
  "targets": [{"event_id": "<event_id>", "appearance": "인상착의(옷 종류·소지품·체형·키만. 얼굴 특징·나이·성별·신원 추정 금지)"}]
}"""

TYPE_GUIDE = {
    "배회": "- 배회: 대상이 ROI 안에서 기준 시간 이상 머무는 동안 무엇을 했는지 action 에 한 문장으로 묘사하세요. "
           "체류 시간은 규칙이 이미 쟀으므로 앉아 있거나 거의 움직이지 않아도 오탐이 아닙니다. "
           "대상이 사람이 아니거나, 도중에 다른 사람으로 바뀌어 한 사람이 머문 것이 아닐 때만 is_false_positive 를 true 로 하세요.",
    "쓰러짐": ("- 쓰러짐: 대상이 실제로 쓰러졌는지 검증하세요. 앉기·허리 숙이기·스스로 눕기처럼 비슷한 자세이면 "
             "is_false_positive 를 true 로 하세요. 넘어졌더라도 곧바로 스스로 일어나면 쓰러짐이 아닙니다. "
             "엔진은 bbox 가로/세로 비율로 판정했으니 비율만으로 믿지 마세요."),
}


def rule_note(rule) -> str:
    """요청의 rule(명세 4.3 "규칙 내용과 기준값") -> 프롬프트 한 줄. 값이 온 키만 쓰고 기본값을 지어내지 않는다."""
    def num(k):
        v = (rule or {}).get(k)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e12 else None
    parts = []
    if num("dwell_ms"):
        parts.append(f"ROI 체류 기준 {num('dwell_ms') / 1000:g}초 이상")
    if num("aspect_ratio_min"):
        parts.append(f"bbox 가로/세로 비율 {num('aspect_ratio_min'):g} 이상")
    if num("hold_ms"):
        parts.append(f"누운 자세 {num('hold_ms') / 1000:g}초 이상 지속")
    return f"- 규칙 기준: {', '.join(parts)}\n" if parts else ""


def build_quick(frames, bbox, is_ir, ev):
    _, jpg = frames[0]
    text = (
        "이 이미지는 무인 현장 카메라의 프레임 1장입니다.\n"
        f"bbox {bbox_1000(bbox)} (0~1000 상대 좌표, [x1,y1,x2,y2]) 영역의 대상이 '사람'인지 판단하세요.\n"
        "- 보이는 장면만 쓰세요. 행동이나 시간 흐름은 추측하지 마세요.\n"
        f"{ir_note(is_ir)}"
        'JSON만 출력하세요:\n{"is_person": true 또는 false, "confidence": 0~1 숫자, "summary": "40자 이내 한 줄 요약"}'
    )
    return [
        {"role": "system", "content": "당신은 무인 영상 관제 보조입니다. 지시한 JSON만 출력합니다."},
        {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": data_url(jpg)}},
            {"type": "text", "text": text},
        ]},
    ]


def build_clip(frames, bbox, is_ir, ev, etype, started_rel=None, schema=None, concise=False,
               track_id=1, frame_bboxes=None, rule=None):
    """구간 판정(clip) 요청. 배회·쓰러짐 이벤트 1건(사람 1명)만. started_rel = 규칙 충족 시각(클립 기준 상대 초).
    ev(event_id)는 프롬프트에 넣지 않는다: 평가용 ID 에 정답이 들어 있으면 판정이 그것을 보게 된다(명세 4.3 입력에도 없다)."""
    if etype not in CLIP_TYPES:
        raise ValueError(f"구간 판정은 {'·'.join(CLIP_TYPES)} 이벤트만 호출합니다 (type={etype})")
    t0 = frames[0][0]
    if started_rel is None:
        started_rel = (frames[min(len(frames) - 1, max(len(frames) // 3, 1))][0] - t0) / 1000
    head = (
        "규칙(ROI RULE)이 아래 이벤트를 판정했습니다. 시간 순서대로 주어진 프레임을 보고 "
        "이 이벤트가 실제 상황인지 확인하세요.\n"
        f"- 이벤트 종류: {etype}\n- 대상 track_id: {track_id}\n"
        f"- 규칙 충족 시각(클립 기준 상대 초): {started_rel:.1f}\n"
        f"{rule_note(rule)}"
        "- 각 프레임 앞의 [t=+N.Ns] 는 클립 시작 후 경과 시간입니다. bbox 는 0~1000 상대 좌표 [x1,y1,x2,y2] 입니다.\n"
        f"{TYPE_GUIDE[etype]}\n"
        f"{ir_note(is_ir)}"
        "- dispatch_needed 는 관제 요원에게 출동을 권고하면 true 입니다. is_false_positive 가 true 이면 false 입니다.\n"
        "- 근거가 부족하면 억지로 판정하지 말고 confidence 를 낮추거나 needs_more_frames 를 true 로 하세요.\n"
        "- 설명은 한국어, 시간 순서대로 쓰세요."
        + ("\n- 모든 문장을 간결하게 쓰세요." if concise else "")
    )
    content = [{"type": "text", "text": head}]
    for i, (ts, jpg) in enumerate(frames):
        fb = frame_bboxes[i] if frame_bboxes is not None else bbox  # None(기본) = 모든 프레임에 같은 bbox (mock 동작)
        shown = f"bbox {bbox_1000(fb)}" if fb is not None else "대상 bbox 없음(이 프레임에서 검출되지 않음)"
        content.append({"type": "text",
                        "text": f"[t=+{(ts - t0) / 1000:.1f}s] 프레임 {i + 1}/{len(frames)}, {shown}"})
        content.append({"type": "image_url", "image_url": {"url": data_url(jpg)}})
    content.append({"type": "text", "text": "JSON만 출력하세요:\n" + (schema or CLIP_SCHEMA)})
    return [
        {"role": "system", "content": "당신은 무인 영상 관제 보조입니다. 지시한 JSON만 출력합니다."},
        {"role": "user", "content": content},
    ]


def build_appearance(frames, bbox, is_ir, dispatch_id, event_ids, etype):
    """인상착의(appearance) 요청. 출동 1건 = 호출 1번, 출동에 묶인 침입·이탈 이벤트마다 대상이 크게 보이는 프레임 몇 장.
    mock 은 같은 프레임을 이벤트마다 넣는다."""
    content = [{"type": "text", "text": (
        "출동이 확정된 이벤트의 대상 인상착의를 알려주세요. 출동 요원이 사람을 찾는 데 쓰입니다.\n"
        f"- dispatch_id: {dispatch_id}, 이벤트 종류: {etype}\n"
        "- 옷 종류·색, 소지품, 체형·키만 쓰세요. 얼굴 특징, 나이·성별 추정, 신원 추정은 쓰지 마세요.\n"
        f"{ir_note(is_ir)}"
        "- bbox 는 0~1000 상대 좌표 [x1,y1,x2,y2] 이며 이벤트마다 대상 1명입니다.\n"
        "- 설명은 한국어로 쓰세요.")}]
    for ev in event_ids:
        content.append({"type": "text", "text": f"## event_id: {ev} (대상 bbox {bbox_1000(bbox)})"})
        for i, (_, jpg) in enumerate(frames):
            content.append({"type": "text", "text": f"프레임 {i + 1}/{len(frames)}"})
            content.append({"type": "image_url", "image_url": {"url": data_url(jpg)}})
    content.append({"type": "text", "text": "JSON만 출력하세요:\n" + APPEARANCE_SCHEMA})
    return [
        {"role": "system", "content": "당신은 무인 영상 관제 보조입니다. 지시한 JSON만 출력합니다."},
        {"role": "user", "content": content},
    ]


def _is_num01(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1


def _is_timeline_item(x):
    """note(문자열)와 시각(t_sec 유한한 숫자, 또는 ts 정수)이 있는 객체."""
    if not isinstance(x, dict) or not isinstance(x.get("note"), str):
        return False
    t = x.get("t_sec")
    return type(x.get("ts")) is int or (isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t * 1000.0))


def validate_quick(j):
    if not isinstance(j, dict):
        return ["객체가 아님"]
    e = []
    if not isinstance(j.get("is_person"), bool):
        e.append("is_person(bool)")
    if not _is_num01(j.get("confidence")):
        e.append("confidence(0~1)")
    if not isinstance(j.get("summary"), str):
        e.append("summary(str)")
    return e


def validate_clip(j):
    if not isinstance(j, dict):
        return ["객체가 아님"]
    e = []
    for k, t in (("summary", str), ("description", str), ("action", str), ("reasons", list),
                 ("is_false_positive", bool), ("dispatch_needed", bool), ("needs_more_frames", bool),
                 ("timeline", list)):
        if not isinstance(j.get(k), t):
            e.append(f"{k}({t.__name__})")
    if isinstance(j.get("reasons"), list) and not all(isinstance(x, str) for x in j["reasons"]):
        e.append("reasons(string[])")  # VLM 입출력 명세 v0.8 4장: reasons 는 string[]
    if not (j.get("appearance") is None or isinstance(j.get("appearance"), str)):
        e.append("appearance(str|null)")
    if not _is_num01(j.get("confidence")):
        e.append("confidence(0~1)")
    if isinstance(j.get("timeline"), list) and not all(_is_timeline_item(x) for x in j["timeline"]):
        e.append("timeline([{t_sec, note}])")  # 항목이 틀리면 응답 조립(contract.timeline_to_ms)이 실패한다
    return e


def validate_appearance(event_ids):
    def v(j):
        if not isinstance(j, dict) or not isinstance(j.get("targets"), list):
            return ["targets(list)"]
        e = []
        got = {t.get("event_id") for t in j["targets"] if isinstance(t, dict)}
        for ev in event_ids:
            if ev not in got:
                e.append(f"targets 에 {ev} 없음")
        for i, t in enumerate(j["targets"]):
            if not isinstance(t, dict) or not isinstance(t.get("appearance"), str):
                e.append(f"targets[{i}].appearance(str)")
        return e
    return v


def postprocess_clip(j, first_ts):
    """명세 후처리: timeline 상대 초 -> epoch ms, is_false_positive 가 true 면 dispatch_needed=false."""
    for item in j.get("timeline", []):
        if isinstance(item, dict) and isinstance(item.get("t_sec"), (int, float)):
            item["ts"] = first_ts + round(item["t_sec"] * 1000)
    if j.get("is_false_positive") is True:
        j["dispatch_needed"] = False
    return j


# --------------------------------------------------------------------------- 호출 / 측정
class VlmError(Exception):
    pass


def call_vlm(cfg, messages, max_tokens, timeout):
    """스트리밍으로 호출해 TTFT(첫 토큰까지)와 총 시간을 잰다."""
    url = cfg["base"].rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if cfg["key"]:
        headers["Authorization"] = f"Bearer {cfg['key']}"
    body = {"model": cfg["model"], "messages": messages, "temperature": 0, "max_tokens": max_tokens,
            "stream": True, "stream_options": {"include_usage": True}}
    if cfg.get("json_mode", True):
        body["response_format"] = {"type": "json_object"}
    t0 = time.perf_counter()
    ttft, parts, usage = None, [], {}
    with requests.post(url, headers=headers, json=body, stream=True, timeout=timeout) as r:
        if r.status_code == 400 and cfg.get("json_mode", True) and "response_format" in r.text:
            cfg["json_mode"] = False  # 이 백엔드는 json_object 미지원 -> 끄고 재시도
            return call_vlm(cfg, messages, max_tokens, timeout)
        if r.status_code != 200:
            raise VlmError(f"HTTP {r.status_code}: {r.text[:300]}")
        r.encoding = "utf-8"
        for raw in r.iter_lines(decode_unicode=True):
            if not raw or not raw.startswith("data:"):
                continue
            data = raw[5:].strip()
            if data == "[DONE]":
                break
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            if ev.get("usage"):
                usage = ev["usage"]
            for ch in ev.get("choices") or []:
                piece = (ch.get("delta") or {}).get("content")
                if piece:
                    if ttft is None:
                        ttft = (time.perf_counter() - t0) * 1000
                    parts.append(piece)
    return {"text": "".join(parts), "ttft_ms": ttft, "total_ms": (time.perf_counter() - t0) * 1000,
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens")}


def run_stage(cfg, stage, messages, max_tokens, validator, a, first_ts=None):
    """1회 판정. 출력이 JSON 규격 위반이면 1회 재시도(명세: VLM 서버가 검증·재시도, 재판단과는 별개)."""
    rec = {"stage": stage, "ok": False, "attempts": 0, "latency_ms": 0.0, "first_call_ms": None,
           "ttft_ms": None, "prompt_tokens": None, "completion_tokens": None,
           "schema_ok_first": None, "error": None, "result": None}
    for attempt in (1, 2):
        rec["attempts"] = attempt
        try:
            r = call_vlm(cfg, messages, max_tokens, a.timeout)
        except Exception as e:  # 네트워크/HTTP/타임아웃
            rec["error"] = f"{type(e).__name__}: {e}"
            return rec
        rec["latency_ms"] += r["total_ms"]
        if attempt == 1:
            rec["first_call_ms"] = r["total_ms"]
        rec["ttft_ms"], rec["prompt_tokens"], rec["completion_tokens"] = (
            r["ttft_ms"], r["prompt_tokens"], r["completion_tokens"])
        parsed = parse_json(r["text"])
        errs = validator(parsed) if parsed is not None else ["JSON 파싱 실패"]
        if attempt == 1:
            rec["schema_ok_first"] = not errs
        if not errs:
            rec["ok"] = True
            if stage == "quick":
                parsed["summary"] = parsed["summary"][:40]
            elif stage == "clip":
                parsed = postprocess_clip(parsed, first_ts)
            rec["result"] = parsed
            return rec
        rec["error"] = "규격 위반: " + ", ".join(errs)
    return rec


def pick_clip_window(frames, a):
    """명세 구간: 시작 = started_at 보다 clip_pre_sec(dwell) 앞, 끝 = started_at + N초.
    mock 은 입력 프레임(영상 앞부분)에서 위 구간 길이만큼 잘라 쓰고, 영상이 짧으면 가능한 만큼만 쓴다.
    반환: (프레임 목록, started_at 의 클립 기준 상대 초)"""
    dwell = a.dwell_sec if a.dwell_sec is not None else DEFAULT_DWELL_SEC[a.type]
    pre = clip_pre_sec(dwell)
    t0 = frames[0][0]
    span = (frames[-1][0] - t0) / 1000
    want = pre + a.clip_wait_sec
    if span > want:  # 영상 끝쪽 want 초만 사용
        t_start = frames[-1][0] - round(want * 1000)
        frames = [f for f in frames if f[0] >= t_start]
        t0 = frames[0][0]
        span = (frames[-1][0] - t0) / 1000
    started_rel = max(0.0, min(pre, span - a.clip_wait_sec)) if span > a.clip_wait_sec else span / 2
    return frames, started_rel


def bench(cfg_q, cfg_c, frames, a):
    """유형별 호출: quick 은 모두, clip 은 배회·쓰러짐만, appearance 는 침입·이탈만(출동 확정 가정)."""
    bbox = parse_bbox(a.bbox)
    ev = "evt-mock-1"
    use_clip = a.type in CLIP_TYPES
    use_app = a.type in APPEARANCE_TYPES and not a.no_appearance
    # quick: 규칙 충족 시점 근처 프레임 1장
    qm = build_quick([frames[len(frames) // 3]], bbox, a.ir, ev)
    do_q = lambda: run_stage(cfg_q, "quick", qm, a.quick_max_tokens, validate_quick, a)
    do_c = do_a = None
    if use_clip:
        win, started_rel = pick_clip_window(frames, a)
        cf = uniform_sample(win, a.clip_frames)
        cm = build_clip(cf, bbox, a.ir, ev, a.type, started_rel=started_rel)
        do_c = lambda: run_stage(cfg_c, "clip", cm, a.clip_max_tokens, validate_clip, a, cf[0][0])
    if use_app:
        af = uniform_sample(frames[len(frames) // 3:] or frames, a.appearance_frames)
        eids = [f"evt-mock-{k + 1}" for k in range(a.dispatch_events)]
        am = build_appearance(af, bbox, a.ir, "dsp-mock-1", eids, a.type)
        do_a = lambda: run_stage(cfg_c, "appearance", am, a.appearance_max_tokens, validate_appearance(eids), a)

    cold = None
    for i in range(a.warmup):
        w = do_q()
        if i == 0:
            cold = w["latency_ms"] if w["ok"] or w["latency_ms"] else None
        if do_c:
            do_c()
        if do_a:
            do_a()

    runs, ovl = [], []
    for i in range(a.repeat):
        run = {"i": i + 1, "type": a.type, "quick": do_q()}
        q = run["quick"]
        if do_c:
            c = run["clip"] = do_c()
            if q["ok"] and c["ok"]:
                # 시뮬레이션 계산: started_at 을 0 으로 두고, 구간 끝(N초) 뒤에 clip 호출. clip 결과가 quick 을 덮어씀
                run["quick_done_ms"] = q["latency_ms"]
                run["clip_from_started_ms"] = a.clip_wait_sec * 1000 + c["latency_ms"]
                run["gap_ms"] = run["clip_from_started_ms"] - run["quick_done_ms"]
        if do_a:
            run["appearance"] = do_a()  # 출동 확정 시각 기준 지연 = 호출 시간
        runs.append(run)

    if a.overlap_quick > 0 and do_c:
        for _ in range(a.repeat):
            done, holder = threading.Event(), {}

            def worker():
                holder["clip"] = do_c()
                done.set()

            th = threading.Thread(target=worker)
            th.start()
            time.sleep(a.overlap_offset)
            for _k in range(a.overlap_quick):
                s = not done.is_set()
                rq = do_q()
                rq["overlapped"] = s  # 시작 시점에 clip 이 처리 중이었으면 겹침 (대기로 늦게 끝난 호출도 포함)
                ovl.append(rq)
            th.join()
    return {"cold_start_ms": cold, "runs": runs, "overlap_quick": ovl}


def summarize(res, a):
    stages = [s for s in ("quick", "clip", "appearance") if res["runs"] and s in res["runs"][0]]

    def col(f):
        return [v for v in (f(r) for r in res["runs"]) if v is not None]

    ok = lambda s: (lambda r: r[s]["latency_ms"] if s in r and r[s]["ok"] else None)
    rows = {"quick 지연 (재시도 포함)": col(ok("quick")),
            "quick TTFT": col(lambda r: r["quick"]["ttft_ms"] if r["quick"]["ok"] else None)}
    if "clip" in stages:
        rows.update({
            "clip 호출 지연 (재시도 포함)": col(ok("clip")),
            "clip TTFT": col(lambda r: r["clip"]["ttft_ms"] if r["clip"]["ok"] else None),
            f"clip 시작점 기준 (N={a.clip_wait_sec:g}s + 호출)": col(lambda r: r.get("clip_from_started_ms")),
            "두 판정 결과 도착 간격 (clip-quick)": col(lambda r: r.get("gap_ms")),
        })
    if "appearance" in stages:
        rows["appearance 지연 (출동 확정 기준)"] = col(ok("appearance"))
    ov = [r["latency_ms"] for r in res["overlap_quick"] if r.get("overlapped") and r["ok"]]
    if ov:
        rows["quick 지연 (clip 처리 중 겹침)"] = ov
    stats = {k: {"n": len(v), "min": min(v), "p50": pct(v, 50), "p95": pct(v, 95), "max": max(v)}
             for k, v in rows.items() if v}
    n_total = len(res["runs"])
    fail = {s: sum(1 for r in res["runs"] if not r[s]["ok"]) for s in stages}
    first_ok = {s: [r[s]["schema_ok_first"] for r in res["runs"] if r[s]["schema_ok_first"] is not None]
                for s in stages}
    last = res["runs"][-1] if res["runs"] else None
    toks = {s: {"prompt_tokens": last[s]["prompt_tokens"], "completion_tokens": last[s]["completion_tokens"]}
            for s in stages} if last else {}
    # 명세 필드 점검: is_false_positive=true 인데 dispatch_needed=true 인 응답은 후처리로 false 가 됨
    return {"stats_ms": stats, "n_runs": n_total, "failures": fail,
            "schema_ok_first_try": {s: (sum(v) / len(v) if v else None) for s, v in first_ok.items()},
            "tokens_last_run": toks, "cold_start_ms": res["cold_start_ms"], "type": a.type}


def print_report(name, cfg, summ, a):
    print(f"\n=== [{name}] model={cfg['model']} type={summ['type']} ===")
    if summ["cold_start_ms"] is not None:
        print(f"첫 호출(콜드 스타트 포함, 통계 제외): {summ['cold_start_ms']:.0f} ms")
    print(f"{'지표':<40}{'n':>3}{'min':>9}{'p50':>9}{'p95':>9}{'max':>9}  (ms)")
    for k, s in summ["stats_ms"].items():
        print(f"{k:<40}{s['n']:>3}{s['min']:>9.0f}{s['p50']:>9.0f}{s['p95']:>9.0f}{s['max']:>9.0f}")
    print("실패(오류·규격 위반): " + ", ".join(f"{s} {n}/{summ['n_runs']}" for s, n in summ["failures"].items()))
    for s, v in summ["schema_ok_first_try"].items():
        if v is not None:
            print(f"JSON 규격 준수율(1회차) {s}: {v * 100:.0f}%")
    for s, t in summ["tokens_last_run"].items():
        print(f"토큰(마지막 실행) {s}: 입력 {t['prompt_tokens']}, 출력 {t['completion_tokens']}")
    if summ["n_runs"] < 20:
        print(f"* n={summ['n_runs']} 이라 p95 는 사실상 최댓값에 가깝습니다. 반복 횟수를 늘려 보세요.")


def make_cfg(name, a, host=None):
    if name == "ollama":
        return {"name": "ollama", "base": ollama_base(host or a.ollama_host) + "/v1", "key": None, "model": a.model}
    if name == "api":
        key, base = os.environ.get("QWEN_API_KEY"), os.environ.get("QWEN_API_BASE")
        model = a.api_model or os.environ.get("QWEN_API_MODEL")
        miss = [n for n, v in (("QWEN_API_KEY", key), ("QWEN_API_BASE", base), ("QWEN_API_MODEL/--api-model", model)) if not v]
        if miss:
            raise SystemExit("외부 API 설정이 없습니다: " + ", ".join(miss))
        return {"name": "api", "base": base, "key": key, "model": model}
    raise SystemExit(f"알 수 없는 백엔드: {name} (ollama, api)")


def cmd_run(a):
    names = [x.strip() for x in a.backend.split(",") if x.strip()]
    raw = load_frames(a)
    frames = [(ts, prep_image(b, a.max_side)) for ts, b in raw]
    print(f"프레임 {len(frames)}장 로드 (clip 입력 최대 {a.clip_frames}장, 긴 변 {a.max_side or '원본'}px), "
          f"type={a.type}, IR={a.ir}, bbox={a.bbox}")
    if "api" in names:
        print("! 외부 API 로 이미지가 전송됩니다. 공개 데이터셋 프레임만 사용하세요 (실습실 cam2 영상은 방침 확인 후).")
    out = {"created": datetime.now().isoformat(timespec="seconds"), "prompt_version": PROMPT_VERSION, "spec": "12/09",
           "config": {k: v for k, v in vars(a).items() if k not in ("func",)}, "backends": {}}
    for n in names:
        cfg = make_cfg(n, a)
        cfg_q, cfg_c = cfg, cfg
        if n == "ollama" and (a.quick_host or a.clip_host):
            cfg_q = make_cfg(n, a, a.quick_host or a.ollama_host)
            cfg_c = make_cfg(n, a, a.clip_host or a.ollama_host)
            print(f"\n[{n}] 서버 분리: quick -> {cfg_q['base']} / clip -> {cfg_c['base']}  (warmup {a.warmup}, repeat {a.repeat}) 측정 중...")
        else:
            print(f"\n[{n}] {cfg['base']}  (warmup {a.warmup}, repeat {a.repeat}) 측정 중...")
        res = bench(cfg_q, cfg_c, frames, a)
        summ = summarize(res, a)
        print_report(n, cfg, summ, a)
        out["backends"][n] = {"model": cfg["model"], "summary": summ, "runs": res["runs"],
                              "overlap_quick": res["overlap_quick"]}
    path = a.out or f"vlm_results_{datetime.now():%Y%m%d_%H%M%S}.json"
    Path(path).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {path}")
    print("* 'clip 시작점 기준' 과 '도착 간격' 은 started_at=0, 구간 끝 N초 뒤 clip 호출로 가정한 계산값입니다 (실제 대기 없음). appearance 는 출동 확정 시각 기준 호출 시간입니다.")
    return 0


# --------------------------------------------------------------------------- setup
INSTALL_HELP = """Ollama CLI 가 PATH 에 없습니다. 아래 중 환경에 맞게 설치한 뒤 다시 실행하세요.
  Windows : https://ollama.com/download 에서 설치 프로그램 실행
  macOS   : https://ollama.com/download
  Linux   : curl -fsSL https://ollama.com/install.sh | sh
설치 후 새 터미널을 열어 'ollama --version' 으로 확인합니다."""


def cmd_setup(a):
    exe = shutil.which("ollama")
    if not exe:
        print(INSTALL_HELP)
        return 1
    p = subprocess.run([exe, "--version"], capture_output=True, text=True)
    vers = [tuple(int(x) for x in m.groups()) for m in re.finditer(r"(\d+)\.(\d+)\.(\d+)", p.stdout + p.stderr)]
    print(f"ollama: {exe}  버전 {', '.join('.'.join(map(str, v)) for v in vers) or '확인 불가'}")
    if vers and min(vers) < MIN_OLLAMA:
        print(f"! Qwen3-VL 은 Ollama {'.'.join(map(str, MIN_OLLAMA))} 이상이 필요합니다. 클라이언트/서버 모두 업데이트하세요.")
        return 1
    base = ollama_base(a.ollama_host)
    print(f"대상 서버: {base}  (OLLAMA_HOST 로 원격 GPU 서버 지정 가능)")
    try:
        requests.get(base + "/api/tags", timeout=5).raise_for_status()
    except Exception as e:
        print(f"! Ollama 서버에 연결할 수 없습니다 ({type(e).__name__}). 서버 실행·방화벽·VPN 을 확인하세요.")
        return 1
    env = dict(os.environ, OLLAMA_HOST=base)
    print(f"모델 받기: ollama pull {a.model}  (서버 쪽에 저장됩니다)")
    if subprocess.run([exe, "pull", a.model], env=env).returncode != 0:
        print("! pull 실패. 태그 이름을 확인하세요: https://ollama.com/library/qwen3-vl/tags")
        return 1
    tags = requests.get(base + "/api/tags", timeout=10).json().get("models", [])
    names = [m.get("name") for m in tags]
    print("서버의 모델 목록:", ", ".join(names))
    if not any(n == a.model or (n or "").startswith(a.model + ":") for n in names):
        print(f"! 목록에 {a.model} 이 보이지 않습니다.")
        return 1
    print("준비 완료. 다음: python -m vlm.core run --demo --repeat 3")
    return 0


def main():
    ap = argparse.ArgumentParser(description="AIVIS VLM 즉시/구간 판정 지연 측정 mock",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="Ollama CLI 확인 + 모델 pull")
    s.add_argument("--model", default=DEFAULT_MODEL)
    s.add_argument("--ollama-host", default=None, help="예: http://192.168.0.10:11434 (기본: OLLAMA_HOST 또는 로컬)")
    s.set_defaults(func=cmd_setup)

    r = sub.add_parser("run", help="즉시/구간 판정 지연 측정")
    r.add_argument("--backend", default="ollama", help="ollama, api 또는 ollama,api")
    r.add_argument("--model", default=DEFAULT_MODEL, help="Ollama 모델 태그")
    r.add_argument("--api-model", default=None, help="외부 API 모델명 (또는 QWEN_API_MODEL)")
    r.add_argument("--ollama-host", default=None)
    r.add_argument("--quick-host", default=None, help="즉시판정 전용 Ollama 주소 (예: 127.0.0.1:11435). 서버 분리 측정용")
    r.add_argument("--clip-host", default=None, help="구간판정 전용 Ollama 주소 (예: 127.0.0.1:11437). 서버 분리 측정용")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--frames", help="프레임 이미지 폴더 (파일명이 epoch ms 숫자면 그 값을 ts 로 사용)")
    g.add_argument("--video", help="영상 파일 (opencv 필요)")
    g.add_argument("--demo", action="store_true", help="합성 프레임 (배관 점검용, 정확도 의미 없음)")
    r.add_argument("--fps", type=float, default=2.0, help="프레임 간격 가정/샘플링 fps")
    r.add_argument("--max-seconds", type=float, default=10.0, help="--video 에서 읽을 최대 길이(초)")
    r.add_argument("--clip-frames", type=int, default=8, help="구간 판정에 넣을 프레임 수")
    r.add_argument("--max-side", type=int, default=640, help="이미지 긴 변 px (0=원본)")
    r.add_argument("--bbox", default="0.1,0.2,0.3,0.9", help="정규화 bbox x1,y1,x2,y2 (고정, 대상 1명)")
    r.add_argument("--type", default="침입", choices=TYPES,
                   help="이벤트 종류. 배회·쓰러짐=quick+clip, 침입·이탈=quick+appearance(출동 확정 가정)")
    r.add_argument("--ir", action="store_true", help="야간 IR 영상으로 표기 (is_ir=true)")
    r.add_argument("--repeat", type=int, default=5)
    r.add_argument("--warmup", type=int, default=1)
    r.add_argument("--clip-wait-sec", type=float, default=3.0, help="구간 끝 대기 N초 (명세 기본 3)")
    r.add_argument("--dwell-sec", type=float, default=None,
                   help="entered_at~started_at(초). clip 시작 = started_at - min(dwell+10, 30). 기본: 유형별 임시값")
    r.add_argument("--appearance-frames", type=int, default=3, help="appearance 호출에 이벤트당 넣을 프레임 수")
    r.add_argument("--dispatch-events", type=int, default=1, help="출동 1건에 묶인 이벤트 수 (appearance 1회 호출에 포함)")
    r.add_argument("--no-appearance", action="store_true", help="침입·이탈에서 appearance 단계 생략")
    r.add_argument("--appearance-max-tokens", type=int, default=300)
    r.add_argument("--overlap-quick", type=int, default=0, help="clip 처리 중 겹쳐 보낼 quick 호출 수 (0=끔)")
    r.add_argument("--overlap-offset", type=float, default=0.3, help="clip 시작 후 첫 quick 까지(초)")
    r.add_argument("--quick-max-tokens", type=int, default=120)
    r.add_argument("--clip-max-tokens", type=int, default=900)
    r.add_argument("--timeout", type=float, default=180.0)
    r.add_argument("--out", default=None, help="결과 JSON 경로")
    r.set_defaults(func=cmd_run)

    a = ap.parse_args()
    sys.exit(a.func(a))


if __name__ == "__main__":
    main()
