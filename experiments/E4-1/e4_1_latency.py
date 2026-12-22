#!/usr/bin/env python3
"""E4 1차 - VLM 단독 지연·동시 요청·워스트 케이스 (엔진 연동 없음, 샘플 프레임만).

목적(12/09 명세 VLM 설계·실험 계획 v0.9 8.3 E4): 즉시 판정(quick) 대기가 처리 분리 방식에 따라
얼마나 달라지는지 재서 분리 방식(큐 분리 / 모델 서빙 분리)을 정한다. 12/19 3차 멘토링 브리핑용.

모드 (quick 이 clip 때문에 얼마나 기다리는가)
  serial      한 줄. 서버 하나에 요청을 한 줄로 보냄 (quick 이 앞선 clip 을 기다림)
  concurrent  큐 분리의 클라이언트 쪽 모습. 같은 서버로 quick·clip 을 동시에 보냄.
              서버가 실제로 동시 처리·우선순위를 하는지는 서버 쪽(vLLM 설정)에 달림
  split       모델 서빙 분리. quick 전용 서버(--quick-base)와 clip 전용 서버(--clip-base)

시나리오 (카메라 K대, 명세 1·2·4대)
  alone      quick 단독 (기준선, 카메라 1대 = 대기 없음)
  worst      워스트 케이스: 카메라 K대가 동시에 clip 을 시작하고, quick-offset 초 뒤 카메라마다 quick 1건씩 도착

vlm/core.py 의 프롬프트·검증·호출 함수를 import 해서 쓴다 (공용 도구는 수정하지 않음).
실행 한 번 = experiments/E4-1/results/<날짜_시각>_<run-id>/ 폴더 하나 (meta.json, raw/*.json, summary.csv). 기존 폴더는 건드리지 않는다.

사용 예 (SSH 터널을 연 뒤)
  python experiments/E4-1/e4_1_latency.py --run-id run01 --video clip.mp4 --type 배회 \\
      --modes serial,concurrent --base http://127.0.0.1:8000/v1 --model qwen3-vl-4b
  python experiments/E4-1/e4_1_latency.py --run-id run02 --video clip.mp4 --type 배회 \\
      --modes split --quick-base <quick 서버 주소>/v1 --clip-base <clip 서버 주소>/v1
  (정식 서버는 vLLM 8000번이고 터널은 -L 8000:127.0.0.1:8000. split 의 두 서버 주소는 사람이 직접 넘긴다.
   서버의 RTX 4060 Ti 는 AI 엔진 전용이라 팀과 정하기 전에는 쓰지 않는다: experiments/README.md "GPU 지정")
"""
from __future__ import annotations

import argparse
import csv
import json
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from vlm import core as m  # noqa: E402  (공용 도구, 수정하지 않고 import)
from vlm import dataset as ds  # noqa: E402  (datasets/ 는 읽기만 한다)

MODES = ("serial", "concurrent", "split")
SCENE_KINDS = ("sample-fall", "sample2-loiter")

# --- 우선순위 (vLLM --scheduling-policy priority). 공용 core.call_vlm 은 수정하지 않고,
# 이 러너 안에서 요청 본문에 "priority" 만 덧붙인다 (vLLM: 값이 작을수록 먼저 처리). 서버가 정책을 안 켰으면 무시/거부될 수 있다.
_PRIO = threading.local()
_orig_post = m.requests.post


def _post_with_priority(url, *args, **kw):
    p = getattr(_PRIO, "value", None)
    if p is not None and isinstance(kw.get("json"), dict):
        kw["json"] = {**kw["json"], "priority": p}
    return _orig_post(url, *args, **kw)


m.requests.post = _post_with_priority


def git_rev() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, timeout=5).stdout.strip() or None
    except Exception:
        return None


