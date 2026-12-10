"""vlm/dataset.py 단위 테스트. 실제 datasets/ 는 쓰지 않는다(가짜 라벨, 합성 영상, 임시 폴더)."""
import json
import tempfile
import unittest
from pathlib import Path

from vlm import dataset as ds

try:
    import cv2
    import numpy as np
except ImportError:  # 영상 관련 테스트만 건너뜀
    cv2 = None


def sample2_label(event_class="경계선을 통한 침입"):
    return {"videos": [{"filename": "bl_e1_c1.mp4", "view": "c1"}, {"filename": "bl_e1_c2.mp4", "view": "c2"}],
            "annotations": {"event_class": event_class, "evidence": {
                "c1": {"frame_id": [30, 10, 20], "obj_id": ["1", "1", "1"], "obj_label": ["human"] * 3,
                       "obj_bbox": [[960, 540, 1440, 1080], [0, 0, 192, 108], [96, 54, 192, 108]]},
                "c2": {"frame_id": [5], "obj_id": ["1"], "obj_label": ["human"], "obj_bbox": [[1, 2, 3, 4]]}}}}


def fall_label(fall=True):
    return {"metadata": {"scene_id": "00003_H_A_FY_C1"},
            "scene_info": {"scene_IsFall": "낙상" if fall else "비낙상"},
            "sensordata": {"fall_start_frame": 260 if fall else 0, "fall_end_frame": 320 if fall else 0}}


class BboxNormTests(unittest.TestCase):
    def test_divides_by_resolution(self):
        self.assertEqual(ds.bbox_norm([960, 540, 1920, 1080], 1920, 1080), [0.5, 0.5, 1.0, 1.0])

    def test_out_of_range_raises(self):
        with self.assertRaises(ValueError):
            ds.bbox_norm([0, 0, 2000, 100], 1920, 1080)
        with self.assertRaises(ValueError):
            ds.bbox_norm([-1, 0, 10, 10], 1920, 1080)

    def test_bad_input_raises(self):
        with self.assertRaises(ValueError):
            ds.bbox_norm([1, 2, 3], 1920, 1080)
        with self.assertRaises(ValueError):
            ds.bbox_norm([1, 2, 3, 4], 0, 1080)


class EvidenceTests(unittest.TestCase):
    def test_time_uses_label_fps_and_sorted(self):
        rows = ds.evidence_boxes(sample2_label(), "c1", label_fps=10)
        self.assertEqual([r["label_frame"] for r in rows], [10, 20, 30])
        self.assertEqual([r["t_sec"] for r in rows], [1.0, 2.0, 3.0])
        self.assertEqual(rows[0]["bbox_px"], [0, 0, 192, 108])  # 정렬해도 박스가 같은 행에 붙어 있다

    def test_label_fps_changes_time(self):
        rows = ds.evidence_boxes(sample2_label(), "c1", label_fps=15)
        self.assertAlmostEqual(rows[0]["t_sec"], 10 / 15)

    def test_label_fps_is_required(self):
        with self.assertRaises(TypeError):
            ds.evidence_boxes(sample2_label(), "c1")

    def test_bad_fps_and_view(self):
        with self.assertRaises(ValueError):
            ds.evidence_boxes(sample2_label(), "c1", label_fps=0)
        with self.assertRaises(KeyError):
            ds.evidence_boxes(sample2_label(), "c9", label_fps=10)

    def test_length_mismatch_raises(self):
        lab = sample2_label()
        lab["annotations"]["evidence"]["c1"]["obj_id"] = ["1"]
        with self.assertRaises(ValueError):
            ds.evidence_boxes(lab, "c1", label_fps=10)


