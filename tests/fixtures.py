"""테스트 공용 예시 요청(명세 4.2 예시 기반). 여러 테스트 파일이 가져다 쓴다."""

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