class SerialWorker:
    """서버 하나에 요청을 한 줄(FIFO)로 보내는 작업자."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()

    def _loop(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            fn, box, done = item
            box["r"] = fn()
            done.set()

    def run(self, fn):
        box, done = {}, threading.Event()
        self.q.put((fn, box, done))
        done.wait()
        return box["r"]

    def close(self):
        self.q.put(None)


def build_calls(frames, a):
    """quick·clip 요청 메시지를 한 번만 만든다 (mock 과 같은 입력)."""
    bbox = m.parse_bbox(a.bbox)
    ev = "evt-e4-1"
    qm = m.build_quick([frames[len(frames) // 3]], bbox, a.ir, ev)
    win, started_rel = m.pick_clip_window(frames, a)
    cf = m.uniform_sample(win, a.clip_frames)
    cm = m.build_clip(cf, bbox, a.ir, ev, a.type, started_rel=started_rel)
    return qm, cm, cf[0][0]


def _rel(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return str(path)


def _scene_from_frames(name, etype, frames_s, started_sec, bbox, a, info):
    """frames_s = [(t_sec, jpg)] (이벤트 구간). 명세 구간 [started-pre, started+N] 은 호출하는 쪽이 이미 잘랐다."""
    ms = [(round(t * 1000), jpg) for t, jpg in frames_s]
    cf = m.uniform_sample(ms, a.clip_frames)
    started_rel = max(started_sec - frames_s[0][0], 0.0)
    q_t = min(range(len(frames_s)), key=lambda i: abs(frames_s[i][0] - started_sec))
    qm = m.build_quick([ms[q_t]], bbox, a.ir, "evt-e4-1")
    cm = m.build_clip(cf, bbox, a.ir, "evt-e4-1", etype, started_rel=started_rel)
    return {"name": name, "type": etype, "qm": qm, "cm": cm, "first_ts": cf[0][0],
            "_frames": frames_s, "_started": started_sec, "_info": info,   # --dump-scenes 용
            "meta": dict(info, frames_in_window=len(frames_s), clip_frames=len(cf), started_sec=round(started_sec, 3),
                         window_sec=[round(frames_s[0][0], 3), round(frames_s[-1][0], 3)], bbox=bbox)}


def dump_scenes(scenes, outdir, a):
    """장면을 프레임 폴더로 저장한다 (opencv 가 없는 서버에서 실행하기 위함). datasets/ 안에는 쓰지 않는다."""
    outdir = Path(outdir)
    if ds_root_inside(outdir, a.datasets_root):
        sys.exit("--dump-scenes 는 datasets/ 안에 쓸 수 없습니다")
    for sc in scenes:
        d = outdir / sc["name"]
        d.mkdir(parents=True, exist_ok=False)
        files = []
        for i, (t, jpg) in enumerate(sc["_frames"]):
            (d / f"{i:04d}.jpg").write_bytes(jpg)
            files.append({"t_sec": t, "file": f"{i:04d}.jpg"})
        info = dict(sc["_info"], prepared={"fps": a.fps, "max_side": a.max_side})
        (d / "scene.json").write_text(json.dumps(
            {"name": sc["name"], "type": sc["type"], "started_sec": sc["_started"], "bbox": sc["meta"]["bbox"],
             "info": info, "frames": files}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"저장: {d} (프레임 {len(files)}장)")


def ds_root_inside(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def load_scene_dirs(root, a):
    """--dump-scenes 로 저장한 폴더에서 장면을 읽는다 (opencv·datasets/ 불필요)."""
    scenes = []
    for sj in sorted(Path(root).glob("*/scene.json")):
        j = json.loads(sj.read_text(encoding="utf-8"))
        frames_s = [(f["t_sec"], (sj.parent / f["file"]).read_bytes()) for f in j["frames"]]
        scenes.append(_scene_from_frames(j["name"], j["type"], frames_s, j["started_sec"], j["bbox"], a, j["info"]))
    if not scenes:
        sys.exit(f"{root} 에 scene.json 이 없습니다")
    return scenes


def load_scenes(a):
    """입력 장면 목록. --scenes 가 없으면 기존 방식(영상 하나/프레임 폴더/demo)의 장면 1개."""
    if a.scenes_dir:
        return load_scene_dirs(a.scenes_dir, a)
    if not a.scenes:
        raw = m.load_frames(a)
        frames = [(ts, m.prep_image(b, a.max_side)) for ts, b in raw]
        qm, cm, first_ts = build_calls(frames, a)
        return [{"name": "single", "type": a.type, "qm": qm, "cm": cm, "first_ts": first_ts,
                 "meta": {"source": a.video or a.frames or ("demo(합성)" if a.demo else None),
                          "frames_loaded": len(frames), "bbox": a.bbox, "bbox_source": "--bbox 고정값"}}]
    root = Path(a.datasets_root)
    scenes = []
    for kind in [x.strip() for x in a.scenes.split(",") if x.strip()]:
        if kind not in SCENE_KINDS:
            sys.exit(f"알 수 없는 장면 종류: {kind} (가능: {', '.join(SCENE_KINDS)})")
        if kind == "sample-fall":
            fixed = m.parse_bbox(a.bbox)
            for s in ds.scan_sample(root):
                if s["type"] != "fall" or not s["id"].endswith("_" + a.sample_camera):
                    continue
                vi = ds.video_info(s["video"])
                st, _en = ds.fall_interval(ds.load_json(s["label"]), fps=vi["fps"])
                pre = m.clip_pre_sec(m.DEFAULT_DWELL_SEC["쓰러짐"])
                w0, w1 = max(st - pre, 0.0), min(st + a.clip_wait_sec, vi["duration_sec"])
                fr = ds.read_frames(s["video"], w0, w1, a.fps, a.max_side)
                scenes.append(_scene_from_frames(
                    s["id"], "쓰러짐", fr, st, fixed, a,
                    {"dataset": "Sample", "video": _rel(s["video"], root), "orig_size": [vi["width"], vi["height"]],
                     "video_fps": round(vi["fps"], 2), "event_time_source": "라벨 fall_start_frame / 영상 fps",
                     "bbox_source": "--bbox 고정값 (Sample 라벨에 대상 bbox 없음, 지연 측정용)"}))
        else:  # sample2-loiter
            for s in ds.scan_sample2(root):
                if s["type"] != "loitering" or a.sample2_view not in s["videos"]:
                    continue
                path = s["videos"][a.sample2_view]
                vi = ds.video_info(path)
                label = ds.load_json(s["label"])
                ev = label["annotations"]["evidence"][a.sample2_view]
                bbox = ds.bbox_norm(ev["obj_bbox"][0], vi["width"], vi["height"])
                # 정답 이벤트 시각이 없다(frame_id fps 미확정). 영상 끝에서 N초 전을 started_at 으로 가정
                st = max(vi["duration_sec"] - a.clip_wait_sec, 0.0)
                pre = m.clip_pre_sec(m.DEFAULT_DWELL_SEC["배회"])
                w0, w1 = max(st - pre, 0.0), vi["duration_sec"]
                fr = ds.read_frames(path, w0, w1, a.fps, a.max_side)
                scenes.append(_scene_from_frames(
                    f"{s['id']}_{a.sample2_view}", "배회", fr, st, bbox, a,
                    {"dataset": "Sample2", "video": _rel(path, root), "orig_size": [vi["width"], vi["height"]],
                     "video_fps": round(vi["fps"], 2),
                     "event_time_source": "[가정] 영상 끝 - N초 (정답 시각 아님, frame_id fps 미확정)",
                     "bbox_source": "근거 obj_bbox 첫 항목(시각 매핑 안 함)"}))
    if not scenes:
        sys.exit("장면을 하나도 찾지 못했습니다 (--datasets-root, --sample-camera, --sample2-view 확인)")
    return scenes


def one_scenario(mode, scenario, cams, rep, endpoints, qm, cm, first_ts, a):
    """1회 실행. 반환: 호출 단위 기록 목록. 시각은 시나리오 시작(t=0) 기준 ms."""
    cfg_q, cfg_c = endpoints
    worker = SerialWorker() if mode == "serial" else None
    t0 = time.perf_counter()
    recs, lock = [], threading.Lock()

    def now_ms():
        return (time.perf_counter() - t0) * 1000

    def go(stage, cam, delay_s):
        time.sleep(delay_s)
        arrive = now_ms()
        cfg, msgs = (cfg_q, qm) if stage == "quick" else (cfg_c, cm)
        prio = a.priority_quick if stage == "quick" else a.priority_clip
        if stage == "quick":
            def call():
                _PRIO.value = prio  # 이 호출을 실행하는 스레드에 적용 (serial 은 작업자 스레드)
                return m.run_stage(cfg, "quick", msgs, a.quick_max_tokens, m.validate_quick, a)
        else:
            def call():
                _PRIO.value = prio
                return m.run_stage(cfg, "clip", msgs, a.clip_max_tokens, m.validate_clip, a, first_ts)
        started = {}

        def timed():
            started["t"] = now_ms()
            return call()

        r = worker.run(timed) if worker else timed()
        done = now_ms()
        rec = {"mode": mode, "scenario": scenario, "cameras": cams, "rep": rep, "camera": cam, "stage": stage,
               "arrive_ms": arrive, "call_start_ms": started["t"], "done_ms": done,
               "wall_ms": done - arrive,                       # 도착~응답 (명세 지연 정의: quick = start 수신~응답)
               "queue_wait_ms": started["t"] - arrive,         # 클라이언트 한 줄 대기 (serial 에서만 0 초과)
               "call_ms": r["latency_ms"], "ttft_ms": r["ttft_ms"], "ok": r["ok"], "attempts": r["attempts"],
               "schema_ok_first": r["schema_ok_first"], "prompt_tokens": r["prompt_tokens"],
               "completion_tokens": r["completion_tokens"], "error": r["error"]}
        with lock:
            recs.append(rec)

    threads = []
    if scenario == "worst":
        for c in range(cams):
            threads.append(threading.Thread(target=go, args=("clip", c, 0.0)))
        for c in range(cams):
            threads.append(threading.Thread(target=go, args=("quick", c, a.quick_offset_sec)))
    else:  # alone
        threads.append(threading.Thread(target=go, args=("quick", 0, 0.0)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if worker:
        worker.close()
    return recs


def stats(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return {}
    return {"n": len(v), "min": min(v), "p50": m.pct(v, 50), "p95": m.pct(v, 95), "max": max(v)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True, help="experiments/E4-1/results/<날짜_시각>_<run-id>/ 폴더 이름에 쓰임 (예: run01)")
    ap.add_argument("--modes", default="serial,concurrent", help=f"{','.join(MODES)} 중 쉼표로")
    ap.add_argument("--cameras", default="1,2,4", help="카메라 대수 (명세 1·2·4)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1", help="serial·concurrent 용 서버 (OpenAI 호환 /v1)")
    ap.add_argument("--quick-base", default=None, help="split 의 quick 전용 서버")
    ap.add_argument("--clip-base", default=None, help="split 의 clip 전용 서버")
    ap.add_argument("--model", default=m.DEFAULT_MODEL)
    ap.add_argument("--key", default=None, help="Authorization Bearer (필요할 때만)")
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--quick-offset-sec", type=float, default=0.3,
                    help="[가정] 워스트 케이스에서 clip 시작 후 quick 이 도착하기까지(초). 명세에 값 없음")
    ap.add_argument("--priority-quick", type=int, default=None,
                    help="quick 요청 본문의 priority (vLLM: 작을수록 먼저). 서버를 --scheduling-policy priority 로 띄워야 의미 있음. 안 주면 보내지 않음")
    ap.add_argument("--serving-note", default=None,
                    help="meta.json 의 serving_image_tag_options 에 적을 글: 런타임(docker/podman)·버전, 이미지 태그, 서버 옵션 (사람이 적음, 러너가 확인하지 않음)")
    ap.add_argument("--quick-note", default=None,
                    help="split 용: quick 서버의 GPU·이미지·서버 옵션을 사람이 적은 글. meta.json 의 server_notes.quick 에 기록 (러너가 확인하지 않음)")
    ap.add_argument("--clip-note", default=None,
                    help="split 용: clip 서버의 GPU·이미지·서버 옵션을 사람이 적은 글. meta.json 의 server_notes.clip 에 기록 (러너가 확인하지 않음)")
    ap.add_argument("--priority-clip", type=int, default=None,
                    help="clip 요청의 priority. 예: quick 0 / clip 10 이면 quick 이 대기열에서 앞선다")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--frames")
    g.add_argument("--video")
    g.add_argument("--demo", action="store_true", help="합성 프레임 (배관 점검용, 결과로 쓰지 않음)")
    ap.add_argument("--scenes", default=None,
                    help=f"datasets/ 장면으로 측정: {','.join(SCENE_KINDS)} (쉼표). 주면 --video/--frames/--demo/--type 은 쓰지 않음")
    ap.add_argument("--dump-scenes", default=None, metavar="DIR",
                    help="--scenes 의 장면을 프레임 폴더로 저장하고 끝낸다 (측정 안 함). opencv 없는 서버용 준비 단계")
    ap.add_argument("--scenes-dir", default=None, metavar="DIR",
                    help="--dump-scenes 로 저장한 폴더로 측정 (opencv·datasets/ 불필요). 프레임 fps·해상도는 저장할 때 값")
    ap.add_argument("--datasets-root", default=str(ROOT / "datasets"), help="datasets/ 위치 (읽기만 함)")
    ap.add_argument("--sample-camera", default="C1", help="sample-fall 에서 쓸 카메라 (장면당 영상 1개, C1~C8)")
    ap.add_argument("--sample2-view", default="c1", help="sample2-loiter 에서 쓸 시점 (c1·c2)")
    ap.add_argument("--fps", type=float, default=2.0)
    ap.add_argument("--max-seconds", type=float, default=40.0, help="--video 에서 읽을 최대 길이(초)")
    ap.add_argument("--clip-frames", type=int, default=8)
    ap.add_argument("--max-side", type=int, default=640)
    ap.add_argument("--bbox", default="0.1,0.2,0.3,0.9")
    ap.add_argument("--type", default="배회", choices=list(m.CLIP_TYPES), help="clip 을 부르는 유형만 (배회·쓰러짐)")
    ap.add_argument("--ir", action="store_true")
    ap.add_argument("--clip-wait-sec", type=float, default=3.0)
    ap.add_argument("--dwell-sec", type=float, default=None)
    ap.add_argument("--quick-max-tokens", type=int, default=120)
    ap.add_argument("--clip-max-tokens", type=int, default=900)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--results-root", default=str(ROOT / "experiments" / "E4-1" / "results"))
    a = ap.parse_args()

    if a.dump_scenes:  # 측정하지 않고 장면만 저장 (결과 폴더를 만들지 않는다)
        if not a.scenes:
            sys.exit("--dump-scenes 는 --scenes 와 같이 씁니다")
        dump_scenes(load_scenes(a), a.dump_scenes, a)
        return
    modes = [x.strip() for x in a.modes.split(",") if x.strip()]
    bad = [x for x in modes if x not in MODES]
    if bad:
        sys.exit(f"알 수 없는 모드: {bad}")
    if "split" in modes and not (a.quick_base and a.clip_base):
        sys.exit("split 모드는 --quick-base 와 --clip-base 가 모두 필요합니다")
    if "split" in modes and not (a.quick_note and a.clip_note):
        print("경고: split 인데 --quick-note/--clip-note 가 없습니다. 서버별 GPU·이미지·옵션이 meta.json 에 남지 않습니다", file=sys.stderr)
    cams_list = [int(x) for x in a.cameras.split(",")]

    outdir = Path(a.results_root) / f"{datetime.now():%Y%m%d_%H%M%S}_{a.run_id}"
    if outdir.exists():
        sys.exit(f"{outdir} 가 이미 있습니다 (기존 폴더는 수정하지 않음)")
    (outdir / "raw").mkdir(parents=True)

    scenes = load_scenes(a)
    for sc in scenes:
        print(f"장면 {sc['name']} ({sc['type']}): {sc['meta']}")

    def cfg(base):
        return {"name": "openai", "base": base, "key": a.key, "model": a.model}

    def endpoints_for(mode):
        if mode == "split":
            return cfg(a.quick_base), cfg(a.clip_base)
        return cfg(a.base), cfg(a.base)

    meta = {  # 명세 8.6 항목. 측정·확인하지 않은 값은 null 로 둔다
        "experiment": "E4-1", "created": datetime.now().isoformat(timespec="seconds"), "spec": "12/09",
        "git_rev": git_rev(), "prompt_version": m.PROMPT_VERSION,
        "model_name": a.model, "model_revision_hash": None, "precision": None,
        "serving_image_tag_options": a.serving_note, "gpu": None, "vram_peak": None, "dataset_version": None,
        "input": {"scenes": [{"name": s["name"], "type": s["type"], **s["meta"]} for s in scenes],
                  "clip_frames": a.clip_frames, "max_side": a.max_side, "ir": a.ir,
                  "fps": a.fps, "clip_wait_sec": a.clip_wait_sec, "dwell_sec": a.dwell_sec},
        "endpoints": {"base": a.base, "quick_base": a.quick_base, "clip_base": a.clip_base},
        "server_notes": {"quick": a.quick_note, "clip": a.clip_note,
                         "note": "split 용. 사람이 적은 글이고 러너가 확인하지 않음. null 이면 적지 않은 것. serial·concurrent 는 serving_image_tag_options 를 씀"},
        "modes": modes, "cameras": cams_list, "repeat": a.repeat, "warmup": a.warmup,
        "priority": {"quick": a.priority_quick, "clip": a.priority_clip,
                     "note": "null 이면 priority 를 보내지 않음. 서버 --scheduling-policy 는 사람이 meta 에 따로 적어야 함"},
        "assumptions": {"quick_offset_sec": a.quick_offset_sec,
                        "note": "카메라당 clip 1건 동시 시작 + quick 1건. 카메라별 이벤트 발생률은 명세에 없어 쓰지 않음"},
        "metrics_location": "raw/*.json (호출 단위), summary.csv",
        "not_measured": ["VRAM", "엔진(YOLO) 동시 가동", "원본 정밀도 여부는 서버 설정 확인 필요"]
                        + ([] if a.priority_quick is not None or a.priority_clip is not None else ["서버 우선순위 스케줄링"]),
    }
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    rows = []

    def add_rows(mode, scenario, cams, scene, recs):
        for stage in ("quick", "clip"):
            rs = [r for r in recs if r["stage"] == stage]
            if not rs:
                continue
            okr = [r for r in rs if r["ok"]]
            row = {"scene": scene, "mode": mode, "scenario": scenario, "cameras": cams, "stage": stage,
                   "n_calls": len(rs), "n_fail": len(rs) - len(okr)}
            for k in ("wall_ms", "queue_wait_ms", "call_ms", "ttft_ms", "prompt_tokens", "completion_tokens"):
                for sk, sv in stats([r[k] for r in okr]).items():
                    row[f"{k}_{sk}"] = round(sv, 1) if sk != "n" else sv
            rows.append(row)
            print(f"[{scene[:18]:<18}{mode:<10}{scenario:<6} cam{cams}] {stage:<5} n={len(rs)} 실패={len(rs) - len(okr)} "
                  f"wall p50={row.get('wall_ms_p50')} p95={row.get('wall_ms_p95')} ms, "
                  f"한줄대기 p50={row.get('queue_wait_ms_p50')} ms")

    for mode in modes:
        eps = endpoints_for(mode)
        s0 = scenes[0]
        for _ in range(a.warmup):  # 콜드 스타트 제외, 결과에 안 넣음
            one_scenario(mode, "alone", 1, 0, eps, s0["qm"], s0["cm"], s0["first_ts"], a)
            one_scenario(mode, "worst", 1, 0, eps, s0["qm"], s0["cm"], s0["first_ts"], a)
        plan = [("alone", 1)] + [("worst", c) for c in cams_list]
        for scenario, cams in plan:
            pooled = []
            for sc in scenes:
                recs = []
                for rep in range(1, a.repeat + 1):
                    recs += one_scenario(mode, scenario, cams, rep, eps, sc["qm"], sc["cm"], sc["first_ts"], a)
                for r in recs:
                    r["scene"] = sc["name"]
                (outdir / "raw" / f"{mode}_{scenario}_cam{cams}_{sc['name']}.json").write_text(
                    json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
                add_rows(mode, scenario, cams, sc["name"], recs)
                pooled += recs
            if len(scenes) > 1:
                add_rows(mode, scenario, cams, "ALL", pooled)

    first = ("scene", "mode", "scenario", "cameras", "stage", "n_calls", "n_fail")
    cols = sorted({k for r in rows for k in r}, key=lambda k: (first.index(k) if k in first else len(first), k))
    with open(outdir / "summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"\n저장: {outdir}")
    if a.demo:
        print("! --demo(합성 프레임) 실행이라 지연 수치를 결과로 쓰면 안 됩니다.")
    if a.repeat < 20:
        print(f"* repeat={a.repeat} 이라 p95 는 사실상 최댓값에 가깝습니다.")


if __name__ == "__main__":
    main()
