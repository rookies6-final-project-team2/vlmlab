"""vlm/server.py 테스트. 서버는 이 PC 의 빈 포트에 띄우고, 모델 호출과 녹화본 요청만 가짜로 바꾼다."""
import base64
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import requests

from vlm import core, dataset, server
from tests.fixtures import appearance_req, clip_req, quick_req
from tests.test_judge import CLIP_OK, QUICK_OK, vlm_out

JPG = b"\xff\xd8\xff"
ARGS = ["--port", "0", "--path", "/vlm/judge", "--vlm-base", "http://x/v1", "--model", "m",
        "--timeout", "5", "--quick-max-tokens", "10", "--clip-max-tokens", "10", "--max-side", "0",
        "--clip-frames", "8", "--bbox-tol-ms", "500"]


class Running(unittest.TestCase):
    extra = ["--image-format", "base64", "--playback", "http://rec:9996", "--max-body-mb", "1"]

    def setUp(self):
        self.srv = server.build_server(server.parse_args(ARGS + self.extra))
        self.srv.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/vlm/judge"

    def post(self, body):
        data = body if isinstance(body, (bytes, str)) else json.dumps(body)
        r = requests.post(self.url, data=data, timeout=10)
        return r.status_code, r.json()


def quick_with_image(image=None):
    r = quick_req()
    r["frames"][0]["image"] = base64.b64encode(JPG).decode() if image is None else image
    return r


class Http(Running):
    def test_quick_ok(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(QUICK_OK)):
            st, body = self.post(quick_with_image())
        self.assertEqual((st, body["stage"], body["is_person"]), (200, "quick", True))

    def test_bad_json_and_bad_image_are_400(self):
        for payload in (b"{", quick_with_image("!!")):
            st, body = self.post(payload)
            self.assertEqual((st, body["error"]["code"]), (400, "INVALID_PARAMETER"))

    def test_appearance_refused(self):
        st, body = self.post(appearance_req())
        self.assertEqual((st, body["error"]["code"]), (400, "INVALID_PARAMETER"))

    def test_too_large_is_413(self):
        st, body = self.post(b" " * (1024 * 1024 + 1))
        self.assertEqual((st, body["error"]["code"]), (413, "PAYLOAD_TOO_LARGE"))

    def test_unknown_path_is_404(self):
        self.assertEqual(requests.post(self.url + "x", data="{}", timeout=10).status_code, 404)

    def test_clip_ok(self):
        req = clip_req()
        frames = [(0.0, JPG), (1.0, JPG), (2.0, JPG)]
        with mock.patch.object(server, "fetch_recording", return_value=b"mp4") as fetch, \
                mock.patch.object(dataset, "read_frames", return_value=frames), \
                mock.patch.object(server, "nearest_bbox", return_value=[0.1, 0.2, 0.3, 0.9]), \
                mock.patch.object(core, "call_vlm", return_value=vlm_out(CLIP_OK)):
            st, body = self.post(req)
        self.assertEqual((st, body["stage"]), (200, "clip"))
        self.assertEqual(fetch.call_args.args[1:3], (req["camera_id"], req["clip"]["start_ts"]))
        self.assertEqual(body["timeline"][0]["ts"], req["clip"]["start_ts"] + 2000)

    def test_recording_failure_is_503(self):
        with mock.patch.object(server, "fetch_recording", side_effect=server.SourceError("녹화본 요청 실패")):
            st, body = self.post(clip_req())
        self.assertEqual((st, body["error"]["code"]), (503, "MODEL_UNAVAILABLE"))


class PathImages(Running):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "root"
        root.mkdir()
        (root / "a.jpg").write_bytes(JPG)
        (Path(tmp.name) / "secret.jpg").write_bytes(JPG)
        self.extra = ["--image-format", "path", "--image-root", str(root)]
        super().setUp()

    def test_inside_root_ok_outside_refused(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(QUICK_OK)):
            self.assertEqual(self.post(quick_with_image("a.jpg"))[0], 200)
            self.assertEqual(self.post(quick_with_image("../secret.jpg"))[0], 400)


