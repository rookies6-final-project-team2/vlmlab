"""experiments/E0-1/draw_boxes.py - 탐지 모델이 놓친 팀 평가셋 클립의 상자를 사람이 마우스로 그린다.

러너가 모델에 보낼 프레임(판정 시각 + clip 균등 샘플)만 화면에 띄운다. 결과는 별도 JSON 이고 평가셋·V3 상자 파일은 건드리지 않는다.
  드래그 후 Enter: 확정 / c: 이 장면은 상자 없음 / 창 제목의 [n/N] 이 진행 상황
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import public_loader as pl
from vlm import core, dataset


def frames_to_draw(video, fps_video, start_frame, window_sec, sample_fps, n_clip):
    """러너와 같은 방식: clip 창 [started-12초, started+window] 를 sample_fps 로 읽어 n_clip 장 균등 샘플 + 판정 시각."""
    t0 = start_frame / fps_video
    lo = max(t0 - core.clip_pre_sec(core.DEFAULT_DWELL_SEC["쓰러짐"]), 0.0)
    clip = core.uniform_sample(dataset.read_frames(video, lo, t0 + window_sec, sample_fps, 0), n_clip)
    return sorted({round(t * fps_video) for t, _ in clip} | {start_frame})


def show(cv2, root, out, only):
    """그려 둔 상자를 영상에 얹어 0.5배속으로 보여 준다(화면에만, 저장 없음). 반복 재생. 스페이스: 일시정지, q: 다음 클립."""
    for clip, v in json.loads(out.read_text(encoding="utf-8"))["clips"].items():
        if only and not any(x in clip for x in only):
            continue
        cap = cv2.VideoCapture(str(root / clip))
        fps, n = cap.get(5), 0
        boxes = {int(k): b for k, b in v["boxes"].items()}
        while True:
            ok, f = cap.read()
            if not ok or n > max(boxes) + fps:  # q 를 누를 때까지 처음부터 반복
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                n = 0
                continue
            H, W = f.shape[:2]
            k = min(boxes, key=lambda m: abs(m - n))
            if abs(k - n) <= fps / 2:
                x1, y1, x2, y2 = (int(v_ * d) for v_, d in zip(boxes[k], (W, H, W, H)))
                cv2.rectangle(f, (x1, y1), (x2, y2), (0, 0, 255), 2)
            cv2.putText(f, f"t={n / fps:.1f}s", (10, 40), 0, 1.0, (0, 255, 255), 2)
            z = min(1.0, 1280 / W)
            cv2.imshow("check", cv2.resize(f, None, fx=z, fy=z))
            key = cv2.waitKey(int(2000 / fps)) & 0xFF
            if key == ord(" "):
                key = cv2.waitKey(0) & 0xFF
            if key == ord("q"):
                break
            n += 1
        cap.release()
    cv2.destroyAllWindows()


def main(argv=None):
    import cv2
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team-root", required=True)
    ap.add_argument("--team-boxes", required=True, help="V3 자동 상자 JSON(읽기만)")
    ap.add_argument("--out", required=True, help="사람이 그린 상자 JSON(평가셋 밖)")
    ap.add_argument("--window-sec", type=float, default=3.0)
    ap.add_argument("--fps", type=float, default=1.0)
    ap.add_argument("--clip-frames", type=int, default=8)
    ap.add_argument("--show", nargs="*", default=None, help="그린 상자 확인 재생(클립 이름 일부로 고를 수 있음)")
    a = ap.parse_args(argv)
    root, out = Path(a.team_root), Path(a.out)
    if root.resolve() in out.resolve().parents or out.resolve() == Path(a.team_boxes).resolve():
        raise SystemExit("--out 은 평가셋 밖의 새 파일이어야 합니다")
    if a.show is not None:
        return show(cv2, root, out, a.show)
    done = json.loads(out.read_text(encoding="utf-8"))["clips"] if out.exists() else {}
    _, skipped = pl.team_fall_events(root, a.team_boxes)
    missing = {s["event_id"] for s in skipped}
    rows = [r for r in pl.team_manifest(root) if f"TEAM:{Path(r['clip']).stem}" in missing and r["clip"] not in done]
    print(f"그릴 클립 {len(rows)}개 (이미 그린 것 {len(done)}개). 누운 사람(쓰러지기 전이면 그 사람)을 감싸고 Enter, 안 보이면 c")
    for i, r in enumerate(rows):
        video = root / r["clip"]
        info = dataset.video_info(video)
        s = float(r["클립 안 쓰러짐 시작(초)"])
        start = min(round((s + pl.HOLD_MS / 1000) * info["fps"]), info["frames"] - 1)
        wants = frames_to_draw(video, info["fps"], start, a.window_sec, a.fps, a.clip_frames)
        cap, n, boxes = cv2.VideoCapture(str(video)), 0, {}
        for k, w in enumerate(wants):
            while n < w and cap.grab():
                n += 1
            ok, frame = cap.read()
            n += 1
            if not ok:
                continue
            H, W = frame.shape[:2]
            z = min(1.0, 1280 / W)
            title = f"clip {i + 1}/{len(rows)}  frame {k + 1}/{len(wants)}  t={w / info['fps']:.1f}s" + ("  JUDGE" if w == start else "")
            x, y, bw, bh = cv2.selectROI(title, cv2.resize(frame, None, fx=z, fy=z), showCrosshair=False)
            cv2.destroyWindow(title)
            if bw and bh:
                boxes[w] = [round(min(v, 1.0), 4) for v in (x / z / W, y / z / H, (x + bw) / z / W, (y + bh) / z / H)]
        cap.release()
        if not boxes:
            print(f"  {r['clip']}: 상자를 하나도 안 그려 저장하지 않음")
            continue
        done[r["clip"]] = {"boxes": boxes}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"source": "human", "clips": done}), encoding="utf-8")  # 클립마다 저장
        print(f"  저장: {r['clip']} ({len(boxes)}/{len(wants)}장)")
    print(f"끝. {out}")


if __name__ == "__main__":
    main()
