"""vlm/server.py - 연동용 VLM HTTP 서버 뼈대 (backend -> VLM, 명세 4장). `python -m vlm.server --help`

요청 1번에 판정 JSON 1번(동기). 검증·응답·오류는 vlm/contract.py, 호출은 vlm/judge.py 를 그대로 쓴다.
quick·clip 만 된다. appearance 는 형식·개인정보 범위가 명세에서 [미정]이라 400 으로 거절한다.

명세에서 [미정]이거나 임시인 값은 기본값을 두지 않고 실행할 때 넘긴다:
  --path (명세의 POST /vlm/judge 는 예시), --image-format (base64|path), --timeout, --quick-max-tokens,
  --clip-max-tokens, --max-side, --clip-frames, --bbox-tol-ms, --max-body-mb(없으면 413 검사 안 함)
컨테이너에서 쓰도록 같은 값을 환경 변수로도 받는다(아래 ENV). 명령줄 인자가 환경 변수보다 앞선다.
clip 프레임은 MediaMTX Playback API(/get)에서 받는다(명세 5장, stream_path = camera_id).
읽기 계정은 환경 변수 MTX_READ_USER, MTX_READ_PASS 로 받고 코드·로그에 남기지 않는다.

아직 하지 않는 것: 시간축 보정값(명세에 필드 이름 미정), 녹화 구간이 비었을 때의 처리, 동시 요청 제한, 인증.
받은 구간의 첫 프레임을 clip.start_ts 로 본다(가정).
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

from vlm import contract, core, dataset, judge

CAMERA_ID = re.compile(r"[a-z0-9-]+")  # 영상 스트림 명세의 camera_id 형식
DECODE_FPS = 5.0  # 녹화본을 이 간격으로 풀고 그중 --clip-frames 장을 균등하게 고른다(내부 값)


class BadRequest(Exception):
    """요청 내용 문제 -> 400."""


class SourceError(Exception):
    """녹화본을 받지 못함 -> 503."""


def make_load_image(image_format: str, image_root: Path | None, max_side: int):
    def load(frame: dict) -> bytes:
        value = frame["image"]
        if image_format == "base64":
            try:
                raw = base64.b64decode(value, validate=True)
            except (binascii.Error, ValueError):
                raise BadRequest("frames[0].image 가 base64 가 아님") from None
        else:
            try:
                path = (image_root / value).resolve()
                if not path.is_relative_to(image_root) or not path.is_file():  # root 밖의 파일은 읽지 않는다
                    raise BadRequest("frames[0].image 경로를 읽을 수 없음")
                raw = path.read_bytes()
            except (OSError, ValueError):  # 널 문자 등 경로로 쓸 수 없는 값
                raise BadRequest("frames[0].image 경로를 읽을 수 없음") from None
        if not raw:
            raise BadRequest("frames[0].image 가 비어 있음")
        try:
            return core.prep_image(raw, max_side)
        except Exception:  # 깨진 파일, 지나치게 큰 이미지(DecompressionBombError) 등
            raise BadRequest("frames[0].image 를 이미지로 읽을 수 없음") from None
    return load


def nearest_bbox(frames: list, track_id: int, ts_ms: int, tol_ms: int):
    """요청 frames[] 에서 ts_ms 에 가장 가까운 대상 bbox. tol_ms 를 넘으면 None."""
    best = None
    for f in frames:
        box = contract.target_bbox(f, track_id)
        gap = abs(f["ts"] - ts_ms)
        if box is not None and gap <= tol_ms and (best is None or gap < best[0]):
            best = (gap, box)
    return None if best is None else best[1]


def fetch_recording(base: str, camera_id: str, start_ms: int, duration_sec: float, auth, timeout: float) -> bytes:
    try:
        start = datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc).isoformat(timespec="milliseconds")
    except (OverflowError, OSError, ValueError):
        raise BadRequest("clip.start_ts 가 시각으로 바꿀 수 없는 값") from None
    try:
        r = requests.get(base.rstrip("/") + "/get", auth=auth, timeout=timeout,
                         params={"path": camera_id, "start": start, "duration": f"{duration_sec:.3f}", "format": "mp4"})
    except requests.RequestException as e:
        raise SourceError(f"녹화본 요청 실패: {type(e).__name__}") from None
    if r.status_code != 200 or not r.content:
        raise SourceError(f"녹화본 요청 실패: HTTP {r.status_code}")
    return r.content


def make_frame_source(playback: str, *, auth, timeout: float, max_side: int, clip_frames: int, tol_ms: int):
    def source(req: dict) -> list:
        camera, clip = req["camera_id"], req["clip"]
        if not CAMERA_ID.fullmatch(camera):
            raise BadRequest("camera_id 형식이 아님")
        start_ms, duration = clip["start_ts"], (clip["end_ts"] - clip["start_ts"]) / 1000.0
        video = fetch_recording(playback, camera, start_ms, duration, auth, timeout)
        with tempfile.TemporaryDirectory() as tmp:  # 영상은 처리 뒤 바로 지운다
            path = Path(tmp) / "clip.mp4"
            path.write_bytes(video)
            try:
                got = dataset.read_frames(path, 0.0, duration, DECODE_FPS, max_side)
            except Exception as e:
                raise SourceError(f"녹화본을 읽지 못함: {type(e).__name__}") from None
        out = []
        for t, jpg in core.uniform_sample(got, clip_frames):
            ts = start_ms + round(t * 1000)
            out.append((ts, jpg, nearest_bbox(req["frames"], req["track_id"], ts, tol_ms)))
        return out
    return source


def handle(body: bytes, ctx: dict) -> tuple[int, dict]:
    """요청 본문 -> (HTTP 상태, 응답 본문)."""
    try:
        req = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):  # RecursionError: 지나치게 깊은 중첩
        return contract.error_body("INVALID_PARAMETER", "본문이 JSON 이 아님")
    if isinstance(req, dict) and req.get("stage") == "appearance":
        return contract.error_body("INVALID_PARAMETER", "appearance 는 아직 지원하지 않음(형식 미정)")
    try:
        return judge.judge(req, ctx["cfg"], load_image=ctx["load_image"], frame_source=ctx["frame_source"],
                           timeout=ctx["timeout"], quick_max_tokens=ctx["quick_max_tokens"],
                           clip_max_tokens=ctx["clip_max_tokens"])
    except BadRequest as e:
        return contract.error_body("INVALID_PARAMETER", str(e))
    except SourceError as e:
        return contract.error_body("MODEL_UNAVAILABLE", str(e))


def make_handler(ctx: dict, path: str, max_body: int | None):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, obj: dict) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _discard(self, length: int) -> None:
            """본문을 읽어 버린다. 읽지 않고 끊으면 보낸 쪽이 응답 대신 연결 오류를 받는다."""
            while length > 0:
                chunk = self.rfile.read(min(length, 65536))
                if not chunk:
                    break
                length -= len(chunk)

        def do_POST(self):
            if self.path != path:
                length = self.headers.get("Content-Length", "")
                self._discard(int(length) if length.isdigit() else 0)
                return self._send(404, {"error": {"code": "NOT_FOUND", "message": "없는 경로"}})
            try:
                length = int(self.headers.get("Content-Length", ""))
                if length < 0:
                    raise ValueError
            except ValueError:
                return self._send(*contract.error_body("INVALID_PARAMETER", "Content-Length 필요"))
            if max_body is not None and length > max_body:
                self._discard(length)
                return self._send(*contract.error_body("PAYLOAD_TOO_LARGE", "요청 크기 초과"))
            try:
                status, obj = handle(self.rfile.read(length), ctx)
            except Exception as e:  # 예상 못 한 오류. 내용은 서버 로그에만 남긴다
                print(f"[server] {type(e).__name__}: {e}", file=sys.stderr)
                status, obj = 500, {"error": {"code": "INTERNAL", "message": "서버 내부 오류"}}
            self._send(status, obj)

    return Handler


# 인자 -> 환경 변수. 명령줄 인자가 있으면 그것을 쓰고, 없으면 환경 변수를 읽는다(빈 값은 없는 것으로 본다)
ENV = {"--host": "VLM_HOST", "--port": "VLM_PORT", "--path": "VLM_PATH", "--vlm-base": "VLM_BASE_URL",
       "--model": "VLM_MODEL", "--image-format": "VLM_IMAGE_FORMAT", "--image-root": "VLM_IMAGE_ROOT",
       "--playback": "VLM_PLAYBACK_URL", "--timeout": "VLM_TIMEOUT_SEC",
       "--quick-max-tokens": "VLM_QUICK_MAX_TOKENS", "--clip-max-tokens": "VLM_CLIP_MAX_TOKENS",
       "--max-side": "VLM_MAX_SIDE", "--clip-frames": "VLM_CLIP_FRAMES", "--bbox-tol-ms": "VLM_BBOX_TOL_MS",
       "--max-body-mb": "VLM_MAX_BODY_MB"}
IMAGE_FORMATS = ("base64", "path")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="연동용 VLM HTTP 서버(quick·clip). 인자 대신 환경 변수로도 받는다")

    def add(flag, *, required=False, default=None, help="", **kw):
        value = os.environ.get(ENV[flag]) or default  # 문자열 기본값에도 argparse 가 type 을 적용한다
        p.add_argument(flag, default=value, required=required and value is None,
                       help=f"{help} [{ENV[flag]}]".strip(), **kw)

    add("--host", default="127.0.0.1", help="기본은 이 PC 에서만 접속. 컨테이너에서는 0.0.0.0")
    add("--port", type=int, required=True)
    add("--path", required=True, help="예: /vlm/judge (명세의 예시, 확정 아님)")
    add("--vlm-base", required=True, help="OpenAI 호환 주소, 예: http://127.0.0.1:8000/v1")
    add("--model", required=True)
    add("--image-format", required=True, help="base64 또는 path")
    add("--image-root", type=Path, help="path 일 때 이미지가 있는 폴더")
    add("--playback", help="MediaMTX Playback 주소, 예: http://mediamtx:9996 (없으면 clip 거절)")
    add("--timeout", type=float, required=True)
    add("--quick-max-tokens", type=int, required=True)
    add("--clip-max-tokens", type=int, required=True)
    add("--max-side", type=int, required=True, help="이미지 긴 변(지금까지 측정은 640)")
    add("--clip-frames", type=int, required=True, help="clip 에 보낼 장 수(지금까지 측정은 8)")
    add("--bbox-tol-ms", type=int, required=True, help="프레임과 bbox 시각 차이 허용값")
    add("--max-body-mb", type=float)
    a = p.parse_args(argv)
    if a.image_format not in IMAGE_FORMATS:  # choices 는 환경 변수에서 온 기본값을 검사하지 않는다
        p.error("--image-format 은 base64 또는 path")
    if a.image_format == "path" and not (a.image_root and a.image_root.is_dir()):
        p.error("--image-format path 에는 있는 폴더를 --image-root 로 넘긴다")
    return a


def build_server(a) -> ThreadingHTTPServer:
    frame_source = None
    if a.playback:
        user, password = os.environ.get("MTX_READ_USER"), os.environ.get("MTX_READ_PASS")
        frame_source = make_frame_source(a.playback, auth=(user, password) if user else None, timeout=a.timeout,
                                         max_side=a.max_side, clip_frames=a.clip_frames, tol_ms=a.bbox_tol_ms)
    else:
        def frame_source(req):
            raise SourceError("녹화본 주소(--playback)가 설정되지 않음")
    ctx = {"cfg": {"base": a.vlm_base, "key": os.environ.get("VLM_API_KEY"), "model": a.model},
           "load_image": make_load_image(a.image_format, a.image_root and a.image_root.resolve(), a.max_side),
           "frame_source": frame_source, "timeout": a.timeout,
           "quick_max_tokens": a.quick_max_tokens, "clip_max_tokens": a.clip_max_tokens}
    max_body = None if a.max_body_mb is None else int(a.max_body_mb * 1024 * 1024)
    return ThreadingHTTPServer((a.host, a.port), make_handler(ctx, a.path, max_body))


def main(argv=None) -> None:
    a = parse_args(argv)
    srv = build_server(a)
    print(f"VLM 서버: http://{a.host}:{srv.server_address[1]}{a.path} -> {a.vlm_base} ({a.model})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
