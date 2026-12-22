#!/usr/bin/env python3
"""experiments/E7/e7_runner.py - E7: 구간 길이 N 과 시작점 상한에 따른 clip 정확도와 판정 완료 시간

기준: 12/09 명세. 구간 = [max(entered_at-10초, started_at-상한), started_at+N초]. N = 3/5/10, 상한 = 20/30/60.
재판단은 기본 끔이고 여기서는 구현하지 않는다(attempt 는 항상 1). 합격선은 미정이라 판정하지 않고 분자/분모만 적는다.

E0-1 러너(experiments/E0-1/e0_1_runner.py)의 입력 로더·요청 조립·판정을 그대로 import 해 쓴다. N 은 그 러너의 window_sec,
시작점 상한은 실행하는 동안만 core.clip_pre_sec 를 바꿔 넣는다(vlm/ 파일은 고치지 않음). clip 은 배회·쓰러짐만이라 침입은 빠진다.
quick 은 E0-1 판정 함수에 묶여 함께 불리지만 E7 집계에는 쓰지 않는다. 정확도는 clip 의 is_false_positive 만 본다(quick 대체 없음).

판정 완료 시간 = N초(녹화 대기) + clip 모델 호출 시간(재시도 포함). 녹화 반영 지연, Playback 수신, 프레임 추출 시간은 들어 있지 않다.

모델 입력(구간)이 같은 조합은 한 번만 부르고 결과를 함께 쓴다(summary.csv 의 reused=True). 영상이 started_at+N 보다 짧으면
truncated=True 로 적고, 조합 비교 표는 모든 조합에서 잘리지 않은 이벤트만 쓴다.

E0-1 러너의 인자를 그대로 쓰되 --window-sec 대신 --n-list 를 쓰고, --queue·--resume 은 지원하지 않는다.
  --plan 은 모델을 부르지 않고 조합별 구간(잘림·서로 다른 입력 수)만 출력한다.
  --mock 은 모델 호출만 가짜로 바꿔 배관을 본다. mock 결과는 결과가 아니다.
  --label-fps auto 를 쓴다: 근거 frame_id 의 기준이 시점마다 30fps·15fps 로 섞여 있어 시점별로 판정하고, 못 하는 시점은 제외한다.

사용 예
  python experiments/E7/e7_runner.py --plan --label-fps auto
  python experiments/E7/e7_runner.py --run-id e7-mock01 --mock --label-fps auto
  python experiments/E7/e7_runner.py --run-id e7-run01 --model qwen3-vl-4b --label-fps auto --dwell-sec <값> --gpu 0
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "E0-1"))
import cctv_loader  # noqa: E402
import e0_1_runner as e01  # noqa: E402
import prompts  # noqa: E402
from vlm import contract, core, dataset  # noqa: E402

N_LIST = "3,5,10"      # 명세 E7 비교 값
CAP_LIST = "20,30,60"  # 명세 E7 비교 값
SUMMARY_COLS = ["event_id", "rep", "source", "type", "truth", "n_sec", "pre_cap_sec", "dwell_sec", "started_sec",
                "video_sec", "window_start_sec", "window_end_sec", "pre_sec", "post_sec", "truncated", "input_id",
                "reused", "clip_http", "clip_is_false_positive", "clip_dispatch_needed", "clip_needs_more_frames",
                "clip_confidence", "frames_sent", "bbox_frames", "clip_latency_ms", "done_sec", "error", "note"]


def int_list(text):
    try:
        out = [int(x) for x in str(text).split(",") if x.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f"쉼표로 나눈 정수 목록이어야 합니다: {text!r}")
    if not out or min(out) <= 0 or len(set(out)) != len(out):
        raise argparse.ArgumentTypeError(f"겹치지 않는 양의 정수가 하나 이상 있어야 합니다: {text!r}")
    return out


def build_parser():
    ap = e01.build_parser()
    ap.description = __doc__
    ap.set_defaults(results_root=str(ROOT / "experiments" / "E7" / "results"))
    ap.add_argument("--n-list", type=int_list, default=int_list(N_LIST), help=f"N초 목록 (기본 {N_LIST})")
    ap.add_argument("--cap-list", type=int_list, default=int_list(CAP_LIST), help=f"시작점 상한 초 목록 (기본 {CAP_LIST})")
    ap.add_argument("--plan", action="store_true", help="모델을 부르지 않고 조합별 구간만 출력(저장하지 않음)")
    return ap


def check_args(a):
    miss = []
    if a.label_fps is None:
        miss.append("--label-fps")
    if not a.plan:
        if not a.run_id:
            miss.append("--run-id")
        if not a.mock and not a.model:
            miss.append("--model (--mock 이면 생략 가능)")
    if a.dataset == "cctv" and not a.cctv_root:
        miss.append("--cctv-root")
    if a.repeat < 1:
        miss.append("--repeat 는 1 이상")
    bad = [n for n, v in (("--window-sec (--n-list 를 쓰세요)", a.window_sec), ("--queue", a.queue),
                          ("--resume", a.resume)) if v is not None]
    return miss, bad


def load_events(a):
    """clip 대상(배회·쓰러짐)만. 반환 (이벤트, 제외 목록). 이벤트에 dur(영상 길이)·dwell 을 붙인다."""
    if a.dataset == "cctv":
        evs, skipped = cctv_loader.events(a.cctv_root, a.cctv_split, a.label_fps, a.video_cache, a.limit,
                                          forbidden=[ROOT / "datasets", a.datasets_root, a.cctv_root])
    else:
        evs, skipped = e01.sample2_events(a.datasets_root, a.label_fps)
    if a.extra_csv:
        evs += e01.extra_events(a.extra_csv, a.datasets_root)
    out = []
    for ev in evs:
        if ev["type"] not in contract.CLIP_TYPES_EN:
            skipped.append({"event_id": ev["event_id"], "reason": "clip 대상 아님(침입·이탈)"})
            continue
        try:
            dur = dataset.video_info(ev["video"])["duration_sec"]
        except FileNotFoundError:
            skipped.append({"event_id": ev["event_id"], "reason": f"영상을 열 수 없음: {ev['video']}"})
            continue
        if not 0 <= ev["started_sec"] < dur:
            skipped.append({"event_id": ev["event_id"],
                            "reason": f"started_sec 이 영상 길이 밖: {ev['started_sec']:.1f}s / {dur:.1f}s"})
            continue
        ko = contract.TYPE_EN_TO_KO[ev["type"]]
        dwell = a.dwell_sec if a.dwell_sec is not None else core.DEFAULT_DWELL_SEC[ko]
        out.append(dict(ev, dur=dur, dwell=dwell))
    return out, skipped


def pre_sec(dwell, cap):
    """시작 = max(entered_at-10초, started_at-상한) -> started_at 보다 이만큼 앞 (entered_at = started_at - 체류)."""
    return min(dwell + 10.0, float(cap))


def window(ev, n, cap):
    """실제로 읽히는 구간. 영상 앞뒤를 넘는 부분은 잘린다."""
    t0 = ev["started_sec"]
    start = max(t0 - pre_sec(ev["dwell"], cap), 0.0)
    end = min(t0 + n, ev["dur"])
    return {"start": round(start, 3), "end": round(end, 3), "truncated": t0 + n > ev["dur"] + 1e-6}


def plan_text(evs, skipped, n_list, cap_list):
    P = [f"clip 대상 이벤트 {len(evs)}건, 제외 {len(skipped)}건 (모델 호출 없음)", "",
         "| N | 상한 | 뒤가 잘리는 이벤트 |", "|---|---|---|"]
    for n in n_list:
        for cap in cap_list:
            P.append(f"| {n} | {cap} | {sum(window(e, n, cap)['truncated'] for e in evs)}/{len(evs)} |")
    P += ["", "| 비교 | 구간이 실제로 다른 이벤트 (N = 첫 값) |", "|---|---|"]
    for x, y in zip(cap_list, cap_list[1:]):
        d = sum(window(e, n_list[0], x) != window(e, n_list[0], y) for e in evs)
        P.append(f"| 상한 {x} vs {y} | {d}/{len(evs)} |")
    for x, y in zip(n_list, n_list[1:]):
        d = sum(window(e, x, cap_list[0])["end"] != window(e, y, cap_list[0])["end"] for e in evs)
        P.append(f"| N {x} vs {y} | {d}/{len(evs)} |")
    for s in skipped:
        if "clip 대상 아님" not in s["reason"]:
            P.append(f"- 제외: {s['event_id']} ({s['reason']})")
    return "\n".join(P)


def judge_combo(ev, a, cfg, n, cap):
    """E0-1 의 judge_event 를 N·상한만 바꿔 부른다. core.clip_pre_sec 는 끝나면 되돌린다."""
    args = argparse.Namespace(**{**vars(a), "window_sec": float(n), "dwell_sec": ev["dwell"]})
    orig = core.clip_pre_sec
    core.clip_pre_sec = lambda dwell: pre_sec(dwell, cap)
    try:
        return e01.judge_event(ev, args, cfg)
    except Exception as e:  # 한 이벤트의 실패가 전체를 멈추지 않게
        return [{"stage": "clip", "http": None, "error": f"{type(e).__name__}: {e}"}]
    finally:
        core.clip_pre_sec = orig


def make_row(ev, rep, n, cap, w, input_id, reused, calls):
    c = next((x for x in calls if x["stage"] == "clip"), None)
    resp = c["response"] if c and c.get("http") == 200 else {}
    lat = resp.get("meta", {}).get("latency_ms")
    err = ""
    if not resp:
        bad = c or (calls[0] if calls else {})
        err = str(bad.get("error") or bad.get("response", {}).get("error") or "clip 호출 없음")
    nz = lambda x: "" if x is None else x  # noqa: E731
    t0 = ev["started_sec"]
    return {"event_id": ev["event_id"], "rep": rep, "source": ev["source"], "type": ev["type"], "truth": ev["truth"],
            "n_sec": n, "pre_cap_sec": cap, "dwell_sec": ev["dwell"], "started_sec": round(t0, 3),
            "video_sec": round(ev["dur"], 3), "window_start_sec": w["start"], "window_end_sec": w["end"],
            "pre_sec": round(t0 - w["start"], 3), "post_sec": round(w["end"] - t0, 3), "truncated": w["truncated"],
            "input_id": input_id, "reused": reused, "clip_http": nz(c.get("http") if c else None),
            "clip_is_false_positive": nz(resp.get("is_false_positive")),
            "clip_dispatch_needed": nz(resp.get("dispatch_needed")),
            "clip_needs_more_frames": nz(resp.get("needs_more_frames")),
            "clip_confidence": nz(resp.get("confidence")),
            "frames_sent": nz(c.get("frames_sent") if c else None),
            "bbox_frames": nz(c.get("bbox_frames") if c else None),
            "clip_latency_ms": nz(lat), "done_sec": "" if lat is None else round(n + lat / 1000, 3),
            "error": err, "note": ev["note"]}


def pct(values, q):
    """nearest-rank 백분위. 값이 없으면 '-'."""
    if not values:
        return "-"
    s = sorted(values)
    return s[max(math.ceil(q / 100 * len(s)) - 1, 0)]


def table(rows, n_list, cap_list):
    P = ["| 유형 | N | 상한 | 이벤트 | 뒤 잘림 | 판정 실패 | 오탐 제거율 | VLM 미탐률 | clip 지연 p50/p95 ms (n) | 판정 완료 p50/p95 초 |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for t in contract.CLIP_TYPES_EN:
        for n in n_list:
            for cap in cap_list:
                g = [r for r in rows if r["type"] == t and r["n_sec"] == n and r["pre_cap_sec"] == cap]
                if not g:
                    continue
                first = [r for r in g if r["rep"] == 1]  # 정확도는 1회차만, 지연은 전체 회차
                gf = [r for r in first if r["truth"] == "오탐"]
                gt = [r for r in first if r["truth"] == "진짜"]
                lat = [r["clip_latency_ms"] for r in g if r["clip_latency_ms"] != ""]
                done = [r["done_sec"] for r in g if r["done_sec"] != ""]
                P.append(f"| {contract.TYPE_EN_TO_KO[t]} | {n} | {cap} | {len(first)} | "
                         f"{sum(r['truncated'] for r in first)} | {sum(r['clip_is_false_positive'] == '' for r in first)} | "
                         f"{e01.rate(sum(r['clip_is_false_positive'] is True for r in gf), len(gf))} | "
                         f"{e01.rate(sum(r['clip_is_false_positive'] is True for r in gt), len(gt))} | "
                         f"{pct(lat, 50)}/{pct(lat, 95)} ({len(lat)}) | {pct(done, 50)}/{pct(done, 95)} |")
    return P


def summarize(rows, skipped, n_list, cap_list, mock):
    P = ["E7 집계 (라벨 bbox 입력 기준). 합격선 미정이라 판정하지 않음. 판정 실패는 분모에만 포함."]
    if mock:
        P.append("※ --mock: 모델 응답과 지연이 가짜다. 아래 숫자는 배관 확인용이며 결과가 아니다.")
    cut = {r["event_id"] for r in rows if r["truncated"]}
    common = [r for r in rows if r["event_id"] not in cut]
    P += ["", f"## 조합 비교: 모든 조합에서 잘리지 않은 이벤트 {len({r['event_id'] for r in common})}건"]
    P += table(common, n_list, cap_list) if common else ["해당 이벤트 없음"]
    P += ["", f"## 전체 {len({r['event_id'] for r in rows})}건 (잘린 이벤트 {len(cut)}건 포함, 조합끼리 비교하지 말 것)"]
    P += table(rows, n_list, cap_list)
    P += ["", "판정 완료 = N초 + clip 모델 호출 시간. 녹화 반영 지연·Playback·프레임 추출은 빠져 있다.",
          f"실제 호출 {sum(not r['reused'] for r in rows)}건, 입력이 같아 재사용 {sum(r['reused'] for r in rows)}건."]
    other = [s for s in skipped if "clip 대상 아님" not in s["reason"]]
    P.append(f"제외: clip 대상 아님 {len(skipped) - len(other)}건, 그 밖 {len(other)}건(목록은 meta.json)")
    return "\n".join(P)


def run(a):
    prompts.apply(a.prompt_version)
    evs, skipped = load_events(a)
    if a.plan:
        print(plan_text(evs, skipped, a.n_list, a.cap_list))
        return 0
    if not evs:
        sys.exit("clip 대상 이벤트가 없습니다: " + "; ".join(f"{s['event_id']} ({s['reason']})" for s in skipped[:10]))
    core.call_vlm = e01.mock_call_vlm if a.mock else e01.REAL_CALL_VLM
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}
    out = Path(a.results_root) / f"{datetime.now().strftime('%Y-%m-%d_%H%M')}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다
    combos = [(n, cap) for n in a.n_list for cap in a.cap_list]
    rows, t_start, streak = [], time.time(), 0
    with open(out / "calls.jsonl", "w", encoding="utf-8") as f:
        for rep in range(1, a.repeat + 1):
            for i, ev in enumerate(evs):
                seen = {}  # 구간 -> (input_id, calls)
                k = (i + rep - 1) % len(combos)  # 호출 순서를 돌려 캐시 효과가 한 조합에 몰리지 않게
                for n, cap in combos[k:] + combos[:k]:
                    w = window(ev, n, cap)
                    key = (w["start"], w["end"])
                    reused = key in seen
                    if not reused:
                        seen[key] = (f"w{len(seen) + 1}", judge_combo(ev, a, cfg, n, cap))
                        http = [c.get("http") for c in seen[key][1]]
                        streak = streak + 1 if any(h in e01.TRANSIENT for h in http) else 0
                    input_id, calls = seen[key]
                    rows.append(make_row(ev, rep, n, cap, w, input_id, reused, calls))
                    f.write(json.dumps({"event_id": ev["event_id"], "rep": rep, "n_sec": n, "pre_cap_sec": cap,
                                        "input_id": input_id, "reused": reused,
                                        "calls": None if reused else calls}, ensure_ascii=False) + "\n")
                    f.flush()
                    if a.max_consecutive_fail and streak >= a.max_consecutive_fail:
                        print(f"중단: 연결 실패(503·504)가 {streak}건 연속. {out} 에는 calls.jsonl 만 남습니다(이어하기 없음).")
                        return 3
                print(f"[rep {rep}] {ev['event_id']}: 조합 {len(combos)}개, 실제 호출 {len(seen)}건")

    with open(out / "summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=SUMMARY_COLS)
        wr.writeheader()
        wr.writerows(sorted(rows, key=lambda r: (r["rep"], r["event_id"], r["n_sec"], r["pre_cap_sec"])))
    text = summarize(rows, skipped, a.n_list, a.cap_list, a.mock)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    meta = {"experiment": "E7", "run_id": a.run_id, "mock": a.mock, "git_rev": e01.git_rev(),
            "input_kind": "라벨 bbox 입력 기준(이상적 입력)", "model": cfg["model"], "base": a.base,
            "model_revision": a.model_revision, "precision": a.precision, "serving_image": a.serving_image,
            "serving_note": a.serving_note, "gpu": a.gpu, "prompt_version": core.PROMPT_VERSION,
            "datasets": ["Sample2" if a.dataset == "sample2" else f"cctv-{a.cctv_split}"]
                        + (["extra-csv"] if a.extra_csv else []),
            "dataset_version": (e01.dataset_fingerprint(a.datasets_root) if a.dataset == "sample2"
                                else cctv_loader.fingerprint(a.cctv_root, a.cctv_split)),
            "label_fps": a.label_fps,
            "label_fps_note": ("auto: 시점마다 근거 문장의 프레임 범위로 영상 fps 또는 그 절반을 판정, 못 하는 시점은 제외(명세에 없는 방법). "
                               if a.label_fps == "auto" else "모든 시점에 같은 값을 씀(시점마다 기준이 섞여 있어 일부 시각이 틀릴 수 있음). ")
                              + "frame_id 의 fps 는 제공처 문서로 확인하지 못함. started_at 위치에만 사용, 정답 시각 아님",
            "n_list": a.n_list, "pre_cap_list": a.cap_list, "dwell_sec": a.dwell_sec,
            "dwell_note": "라벨에 체류 시간이 없다. 없으면 core 의 유형별 기본값(규칙 값 아님)",
            "rejudge": "끔(구현하지 않음, attempt=1)", "clip_frames": a.clip_frames, "fps": a.fps,
            "max_side": a.max_side, "tol_sec": a.tol_sec, "limit": a.limit,
            "max_tokens": {"quick": a.quick_max_tokens, "clip": a.clip_max_tokens}, "timeout": a.timeout,
            "done_sec_definition": "N + clip 모델 호출 시간(재시도 포함). 녹화 반영 지연·Playback·프레임 추출 제외",
            "repeat": a.repeat, "n_events": len(evs), "n_rows": len(rows), "skipped": skipped,
            "elapsed_sec": round(time.time() - t_start, 1), "note": "합격선 미정이라 판정하지 않음"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")
    return 0


def main():
    ap = build_parser()
    a = ap.parse_args()
    miss, bad = check_args(a)
    if bad:
        ap.error("E7 에서 쓰지 않는 인자: " + ", ".join(bad))
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    sys.exit(run(a))


if __name__ == "__main__":
    main()
