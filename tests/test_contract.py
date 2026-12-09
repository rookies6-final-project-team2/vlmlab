"""vlm/contract.py 단위 테스트 (네트워크·모델 없음). 실행: python -m unittest discover -s tests -v"""
import copy
import unittest

from vlm import contract as c

T0 = 1795445017123


def quick_req():
    return {"event_id": "3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11", "type": "intrusion", "stage": "quick",
            "is_ir": True, "attempt": 1, "started_at": T0, "track_id": 7, "rule": {"min_ms": 1000},
            "frames": [{"ts": T0, "image": "x", "objects": [{"track_id": 7, "bbox": [0.4123, 0.3011, 0.4987, 0.882]}]}]}


def clip_req():
    return {"event_id": "7b2e", "type": "fall", "stage": "clip", "is_ir": False, "attempt": 1,
            "started_at": T0 + 20000, "entered_at": T0, "track_id": 3, "rule": {"hold_ms": 2000},
            "camera_id": "cam2", "clip": {"start_ts": T0 - 10000, "end_ts": T0 + 23000},
            "frames": [{"ts": T0, "objects": [{"track_id": 3, "bbox": [0.1, 0.2, 0.3, 0.9]}]},
                       {"ts": T0 + 500, "objects": []}]}


def appearance_req():
    return {"dispatch_id": "d1", "stage": "appearance", "is_ir": False, "attempt": 1, "camera_id": "cam2",
            "targets": [{"event_id": "e1", "type": "intrusion", "track_id": 1, "entered_at": T0, "started_at": T0 + 1000,
                         "rule": {}, "clip": {"start_ts": T0, "end_ts": T0 + 4000}}]}


class ValidateRequest(unittest.TestCase):
    def test_spec_examples_pass(self):
        for r in (quick_req(), clip_req(), appearance_req()):
            self.assertEqual(c.validate_request(r), [], r["stage"])

    def test_missing_required(self):
        r = quick_req(); del r["event_id"]
        self.assertTrue(any("event_id" in e for e in c.validate_request(r)))

    def test_bbox_out_of_range(self):
        r = quick_req(); r["frames"][0]["objects"][0]["bbox"][2] = 1.2
        self.assertTrue(any("0~1" in e for e in c.validate_request(r)))

    def test_ts_reversed(self):
        r = clip_req(); r["frames"][1]["ts"] = T0 - 1
        self.assertTrue(any("시간 역전" in e for e in c.validate_request(r)))

    def test_clip_interval_reversed(self):
        r = clip_req(); r["clip"] = {"start_ts": T0 + 5, "end_ts": T0}
        self.assertTrue(any("시간 역전" in e for e in c.validate_request(r)))

    def test_clip_only_loitering_fall(self):
        r = clip_req(); r["type"] = "intrusion"
        self.assertTrue(any("clip 은" in e for e in c.validate_request(r)))

    def test_appearance_only_intrusion_leaving(self):
        r = appearance_req(); r["targets"][0]["type"] = "fall"
        self.assertTrue(any("targets[0].type" in e for e in c.validate_request(r)))

    def test_quick_needs_one_frame_with_image(self):
        r = quick_req(); r["frames"].append(copy.deepcopy(r["frames"][0]))
        self.assertTrue(any("1장" in e for e in c.validate_request(r)))
        r = quick_req(); del r["frames"][0]["image"]
        self.assertTrue(any("image" in e for e in c.validate_request(r)))

    def test_bool_is_not_integer(self):
        r = quick_req(); r["attempt"] = True
        self.assertTrue(any("attempt" in e for e in c.validate_request(r)))


class Errors(unittest.TestCase):
    def test_http_mapping(self):
        self.assertEqual(c.error_body("OUTPUT_INVALID", "m"), (422, {"error": {"code": "OUTPUT_INVALID", "message": "m"}}))
        self.assertEqual([c.ERROR_HTTP[k] for k in ("INVALID_PARAMETER", "PAYLOAD_TOO_LARGE", "MODEL_UNAVAILABLE", "TIMEOUT")],
                         [400, 413, 503, 504])
        with self.assertRaises(ValueError):
            c.error_body("NOPE", "x")


class Response(unittest.TestCase):
    META = dict(model="qwen3-vl-4b", prompt_version="v", latency_ms=1234.4)

    def test_quick_fields_and_40_chars(self):
        out = {"is_person": True, "confidence": 0.9, "summary": "가" * 60, "extra": 1}
        r = c.build_response(quick_req(), out, **self.META)
        self.assertEqual(set(r), {"stage", "attempt", "event_id", "is_person", "confidence", "summary", "meta"})
        self.assertEqual(len(r["summary"]), 40)
        self.assertEqual(r["meta"], {"model": "qwen3-vl-4b", "prompt_version": "v", "latency_ms": 1234})

    def test_clip_timeline_ms_and_false_positive_rule(self):
        out = {"summary": "s", "description": "d", "action": "a", "is_false_positive": True, "reasons": ["r"],
               "appearance": None, "dispatch_needed": True, "confidence": 0.8, "needs_more_frames": False,
               "timeline": [{"t_sec": 1.5, "note": "n"}]}
        r = c.build_response(clip_req(), out, first_ts_ms=T0, **self.META)
        self.assertFalse(r["dispatch_needed"])
        self.assertEqual(r["timeline"], [{"ts": T0 + 1500, "note": "n"}])
        self.assertIsNone(r["appearance"])  # 값이 없어도 키는 유지

    def test_clip_requires_first_ts(self):
        with self.assertRaises(ValueError):
            c.build_response(clip_req(), {"timeline": []}, **self.META)

    def test_timeline_bad_item(self):
        with self.assertRaises(ValueError):
            c.timeline_to_ms([{"note": "x"}], T0)

    def test_appearance_keeps_dispatch_id(self):
        r = c.build_response(appearance_req(), {"targets": [{"event_id": "e1", "appearance": "검은 상의"}]}, **self.META)
        self.assertEqual(r["dispatch_id"], "d1")
        self.assertNotIn("event_id", r)
        self.assertEqual(r["targets"], [{"event_id": "e1", "appearance": "검은 상의"}])


class Helpers(unittest.TestCase):
    def test_target_bbox(self):
        f = clip_req()["frames"]
        self.assertEqual(c.target_bbox(f[0], 3), [0.1, 0.2, 0.3, 0.9])
        self.assertIsNone(c.target_bbox(f[1], 3))

    def test_type_maps_roundtrip(self):
        for en, ko in c.TYPE_EN_TO_KO.items():
            self.assertEqual(c.TYPE_KO_TO_EN[ko], en)

    def test_relative_sec(self):
        self.assertEqual(c.relative_sec(T0 + 2500, T0), 2.5)


if __name__ == "__main__":
    unittest.main()