class FallIntervalTests(unittest.TestCase):
    def test_fall(self):
        s, e = ds.fall_interval(fall_label(), fps=60)
        self.assertAlmostEqual(s, 260 / 60)
        self.assertAlmostEqual(e, 320 / 60)

    def test_non_fall_is_none(self):
        self.assertIsNone(ds.fall_interval(fall_label(False), fps=60))

    def test_bad_fps(self):
        with self.assertRaises(ValueError):
            ds.fall_interval(fall_label(), fps=0)


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, obj):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return p

    def test_scan_sample2_types_and_videos(self):
        self.put("Sample2/02.라벨링데이터/침입/경계선을 통한 침입/bl_e1/bl_e1.json", sample2_label())
        self.put("Sample2/02.라벨링데이터/싸움/신체적 충돌을 동반한 싸움/fi_e2/fi_e2.json", sample2_label("싸움"))
        got = {g["event"]: g for g in ds.scan_sample2(self.root)}
        self.assertEqual(len(got), 2)
        a = got["경계선을 통한 침입"]
        self.assertEqual(a["type"], "intrusion")
        self.assertEqual(a["id"], "bl_e1")
        self.assertEqual(a["videos"]["c1"], self.root / "Sample2/01.원천데이터/침입/경계선을 통한 침입/bl_e1/bl_e1_c1.mp4")
        self.assertEqual(set(a["videos"]), {"c1", "c2"})
        self.assertIsNone(got["신체적 충돌을 동반한 싸움"]["type"])  # 명세에 없는 유형

    def test_scan_sample_fall_and_nonfall(self):
        self.put("Sample/02.라벨링데이터/영상/Y/FY/00003_H_A_FY_C1/00003_H_A_FY_C1.json", fall_label(True))
        lab = fall_label(False)
        lab["metadata"]["scene_id"] = "00047_H_A_N_C1"
        self.put("Sample/02.라벨링데이터/영상/N/N/00047_H_A_N_C1/00047_H_A_N_C1.json", lab)
        got = {g["id"]: g for g in ds.scan_sample(self.root)}
        f = got["00003_H_A_FY_C1"]
        self.assertEqual((f["type"], f["fall_frames"]), ("fall", (260, 320)))
        self.assertEqual(f["video"], self.root / "Sample/01.원천데이터/영상/Y/FY/00003_H_A_FY_C1/00003_H_A_FY_C1.mp4")
        n = got["00047_H_A_N_C1"]
        self.assertEqual((n["type"], n["fall_frames"]), (None, None))

    def test_scan_missing_folder_is_empty(self):
        self.assertEqual(ds.scan_sample2(self.root), [])
        self.assertEqual(ds.scan_sample(self.root), [])


class AttachBboxTests(unittest.TestCase):
    def test_nearest_within_tolerance_else_none(self):
        frames = [(0.0, b"a"), (1.0, b"b"), (2.0, b"c")]
        boxes = [{"t_sec": 1.1, "bbox": [0.1, 0.1, 0.2, 0.2]}]
        got = ds.attach_bboxes(frames, boxes, tol_sec=0.25)
        self.assertEqual([g[2] for g in got], [None, [0.1, 0.1, 0.2, 0.2], None])

    def test_no_boxes_all_none(self):
        got = ds.attach_bboxes([(0.0, b"a")], [], tol_sec=1.0)
        self.assertEqual(got, [(0.0, b"a", None)])


