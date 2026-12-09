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

mock/qwen3mock_split.py 의 프롬프트·검증·호출 함수를 import 해서 쓴다 (mock 은 수정하지 않음).
실행 한 번 = results/E4/<날짜_시각>_<run-id>/ 폴더 하나 (meta.json, raw/*.json, summary.csv). 기존 폴더는 건드리지 않는다.

사용 예 (SSH 터널을 연 뒤)
  python experiments/E4/e4_1_latency.py --run-id run01 --video clip.mp4 --type 배회 \\
      --modes serial,concurrent --base http://127.0.0.1:11435/v1 --model qwen3-vl:4b-instruct
  python experiments/E4/e4_1_latency.py --run-id run02 --video clip.mp4 --type 배회 \\
      --modes split --quick-base http://127.0.0.1:11435/v1 --clip-base http://127.0.0.1:11437/v1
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
sys.path.insert(0, str(ROOT / "mock"))
import qwen3mock_split as m  # noqa: E402  (공용 도구, 수정하지 않고 import)

MODES = ("serial", "concurrent", "split")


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
        if stage == "quick":
            def call():
                return m.run_stage(cfg, "quick", msgs, a.quick_max_tokens, m.validate_quick, a)
        else:
            def call():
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
    ap.add_argument("--run-id", required=True, help="results/E4/<날짜_시각>_<run-id>/ 폴더 이름에 쓰임 (예: run01)")
    ap.add_argument("--modes", default="serial,concurrent", help=f"{','.join(MODES)} 중 쉼표로")
    ap.add_argument("--cameras", default="1,2,4", help="카메라 대수 (명세 1·2·4)")
    ap.add_argument("--base", default="http://127.0.0.1:11435/v1", help="serial·concurrent 용 서버 (OpenAI 호환 /v1)")
    ap.add_argument("--quick-base", default=None, help="split 의 quick 전용 서버")
    ap.add_argument("--clip-base", default=None, help="split 의 clip 전용 서버")
    ap.add_argument("--model", default=m.DEFAULT_MODEL)
    ap.add_argument("--key", default=None, help="Authorization Bearer (필요할 때만)")
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--quick-offset-sec", type=float, default=0.3,
                    help="[가정] 워스트 케이스에서 clip 시작 후 quick 이 도착하기까지(초). 명세에 값 없음")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--frames")
    g.add_argument("--video")
    g.add_argument("--demo", action="store_true", help="합성 프레임 (배관 점검용, 결과로 쓰지 않음)")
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
    ap.add_argument("--results-root", default=str(ROOT / "results" / "E4"))
    a = ap.parse_args()

    modes = [x.strip() for x in a.modes.split(",") if x.strip()]
    bad = [x for x in modes if x not in MODES]
    if bad:
        sys.exit(f"알 수 없는 모드: {bad}")
    if "split" in modes and not (a.quick_base and a.clip_base):
        sys.exit("split 모드는 --quick-base 와 --clip-base 가 모두 필요합니다")
    cams_list = [int(x) for x in a.cameras.split(",")]

    outdir = Path(a.results_root) / f"{datetime.now():%Y%m%d_%H%M%S}_{a.run_id}"
    if outdir.exists():
        sys.exit(f"{outdir} 가 이미 있습니다 (기존 폴더는 수정하지 않음)")
    (outdir / "raw").mkdir(parents=True)

    raw = m.load_frames(a)
    frames = [(ts, m.prep_image(b, a.max_side)) for ts, b in raw]
    qm, cm, first_ts = build_calls(frames, a)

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
        "serving_image_tag_options": None, "gpu": None, "vram_peak": None, "dataset_version": None,
        "input": {"source": a.video or a.frames or ("demo(합성)" if a.demo else None), "frames_loaded": len(frames),
                  "clip_frames": a.clip_frames, "max_side": a.max_side, "type": a.type, "ir": a.ir,
                  "fps": a.fps, "clip_wait_sec": a.clip_wait_sec, "dwell_sec": a.dwell_sec},
        "endpoints": {"base": a.base, "quick_base": a.quick_base, "clip_base": a.clip_base},
        "modes": modes, "cameras": cams_list, "repeat": a.repeat, "warmup": a.warmup,
        "assumptions": {"quick_offset_sec": a.quick_offset_sec,
                        "note": "카메라당 clip 1건 동시 시작 + quick 1건. 카메라별 이벤트 발생률은 명세에 없어 쓰지 않음"},
        "metrics_location": "raw/*.json (호출 단위), summary.csv",
        "not_measured": ["VRAM", "엔진(YOLO) 동시 가동", "서버 우선순위 스케줄링", "원본 정밀도 여부는 서버 설정 확인 필요"],
    }
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    rows = []
    for mode in modes:
        eps = endpoints_for(mode)
        for _ in range(a.warmup):  # 콜드 스타트 제외, 결과에 안 넣음
            one_scenario(mode, "alone", 1, 0, eps, qm, cm, first_ts, a)
            one_scenario(mode, "worst", 1, 0, eps, qm, cm, first_ts, a)
        plan = [("alone", 1)] + [("worst", c) for c in cams_list]
        for scenario, cams in plan:
            allrecs = []
            for rep in range(1, a.repeat + 1):
                allrecs += one_scenario(mode, scenario, cams, rep, eps, qm, cm, first_ts, a)
            (outdir / "raw" / f"{mode}_{scenario}_cam{cams}.json").write_text(
                json.dumps(allrecs, ensure_ascii=False, indent=2), encoding="utf-8")
            for stage in ("quick", "clip"):
                rs = [r for r in allrecs if r["stage"] == stage]
                if not rs:
                    continue
                okr = [r for r in rs if r["ok"]]
                row = {"mode": mode, "scenario": scenario, "cameras": cams, "stage": stage,
                       "n_calls": len(rs), "n_fail": len(rs) - len(okr)}
                for k in ("wall_ms", "queue_wait_ms", "call_ms", "ttft_ms"):
                    for sk, sv in stats([r[k] for r in okr]).items():
                        row[f"{k}_{sk}"] = round(sv, 1) if sk != "n" else sv
                rows.append(row)
                print(f"[{mode:<10}{scenario:<6} cam{cams}] {stage:<5} n={len(rs)} 실패={len(rs) - len(okr)} "
                      f"wall p50={row.get('wall_ms_p50')} p95={row.get('wall_ms_p95')} ms, "
                      f"한줄대기 p50={row.get('queue_wait_ms_p50')} ms")

    cols = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("mode", "scenario", "cameras", "stage",
                                                                         "n_calls", "n_fail"), k))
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