class BadInputs(unittest.TestCase):
    """500 이 나던 입력. 모델·녹화 서버 없이 handle() 만 부른다."""

    CTX = {"cfg": {"base": "x", "key": None, "model": "m"}, "timeout": 1, "quick_max_tokens": 1, "clip_max_tokens": 1,
           "load_image": server.make_load_image("base64", None, 640), "frame_source": None}

    def status(self, req):
        return server.handle(json.dumps(req).encode(), self.CTX)[0]

    def test_unhashable_stage_and_type(self):
        for key in ("stage", "type"):
            for bad in ([], {}):
                self.assertEqual(self.status(dict(quick_req(), **{key: bad})), 400, (key, bad))

    def test_too_deep_body(self):
        self.assertEqual(server.handle(b"[" * 100000, self.CTX)[0], 400)

    def test_path_with_null_character(self):
        load = server.make_load_image("path", Path(".").resolve(), 640)
        with self.assertRaises(server.BadRequest):
            load({"image": "a\x00b"})

    def test_start_ts_out_of_range(self):
        with self.assertRaises(server.BadRequest):
            server.fetch_recording("http://x", "cam1", -10 ** 30, 1.0, None, 1)

    def test_timeline_overflow_is_invalid_output(self):
        out = {"summary": "s", "description": "d", "action": "a", "is_false_positive": False, "reasons": [],
               "appearance": None, "dispatch_needed": True, "confidence": 0.5, "needs_more_frames": False,
               "timeline": [{"t_sec": 1e308, "note": "n"}]}
        self.assertTrue(core.validate_clip(out))


class EnvArgs(unittest.TestCase):
    ENV = {"VLM_PORT": "8000", "VLM_PATH": "/vlm/judge", "VLM_BASE_URL": "http://vllm:8000/v1", "VLM_MODEL": "m",
           "VLM_IMAGE_FORMAT": "base64", "VLM_TIMEOUT_SEC": "30", "VLM_QUICK_MAX_TOKENS": "120",
           "VLM_CLIP_MAX_TOKENS": "900", "VLM_MAX_SIDE": "640", "VLM_CLIP_FRAMES": "8", "VLM_BBOX_TOL_MS": "500"}

    def parse(self, env, argv=()):
        with mock.patch.dict("os.environ", env, clear=True):
            return server.parse_args(list(argv))

    def rejects(self, env):
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            self.parse(env)

    def test_env_only_with_types(self):
        a = self.parse(self.ENV)
        self.assertEqual((a.port, a.timeout, a.max_side, a.host), (8000, 30.0, 640, "127.0.0.1"))
        self.assertIsNone(a.playback)

    def test_argument_wins_over_env(self):
        self.assertEqual(self.parse(self.ENV, ["--port", "9000"]).port, 9000)

    def test_missing_or_empty_required_value(self):
        self.rejects({k: v for k, v in self.ENV.items() if k != "VLM_TIMEOUT_SEC"})
        self.rejects(dict(self.ENV, VLM_TIMEOUT_SEC=""))

    def test_bad_values(self):
        self.rejects(dict(self.ENV, VLM_IMAGE_FORMAT="png"))
        self.rejects(dict(self.ENV, VLM_PORT="abc"))


class Bbox(unittest.TestCase):
    def test_nearest_within_tolerance(self):
        frames = [{"ts": 1000, "objects": [{"track_id": 1, "bbox": [0, 0, 0.1, 0.1]}]},
                  {"ts": 2000, "objects": [{"track_id": 1, "bbox": [0, 0, 0.2, 0.2]}]}]
        self.assertEqual(server.nearest_bbox(frames, 1, 1900, 500), [0, 0, 0.2, 0.2])
        self.assertIsNone(server.nearest_bbox(frames, 1, 4000, 500))
        self.assertIsNone(server.nearest_bbox(frames, 9, 1000, 500))


if __name__ == "__main__":
    unittest.main()