@unittest.skipIf(cv2 is None, "opencv 없음")
class VideoTests(unittest.TestCase):
    FPS, W, H, SEC = 10, 128, 96, 4

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = str(Path(self.tmp.name) / "v.mp4")
        w = cv2.VideoWriter(self.video, cv2.VideoWriter_fourcc(*"mp4v"), self.FPS, (self.W, self.H))
        for i in range(self.FPS * self.SEC):
            fr = np.full((self.H, self.W, 3), i * 5 % 255, dtype=np.uint8)
            w.write(fr)
        w.release()

    def tearDown(self):
        self.tmp.cleanup()

    def test_video_info(self):
        info = ds.video_info(self.video)
        self.assertEqual((info["width"], info["height"]), (self.W, self.H))
        self.assertAlmostEqual(info["fps"], self.FPS, places=1)
        self.assertAlmostEqual(info["duration_sec"], self.SEC, places=1)

    def test_video_info_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            ds.video_info(str(Path(self.tmp.name) / "none.mp4"))

    def test_read_frames_count_and_times(self):
        got = ds.read_frames(self.video, 1.0, 3.0, fps=2, max_side=64)
        self.assertEqual([round(t, 2) for t, _ in got], [1.0, 1.5, 2.0, 2.5])
        self.assertTrue(all(jpg[:2] == b"\xff\xd8" for _, jpg in got))  # JPEG

    def test_read_frames_stops_at_video_end(self):
        got = ds.read_frames(self.video, 3.0, 10.0, fps=2, max_side=64)
        self.assertEqual([round(t, 2) for t, _ in got], [3.0, 3.5])

    def test_read_frames_bad_range(self):
        with self.assertRaises(ValueError):
            ds.read_frames(self.video, 2.0, 1.0, fps=2, max_side=64)

    def test_frame_source_maps_clip_window_to_epoch_ms(self):
        base = 1_795_445_000_000
        boxes = [{"t_sec": 1.0, "bbox": [0.1, 0.2, 0.3, 0.4]}]
        src = ds.make_frame_source(self.video, boxes, base_ts_ms=base, fps=1, max_side=64, tol_sec=0.1)
        got = src({"clip": {"start_ts": base + 1000, "end_ts": base + 3000}})
        self.assertEqual([g[0] for g in got], [base + 1000, base + 2000])
        self.assertEqual([g[2] for g in got], [[0.1, 0.2, 0.3, 0.4], None])


@unittest.skipIf(cv2 is None, "opencv 없음")
class ReadOnlyGuardTests(unittest.TestCase):
    """datasets/ 원본은 절대 훼손하지 않는다: 읽기 함수를 전부 돌린 뒤 파일 목록·내용·수정 시각이 그대로여야 한다."""

    @staticmethod
    def snapshot(root: Path) -> dict:
        import hashlib
        snap = {}
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root).as_posix()
            if p.is_dir():
                snap[rel] = ("dir",)
            else:
                st = p.stat()
                snap[rel] = ("file", hashlib.sha256(p.read_bytes()).hexdigest(), st.st_size, st.st_mtime_ns)
        return snap

    def test_all_readers_leave_dataset_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lab2 = root / "Sample2/02.라벨링데이터/침입/경계선을 통한 침입/bl_e1/bl_e1.json"
            vid2 = root / "Sample2/01.원천데이터/침입/경계선을 통한 침입/bl_e1/bl_e1_c1.mp4"
            lab1 = root / "Sample/02.라벨링데이터/영상/Y/FY/00003_H_A_FY_C1/00003_H_A_FY_C1.json"
            for p in (lab2, vid2, lab1):
                p.parent.mkdir(parents=True, exist_ok=True)
            lab2.write_text(json.dumps(sample2_label(), ensure_ascii=False), encoding="utf-8")
            lab1.write_text(json.dumps(fall_label(), ensure_ascii=False), encoding="utf-8")
            w = cv2.VideoWriter(str(vid2), cv2.VideoWriter_fourcc(*"mp4v"), 10, (128, 96))
            for i in range(30):
                w.write(np.full((96, 128, 3), i * 8 % 255, dtype=np.uint8))
            w.release()

            before = self.snapshot(root)
            label = ds.load_json(lab2)
            rows = ds.evidence_boxes(label, "c1", label_fps=10)
            boxes = [{"t_sec": r["t_sec"], "bbox": ds.bbox_norm([0, 0, 96, 48], 128, 96)} for r in rows]
            ds.scan_sample2(root)
            ds.scan_sample(root)
            ds.fall_interval(ds.load_json(lab1), fps=60)
            ds.video_info(vid2)
            frames = ds.read_frames(vid2, 0.0, 2.0, fps=2, max_side=64)
            ds.attach_bboxes(frames, boxes, tol_sec=0.5)
            ds.make_frame_source(vid2, boxes, base_ts_ms=1_000_000, fps=2, max_side=64, tol_sec=0.5)(
                {"clip": {"start_ts": 1_000_000, "end_ts": 1_002_000}})
            self.assertEqual(self.snapshot(root), before)


if __name__ == "__main__":
    unittest.main()
