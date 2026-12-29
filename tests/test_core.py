"""vlm/core.py 의 공통 부분(파싱·검증·후처리·프롬프트·호출) 단위 테스트. 네트워크·모델 없음.
측정 CLI 부분(bench, summarize, cmd_*)은 다루지 않는다."""
import base64
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from vlm import core

JPG = b"\xff\xd8\xff\xe0"
PNG = b"\x89PNG\r\n"
CLIP_OK = {"summary": "s", "description": "d", "action": "a", "is_false_positive": False, "reasons": ["r"],
           "appearance": None, "dispatch_needed": True, "confidence": 0.8, "needs_more_frames": False,
           "timeline": [{"t_sec": 1.0, "note": "n"}]}


class Parsing(unittest.TestCase):
    def test_parse_json_variants(self):
        self.assertEqual(core.parse_json('{"a": 1}'), {"a": 1})
        self.assertEqual(core.parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(core.parse_json('설명 {"a": 1} 끝'), {"a": 1})

    def test_parse_json_failures(self):
        for bad in ("", None, "json 아님", "{깨진"):
            self.assertIsNone(core.parse_json(bad), bad)

    def test_bbox_1000_rounds(self):
        self.assertEqual(core.bbox_1000([0.4123, 0.3011, 0.4987, 0.882]), [412, 301, 499, 882])

    def test_parse_bbox(self):
        self.assertEqual(core.parse_bbox("0.1,0.2,0.3,0.9"), [0.1, 0.2, 0.3, 0.9])
        for bad in ("0.3,0.2,0.1,0.9", "0.1,0.2,0.3,1.2", "0.1,0.2,0.3"):
            with self.assertRaises(SystemExit, msg=bad):
                core.parse_bbox(bad)

    def test_image_helpers(self):
        self.assertEqual(core.mime_of(PNG), "image/png")
        self.assertEqual(core.mime_of(JPG), "image/jpeg")
        url = core.data_url(JPG)
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        self.assertEqual(base64.b64decode(url.split(",", 1)[1]), JPG)
        self.assertEqual(core.prep_image(JPG, 0), JPG)  # max_side<=0 이면 원본


class Numbers(unittest.TestCase):
    def test_pct(self):
        self.assertIsNone(core.pct([], 50))
        self.assertIsNone(core.pct([None], 50))
        self.assertEqual(core.pct([5], 95), 5)
        self.assertEqual(core.pct([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(core.pct([4, None, 1, 3, 2], 0), 1)
        self.assertEqual(core.pct([1, 2, 3, 4], 100), 4)

    def test_uniform_sample(self):
        fr = list(range(10))
        self.assertEqual(core.uniform_sample(fr, 3), [0, 4, 9])
        self.assertEqual(core.uniform_sample(fr, 10), fr)
        self.assertEqual(core.uniform_sample(fr, 20), fr)       # 프레임이 적으면 전부
        self.assertEqual(core.uniform_sample(fr, 1), [0])
        sampled = core.uniform_sample(fr, 5)
        self.assertEqual((sampled[0], sampled[-1]), (0, 9))       # 양끝 포함

    def test_clip_pre_sec(self):
        """clip 시작 = started_at - min(dwell+10, 30) (명세 5장 max 공식과 같음)."""
        self.assertEqual(core.clip_pre_sec(1.0), 11.0)
        self.assertEqual(core.clip_pre_sec(20.0), 30.0)
        self.assertEqual(core.clip_pre_sec(60.0), 30.0)         # 상한 30


class SpecConstants(unittest.TestCase):
    def test_types_per_stage(self):
        """명세 3장: clip 은 배회·쓰러짐만, appearance 는 침입·이탈만."""
        self.assertEqual(core.CLIP_TYPES, ("배회", "쓰러짐"))
        self.assertEqual(core.APPEARANCE_TYPES, ("침입", "이탈"))
        self.assertEqual(set(core.TYPES), {"침입", "배회", "이탈", "쓰러짐"})

    def test_ir_note(self):
        self.assertEqual(core.ir_note(False), "")
        self.assertIn("적외선", core.ir_note(True))


class Validators(unittest.TestCase):
    def test_quick(self):
        ok = {"is_person": True, "confidence": 0.5, "summary": "x"}
        self.assertEqual(core.validate_quick(ok), [])
        self.assertTrue(core.validate_quick(dict(ok, confidence=1.5)))
        self.assertTrue(core.validate_quick(dict(ok, confidence=True)))   # bool 은 숫자가 아님
        self.assertTrue(core.validate_quick(dict(ok, is_person="true")))
        self.assertEqual(core.validate_quick([]), ["객체가 아님"])

    def test_clip(self):
        self.assertEqual(core.validate_clip(CLIP_OK), [])
        self.assertIn("reasons(string[])", core.validate_clip(dict(CLIP_OK, reasons=["a", 1])))
        self.assertTrue(any("appearance" in e for e in core.validate_clip(dict(CLIP_OK, appearance=3))))
        self.assertEqual(core.validate_clip(dict(CLIP_OK, appearance="검은 상의")), [])
        missing = {k: v for k, v in CLIP_OK.items() if k not in ("timeline", "action")}
        errs = core.validate_clip(missing)
        self.assertTrue(any("timeline" in e for e in errs) and any("action" in e for e in errs))
        self.assertTrue(core.validate_clip(dict(CLIP_OK, confidence=-0.1)))

    def test_clip_timeline_items(self):
        for bad in ([{"note": "n"}], [{"t_sec": 1.0}], [{"t_sec": "1.0", "note": "n"}], [{"t_sec": True, "note": "n"}],
                    [{"t_sec": float("nan"), "note": "n"}], ["n"]):
            self.assertIn("timeline([{t_sec, note}])", core.validate_clip(dict(CLIP_OK, timeline=bad)), bad)
        for ok in ([], [{"t_sec": 0, "note": "n"}], [{"ts": 5000, "note": "n"}]):
            self.assertEqual(core.validate_clip(dict(CLIP_OK, timeline=ok)), [], ok)

    def test_appearance(self):
        v = core.validate_appearance(["e1", "e2"])
        ok = {"targets": [{"event_id": "e1", "appearance": "a"}, {"event_id": "e2", "appearance": "b"}]}
        self.assertEqual(v(ok), [])
        self.assertTrue(any("e2" in e for e in v({"targets": ok["targets"][:1]})))
        self.assertTrue(v({"targets": [{"event_id": "e1", "appearance": 1}, ok["targets"][1]]}))
        self.assertEqual(v({}), ["targets(list)"])


class Postprocess(unittest.TestCase):
    def test_timeline_and_false_positive(self):
        j = dict(CLIP_OK, is_false_positive=True, dispatch_needed=True, timeline=[{"t_sec": 2.5, "note": "n"}, "깨짐"])
        out = core.postprocess_clip(j, 1000)
        self.assertEqual(out["timeline"][0]["ts"], 3500)
        self.assertFalse(out["dispatch_needed"])

    def test_not_false_positive_keeps_dispatch(self):
        self.assertTrue(core.postprocess_clip(dict(CLIP_OK), 0)["dispatch_needed"])


class Prompts(unittest.TestCase):
    FR = [(0, JPG), (1500, JPG)]
    BB = [0.1, 0.2, 0.3, 0.9]

    @staticmethod
    def texts(msgs):
        return [c["text"] for m in msgs if isinstance(m["content"], list) for c in m["content"] if c["type"] == "text"]

    @staticmethod
    def n_images(msgs):
        return sum(1 for m in msgs if isinstance(m["content"], list) for c in m["content"] if c["type"] == "image_url")

    def test_quick(self):
        msgs = core.build_quick(self.FR[:1], self.BB, False, "ev")
        joined = "\n".join(self.texts(msgs))
        self.assertEqual(self.n_images(msgs), 1)
        self.assertIn("[100, 200, 300, 900]", joined)
        self.assertIn("40자 이내", joined)
        self.assertNotIn("적외선", joined)
        self.assertIn("적외선", "\n".join(self.texts(core.build_quick(self.FR[:1], self.BB, True, "ev"))))

    def test_clip_only_for_clip_types(self):
        for t in core.CLIP_TYPES:
            core.build_clip(self.FR, self.BB, False, "ev", t, started_rel=1.0)
        for t in core.APPEARANCE_TYPES:
            with self.assertRaises(ValueError):
                core.build_clip(self.FR, self.BB, False, "ev", t)

    def test_clip_frames_time_labels_and_options(self):
        msgs = core.build_clip(self.FR, self.BB, False, "ev", "배회", started_rel=1.0)
        joined = "\n".join(self.texts(msgs))
        self.assertEqual(self.n_images(msgs), 2)
        self.assertIn("[t=+0.0s]", joined)
        self.assertIn("[t=+1.5s]", joined)
        self.assertNotIn("모든 문장을 간결하게", joined)
        self.assertIn("모든 문장을 간결하게", "\n".join(self.texts(
            core.build_clip(self.FR, self.BB, False, "ev", "배회", started_rel=1.0, concise=True))))
        custom = core.build_clip(self.FR, self.BB, False, "ev", "배회", schema='{"x": 1}')
        self.assertIn('{"x": 1}', self.texts(custom)[-1])

    def test_clip_per_frame_bbox_and_track_id(self):
        msgs = core.build_clip(self.FR, self.BB, False, "ev", "쓰러짐", started_rel=0.5,
                               track_id=9, frame_bboxes=[self.BB, None])
        joined = "\n".join(self.texts(msgs))
        self.assertIn("track_id: 9", joined)
        self.assertIn("대상 bbox 없음", joined)

    def test_appearance_has_each_event(self):
        msgs = core.build_appearance(self.FR, self.BB, True, "d1", ["e1", "e2"], "침입")
        joined = "\n".join(self.texts(msgs))
        self.assertIn("event_id: e1", joined)
        self.assertIn("event_id: e2", joined)
        self.assertEqual(self.n_images(msgs), 4)  # 이벤트 2 x 프레임 2
        self.assertIn("적외선", joined)
        self.assertIn("얼굴 특징", joined)  # 개인정보 금지 안내


def out(obj, ms=10.0):
    return {"text": json.dumps(obj, ensure_ascii=False), "ttft_ms": 1.0, "total_ms": ms,
            "prompt_tokens": 1, "completion_tokens": 1}


class RunStage(unittest.TestCase):
    CFG = {"base": "http://x/v1", "key": None, "model": "m"}
    A = SimpleNamespace(timeout=5.0)
    GOOD = {"is_person": True, "confidence": 0.9, "summary": "가" * 60}

    def run_quick(self, side_effect):
        with mock.patch.object(core, "call_vlm", side_effect=side_effect) as m:
            rec = core.run_stage(self.CFG, "quick", [], 10, core.validate_quick, self.A)
        return rec, m

    def test_ok_truncates_quick_summary(self):
        rec, m = self.run_quick([out(self.GOOD)])
        self.assertTrue(rec["ok"])
        self.assertEqual((rec["attempts"], rec["schema_ok_first"]), (1, True))
        self.assertEqual(len(rec["result"]["summary"]), 40)

    def test_retry_once_after_schema_violation(self):
        rec, m = self.run_quick([out({"bad": 1}, 10.0), out(self.GOOD, 20.0)])
        self.assertTrue(rec["ok"])
        self.assertEqual((rec["attempts"], rec["schema_ok_first"]), (2, False))
        self.assertEqual(rec["latency_ms"], 30.0)      # 두 번 호출한 시간 합
        self.assertEqual(rec["first_call_ms"], 10.0)

    def test_fails_after_two_violations(self):
        rec, m = self.run_quick([out({"bad": 1}), out({"bad": 2})])
        self.assertFalse(rec["ok"])
        self.assertEqual(m.call_count, 2)
        self.assertTrue(rec["error"].startswith("규격 위반"))

    def test_network_error_is_not_retried(self):
        rec, m = self.run_quick(RuntimeError("boom"))
        self.assertFalse(rec["ok"])
        self.assertEqual(m.call_count, 1)
        self.assertIn("RuntimeError", rec["error"])

    def test_clip_postprocess_applied(self):
        with mock.patch.object(core, "call_vlm", return_value=out(dict(CLIP_OK, is_false_positive=True))):
            rec = core.run_stage(self.CFG, "clip", [], 10, core.validate_clip, self.A, 5000)
        self.assertFalse(rec["result"]["dispatch_needed"])
        self.assertEqual(rec["result"]["timeline"][0]["ts"], 6000)


class FakeResp:
    def __init__(self, status, lines=(), text=""):
        self.status_code, self._lines, self.text, self.encoding = status, list(lines), text, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_lines(self, decode_unicode=True):
        return iter(self._lines)


def sse(obj):
    return "data: " + json.dumps(obj, ensure_ascii=False)


class CallVlm(unittest.TestCase):
    def cfg(self):
        return {"base": "http://x/v1/", "key": "k", "model": "m"}

    def test_stream_parsing_and_request_shape(self):
        lines = ["", ": 주석", sse({"choices": [{"delta": {"content": '{"a":'}}]}),
                 sse({"choices": [{"delta": {"content": " 1}"}}]}),
                 sse({"usage": {"prompt_tokens": 7, "completion_tokens": 3}, "choices": []}),
                 "data: [DONE]", sse({"choices": [{"delta": {"content": "무시"}}]})]
        with mock.patch.object(core.requests, "post", return_value=FakeResp(200, lines)) as p:
            r = core.call_vlm(self.cfg(), [{"role": "user", "content": "x"}], 50, 9)
        self.assertEqual(r["text"], '{"a": 1}')                      # [DONE] 이후는 무시
        self.assertEqual((r["prompt_tokens"], r["completion_tokens"]), (7, 3))
        self.assertIsNotNone(r["ttft_ms"])
        (url,), kw = p.call_args
        self.assertEqual(url, "http://x/v1/chat/completions")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer k")
        body = kw["json"]
        self.assertEqual((body["temperature"], body["max_tokens"], body["stream"]), (0, 50, True))
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(kw["timeout"], 9)

    def test_json_mode_falls_back_when_unsupported(self):
        resps = [FakeResp(400, text="unknown field response_format"),
                 FakeResp(200, [sse({"choices": [{"delta": {"content": "{}"}}]}), "data: [DONE]"])]
        cfg = self.cfg()
        with mock.patch.object(core.requests, "post", side_effect=resps) as p:
            r = core.call_vlm(cfg, [], 10, 5)
        self.assertEqual(r["text"], "{}")
        self.assertFalse(cfg["json_mode"])
        self.assertNotIn("response_format", p.call_args.kwargs["json"])

    def test_http_error_raises(self):
        with mock.patch.object(core.requests, "post", return_value=FakeResp(500, text="서버 오류")):
            with self.assertRaises(core.VlmError):
                core.call_vlm(self.cfg(), [], 10, 5)

    def test_no_auth_header_without_key(self):
        cfg = dict(self.cfg(), key=None)
        with mock.patch.object(core.requests, "post", return_value=FakeResp(200, ["data: [DONE]"])) as p:
            core.call_vlm(cfg, [], 10, 5)
        self.assertNotIn("Authorization", p.call_args.kwargs["headers"])


if __name__ == "__main__":
    unittest.main()
