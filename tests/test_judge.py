"""vlm/judge.py 와 core.build_clip 변경 테스트. 모델 호출(core.call_vlm)만 가짜로 바꾼다. 네트워크 없음."""
import json
import unittest
from unittest import mock

import requests

from vlm import contract, core, judge
from tests.fixtures import T0, appearance_req, clip_req, quick_req

CFG = {"base": "http://x/v1", "key": None, "model": "qwen3-vl-4b"}
KW = dict(timeout=5.0, quick_max_tokens=10, clip_max_tokens=10)
JPG = b"\xff\xd8\xff"


def vlm_out(obj, ms=100.0):
    return {"text": json.dumps(obj, ensure_ascii=False), "ttft_ms": 1.0, "total_ms": ms,
            "prompt_tokens": 1, "completion_tokens": 1}


QUICK_OK = {"is_person": True, "confidence": 0.9, "summary": "사람 한 명이 서 있음"}
CLIP_OK = {"summary": "s", "description": "d", "action": "a", "is_false_positive": False, "reasons": ["r"],
           "appearance": None, "dispatch_needed": True, "confidence": 0.8, "needs_more_frames": False,
           "timeline": [{"t_sec": 2.0, "note": "n"}]}


def source(req):
    return [(T0, JPG, [0.1, 0.2, 0.3, 0.9]), (T0 + 500, JPG, None), (T0 + 1000, JPG, [0.1, 0.2, 0.3, 0.9])]


def load(frame):
    return JPG


class Quick(unittest.TestCase):
    def test_ok(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(QUICK_OK)):
            st, body = judge.judge(quick_req(), CFG, load_image=load, **KW)
        self.assertEqual(st, 200)
        self.assertEqual(body["event_id"], quick_req()["event_id"])
        self.assertEqual((body["stage"], body["attempt"], body["is_person"]), ("quick", 1, True))
        self.assertEqual(body["meta"]["model"], "qwen3-vl-4b")

    def test_invalid_request_is_400_and_model_not_called(self):
        r = quick_req(); del r["event_id"]
        with mock.patch.object(core, "call_vlm") as m:
            st, body = judge.judge(r, CFG, load_image=load, **KW)
        self.assertEqual((st, body["error"]["code"]), (400, "INVALID_PARAMETER"))
        m.assert_not_called()

    def test_target_not_in_frame_is_400(self):
        r = quick_req(); r["track_id"] = 99
        st, body = judge.judge(r, CFG, load_image=load, **KW)
        self.assertEqual((st, body["error"]["code"]), (400, "INVALID_PARAMETER"))

    def test_output_invalid_retries_once_then_422(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out({"nope": 1})) as m:
            st, body = judge.judge(quick_req(), CFG, load_image=load, **KW)
        self.assertEqual((st, body["error"]["code"]), (422, "OUTPUT_INVALID"))
        self.assertEqual(m.call_count, 2)

    def test_timeout_is_504(self):
        with mock.patch.object(core, "call_vlm", side_effect=requests.exceptions.ReadTimeout("t")):
            st, body = judge.judge(quick_req(), CFG, load_image=load, **KW)
        self.assertEqual((st, body["error"]["code"]), (504, "TIMEOUT"))

    def test_connection_error_is_503(self):
        with mock.patch.object(core, "call_vlm", side_effect=requests.exceptions.ConnectionError("c")):
            st, body = judge.judge(quick_req(), CFG, load_image=load, **KW)
        self.assertEqual((st, body["error"]["code"]), (503, "MODEL_UNAVAILABLE"))


class Clip(unittest.TestCase):
    def test_bad_timeline_item_retries_then_422(self):
        bad = dict(CLIP_OK, timeline=[{"note": "시각 없음"}])
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(bad)) as call:
            status, body = judge.judge(clip_req(), CFG, load_image=load, frame_source=source, **KW)
        self.assertEqual((status, body["error"]["code"]), (422, "OUTPUT_INVALID"))
        self.assertEqual(call.call_count, 2)

    def test_ok_timeline_in_epoch_ms(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(CLIP_OK)):
            st, body = judge.judge(clip_req(), CFG, load_image=load, frame_source=source, **KW)
        self.assertEqual(st, 200)
        self.assertEqual(body["timeline"], [{"ts": T0 + 2000, "note": "n"}])
        self.assertTrue(body["dispatch_needed"])

    def test_false_positive_forces_no_dispatch(self):
        out = dict(CLIP_OK, is_false_positive=True, dispatch_needed=True)
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(out)):
            st, body = judge.judge(clip_req(), CFG, load_image=load, frame_source=source, **KW)
        self.assertFalse(body["dispatch_needed"])

    def test_prompt_uses_real_track_id_and_per_frame_bbox(self):
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(CLIP_OK)) as m:
            judge.judge(clip_req(), CFG, load_image=load, frame_source=source, **KW)
        text = json.dumps(m.call_args.args[1], ensure_ascii=False)
        self.assertIn("track_id: 3", text)
        self.assertNotIn("track_id: 1,", text)
        self.assertIn("대상 bbox 없음", text)           # 두 번째 프레임
        self.assertIn("규칙 충족 시각(클립 기준 상대 초): 20.0", text)  # started_at - 첫 프레임 ts

    def test_no_bbox_anywhere_is_400(self):
        with mock.patch.object(core, "call_vlm") as m:
            st, body = judge.judge(clip_req(), CFG, load_image=load,
                                   frame_source=lambda r: [(T0, JPG, None)], **KW)
        self.assertEqual(st, 400)
        m.assert_not_called()

    def test_needs_frame_source(self):
        with self.assertRaises(ValueError):
            judge.judge(clip_req(), CFG, load_image=load, **KW)


class Misc(unittest.TestCase):
    def test_appearance_not_connected_yet(self):
        with self.assertRaises(NotImplementedError):
            judge.judge(appearance_req(), CFG, load_image=load, **KW)

    def test_event_id_is_not_in_clip_prompt(self):
        leak = "TEAM:normal_secret"
        msgs = core.build_clip([(0, JPG), (1000, JPG)], [0.1, 0.2, 0.3, 0.9], False, leak, "쓰러짐", started_rel=1.0)
        self.assertNotIn(leak, json.dumps(msgs, ensure_ascii=False))

    def test_rule_values_in_clip_prompt_only_when_given(self):
        self.assertEqual(core.rule_note({}), "")
        self.assertEqual(core.rule_note({"hold_ms": "2000", "dwell_ms": True}), "")
        self.assertEqual(core.rule_note({"aspect_ratio_min": 1.2, "hold_ms": 2000}),
                         "- 규칙 기준: bbox 가로/세로 비율 1.2 이상, 누운 자세 2초 이상 지속\n")
        with mock.patch.object(core, "call_vlm", return_value=vlm_out(CLIP_OK)) as call:
            judge.judge(clip_req(), CFG, load_image=load, frame_source=source, **KW)
        self.assertIn("누운 자세 2초", json.dumps(call.call_args.args[1], ensure_ascii=False))

    def test_build_clip_defaults_unchanged(self):
        """기존 mock 동작(track_id 1, 모든 프레임에 같은 bbox)이 기본값에서 그대로인지."""
        msgs = core.build_clip([(0, JPG), (1000, JPG)], [0.1, 0.2, 0.3, 0.9], False, "ev", "배회", started_rel=1.0)
        text = json.dumps(msgs, ensure_ascii=False)
        self.assertIn("track_id: 1\\n", text)
        self.assertEqual(text.count("bbox [100, 200, 300, 900]"), 2)


if __name__ == "__main__":
    unittest.main()
