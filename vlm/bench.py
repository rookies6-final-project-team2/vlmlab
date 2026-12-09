#!/usr/bin/env python3
"""vlm/bench.py - 영상 여러 개 일괄 측정 + 호출마다 프레임 변경 + 출력 스키마(full/slim) 비교  (12/09 명세 반영)

vlm/core.py 를 import 해서 씁니다. 레포 루트에서 `python -m vlm.bench ...` 로 실행합니다.
12/09 명세: quick 은 모든 이벤트, clip 은 배회·쓰러짐만(이벤트 1건 단위 평면 응답), 침입·이탈은 quick + appearance(출동 1건당 1회).

v1 대비 추가
  --video-dir DIR   폴더의 영상 전부를 차례로 측정 (파일명 앞 글자로 유형 자동 지정, 아래 --types)
  --vary-frames     호출(반복)마다 영상의 다른 구간·다른 프레임을 보냄 -> Ollama 입력 캐시 효과를 뺌
  --schema both     같은 프레임에 full 스키마와 slim 스키마(출력 토큰 축소)를 둘 다 호출해
                    지연·출력 토큰과 판정 일치율(dispatch_needed, is_false_positive)을 비교

사용 예 (노트북 PowerShell, SSH 터널로 quick=11435, clip=11437 이 열려 있는 상태)
  python -m vlm.bench run --video-dir D:\\gpu_test\\clips --repeat 10 --vary-frames ^
      --schema both --overlap-quick 5 --quick-host 127.0.0.1:11435 --clip-host 127.0.0.1:11437
  python -m vlm.bench run --video D:\\gpu_test\\clips\\bl_e0272.mp4 --type 침입 --repeat 10 --vary-frames ...   # quick + appearance
  python -m vlm.bench run --video D:\\gpu_test\\clips\\fall_01.mp4 --type 쓰러짐 --dwell-sec 2 --schema both ...  # quick + clip
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

try:
    from vlm import core as m
except ImportError:
    sys.exit("레포 루트에서 `python -m vlm.bench ...` 로 실행하세요 (vlm/core.py 를 import 합니다)")

# 파일명 앞 글자 -> 유형 (라벨 데이터셋 접두어). 모르면 --type 기본값.
TYPE_BY_PREFIX = {"lo": "배회", "fp": "배회", "bl": "침입", "ab": "침입", "fall": "쓰러짐", "fd": "쓰러짐"}

CLIP_SCHEMA_SLIM = """{
  "summary": "한 줄 요약(30자 이내)",
  "description": "상황 설명(60자 이내)",
  "action": "행동 한 문장(20자 이내)",
  "is_false_positive": true 또는 false,
  "reasons": ["근거(20자 이내)", "근거(20자 이내)"],
  "appearance": "출동이 필요하면 짧은 인상착의(옷 종류·소지품·체형만, 얼굴·나이·성별·신원 추정 금지), 아니면 null",
  "dispatch_needed": true 또는 false,
  "confidence": 0~1 숫자,
  "needs_more_frames": true 또는 false,
  "timeline": [{"t_sec": 클립 기준 상대 초(숫자), "note": "10자 이내"}]
}
timeline 은 최대 3개만 쓰세요."""


# --------------------------------------------------------------------------- 스키마별 프롬프트 / 검증
def build_clip2(frames, bbox, is_ir, ev, etype, schema_name, started_rel):
    """split 의 build_clip 과 같은 프롬프트에 스키마만 바꾼다 (slim 이면 간결하게 쓰라는 한 줄 추가)."""
    slim = schema_name == "slim"
    return m.build_clip(frames, bbox, is_ir, ev, etype, started_rel=started_rel,
                        schema=CLIP_SCHEMA_SLIM if slim else m.CLIP_SCHEMA, concise=slim)


VALIDATORS = {"full": m.validate_clip, "slim": m.validate_clip}  # 필드는 같고 길이만 다름


# --------------------------------------------------------------------------- 프레임 선택
def pick_window(frames, a, i):
    """--vary-frames 이면 반복 i 마다 영상의 다른 구간(창)을 고른다. 아니면 전체."""
    n = len(frames)
    if not a.vary_frames:
        return frames
    w = min(n, a.clip_window)
    span = n - w
    s = (i * 7) % (span + 1) if span > 0 else 0
    return frames[s:s + w]


def pick_clip_frames(frames, a, i):
    """12/09 구간(started_at 앞 min(dwell+10,30)초 ~ started_at+N초)만큼 잘라 clip 프레임을 균등 추출.
    반환: (프레임, started_at 의 클립 기준 상대 초)"""
    win, started_rel = m.pick_clip_window(pick_window(frames, a, i), a)
    return m.uniform_sample(win, a.clip_frames), started_rel


# --------------------------------------------------------------------------- 측정
def measure(a, frames, cfg_q, cfg_c):
    """배회·쓰러짐: quick + clip(full/slim). 침입·이탈: quick + appearance(출동 확정 가정, 이벤트 --dispatch-events 개)."""
    bbox = m.parse_bbox(a.bbox)
    ev = "evt-mock-1"
    use_clip = a.type in m.CLIP_TYPES
    use_app = a.type in m.APPEARANCE_TYPES and not a.no_appearance
    schemas = (["full", "slim"] if a.schema == "both" else [a.schema]) if use_clip else []
    eids = [f"evt-mock-{k + 1}" for k in range(a.dispatch_events)]

    def prep(i):
        qf = pick_window(frames, a, i)
        qm = m.build_quick([qf[len(qf) // 3]], bbox, a.ir, ev)  # quick 은 규칙 충족 시점 부근 1장
        cf, cms, am = None, {}, None
        if use_clip:
            cf, started_rel = pick_clip_frames(frames, a, i)
            cms = {s: build_clip2(cf, bbox, a.ir, ev, a.type, s, started_rel) for s in schemas}
        if use_app:
            af = m.uniform_sample(qf[len(qf) // 3:] or qf, a.appearance_frames)
            am = m.build_appearance(af, bbox, a.ir, "dsp-mock-1", eids, a.type)
        return cf, qm, cms, am

    def do_q(qm):
        return m.run_stage(cfg_q, "quick", qm, a.quick_max_tokens, m.validate_quick, a)

    def do_c(cf, cm, s):
        return m.run_stage(cfg_c, "clip", cm, a.clip_max_tokens, VALIDATORS[s], a, cf[0][0])

    def do_a(am):
        return m.run_stage(cfg_c, "appearance", am, a.appearance_max_tokens, m.validate_appearance(eids), a)

    cold = None
    for w in range(a.warmup):
        cf, qm, cms, am = prep(1000 + w)
        r = do_q(qm)
        if w == 0:
            cold = r["latency_ms"] or None
        for s in schemas:
            do_c(cf, cms[s], s)
        if am:
            do_a(am)

    runs, ovl = [], []
    for i in range(a.repeat):
        cf, qm, cms, am = prep(i)
        run = {"i": i + 1, "type": a.type, "quick": do_q(qm)}
        if use_clip:
            order = schemas if i % 2 == 0 else schemas[::-1]  # 순서 편향을 줄이려고 번갈아 호출
            run["clip"] = {s: do_c(cf, cms[s], s) for s in order}
        if am:
            run["appearance"] = do_a(am)  # 출동 확정 시각 기준 지연 = 호출 시간
        runs.append(run)

    if a.overlap_quick > 0 and use_clip:  # clip(첫 스키마)이 도는 중에 quick 을 겹쳐 보냄
        s0 = schemas[0]
        for i in range(a.repeat):
            cf, qm0, cms, _ = prep(i)
            done, holder = threading.Event(), {}

            def worker():
                holder["c"] = do_c(cf, cms[s0], s0)
                done.set()

            th = threading.Thread(target=worker)
            th.start()
            time.sleep(a.overlap_offset)
            for k in range(a.overlap_quick):
                overlapped = not done.is_set()
                qk = (m.build_quick([frames[(i * 11 + k * 3 + 5) % len(frames)]], bbox, a.ir, ev)
                      if a.vary_frames else qm0)
                rq = do_q(qk)
                rq["overlapped"] = overlapped
                ovl.append(rq)
            th.join()
    return {"cold_start_ms": cold, "schemas": schemas, "runs": runs, "overlap_quick": ovl}


def stats(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return None
    return {"n": len(v), "min": min(v), "p50": m.pct(v, 50), "p95": m.pct(v, 95), "max": max(v)}


def fp_tuple(res):
    return (res or {}).get("is_false_positive")


def summarize2(res, a):
    runs, schemas = res["runs"], res["schemas"]
    out = {"n_runs": len(runs), "cold_start_ms": res["cold_start_ms"], "schemas": schemas,
           "quick_ms": stats([r["quick"]["latency_ms"] for r in runs if r["quick"]["ok"]]),
           "quick_ttft_ms": stats([r["quick"]["ttft_ms"] for r in runs if r["quick"]["ok"]]),
           "quick_fail": sum(1 for r in runs if not r["quick"]["ok"]),
           "overlap_quick_ms": stats([r["latency_ms"] for r in res["overlap_quick"]
                                      if r.get("overlapped") and r["ok"]]),
           "overlap_quick_total": len(res["overlap_quick"]),
           "clip": {}, "appearance": None}
    if runs and "appearance" in runs[0]:
        ap_ = [r["appearance"] for r in runs]
        ok_ = [c for c in ap_ if c["ok"]]
        out["appearance"] = {"call_ms": stats([c["latency_ms"] for c in ok_]),
                             "ttft_ms": stats([c["ttft_ms"] for c in ok_]),
                             "out_tokens": stats([c["completion_tokens"] for c in ok_]),
                             "fail": len(ap_) - len(ok_),
                             "schema_ok_first": sum(1 for c in ap_ if c["schema_ok_first"]) / len(ap_)}
    for s in schemas:
        cs = [r["clip"][s] for r in runs]
        ok = [c for c in cs if c["ok"]]
        out["clip"][s] = {
            "call_ms": stats([c["latency_ms"] for c in ok]),
            "from_started_ms": stats([a.clip_wait_sec * 1000 + c["latency_ms"] for c in ok]),
            "ttft_ms": stats([c["ttft_ms"] for c in ok]),
            "out_tokens": stats([c["completion_tokens"] for c in ok]),
            "in_tokens": stats([c["prompt_tokens"] for c in ok]),
            "fail": len(cs) - len(ok),
            "schema_ok_first": sum(1 for c in cs if c["schema_ok_first"]) / len(cs) if cs else None,
            "dispatch_true": sum(1 for c in ok if c["result"].get("dispatch_needed") is True),
        }
    if "full" in schemas and "slim" in schemas:
        both = [r for r in runs if r["clip"]["full"]["ok"] and r["clip"]["slim"]["ok"]]
        out["agree"] = {
            "n": len(both),
            "dispatch_needed": sum(1 for r in both if r["clip"]["full"]["result"].get("dispatch_needed")
                                   == r["clip"]["slim"]["result"].get("dispatch_needed")),
            "is_false_positive": sum(1 for r in both if fp_tuple(r["clip"]["full"]["result"])
                                     == fp_tuple(r["clip"]["slim"]["result"])),
        }
    return out


def fmt(s, key="p50"):
    return f"{s[key]:.0f}" if s else "-"


def print_summary(label, s):
    print(f"\n=== {label} ===")
    if s["cold_start_ms"] is not None:
        print(f"첫 호출(콜드 스타트 포함, 통계 제외): {s['cold_start_ms']:.0f} ms")
    print(f"{'지표':<44}{'n':>3}{'min':>8}{'p50':>8}{'p95':>8}{'max':>8}  (ms)")

    def row(name, st):
        if st:
            print(f"{name:<44}{st['n']:>3}{st['min']:>8.0f}{st['p50']:>8.0f}{st['p95']:>8.0f}{st['max']:>8.0f}")

    row("quick 지연 (clip 없이)", s["quick_ms"])
    row("quick TTFT", s["quick_ttft_ms"])
    row("quick 지연 (clip 처리 중 겹침)", s["overlap_quick_ms"])
    for sc, c in s["clip"].items():
        row(f"clip[{sc}] 호출 지연", c["call_ms"])
        row(f"clip[{sc}] 시작점 기준 (N+호출)", c["from_started_ms"])
        row(f"clip[{sc}] 출력 토큰 (개)", c["out_tokens"])
        print(f"  clip[{sc}] 실패 {c['fail']}/{s['n_runs']}, 1회차 규격 준수 {c['schema_ok_first'] * 100:.0f}%, "
              f"dispatch_needed=true {c['dispatch_true']}회")
    if s.get("appearance"):
        ap_ = s["appearance"]
        row("appearance 호출 지연 (출동 확정 기준)", ap_["call_ms"])
        row("appearance 출력 토큰 (개)", ap_["out_tokens"])
        print(f"  appearance 실패 {ap_['fail']}/{s['n_runs']}, 1회차 규격 준수 {ap_['schema_ok_first'] * 100:.0f}%")
    if s.get("agree"):
        g = s["agree"]
        print(f"full vs slim 일치(둘 다 성공 {g['n']}회): dispatch_needed {g['dispatch_needed']}/{g['n']}, "
              f"is_false_positive {g['is_false_positive']}/{g['n']}")
    if s["n_runs"] < 20:
        print(f"* n={s['n_runs']} 이라 p95 는 사실상 최댓값에 가깝습니다.")


# --------------------------------------------------------------------------- 실행
def parse_types(spec):
    d = dict(TYPE_BY_PREFIX)
    for kv in (spec or "").split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def jobs_from_args(a):
    """(label, type, ir, 프레임 로딩용 Namespace) 목록."""
    jobs = []
    base = vars(a)
    if a.video_dir:
        types = parse_types(a.types)
        ir_set = {x.strip() for x in (a.ir_videos or "").split(",") if x.strip()}
        files = sorted(Path(a.video_dir).glob(a.glob))
        if not files:
            raise SystemExit(f"{a.video_dir} 에서 {a.glob} 에 맞는 영상을 찾지 못했습니다")
        for p in files:
            t = next((v for k, v in types.items() if p.stem.startswith(k)), a.type)
            la = argparse.Namespace(**{**base, "video": str(p), "frames": None, "demo": False})
            jobs.append((p.stem, t, p.stem in ir_set or a.ir, la))
    else:
        label = Path(a.video).stem if a.video else ("frames" if a.frames else "demo")
        jobs.append((label, a.type, a.ir, argparse.Namespace(**base)))
    return jobs


def cmd_run(a):
    if not (a.video_dir or a.video or a.frames or a.demo):
        raise SystemExit("--video-dir, --video, --frames, --demo 중 하나가 필요합니다")
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    cfg = m.make_cfg("ollama", a)
    cfg_q = m.make_cfg("ollama", a, a.quick_host or a.ollama_host)
    cfg_c = m.make_cfg("ollama", a, a.clip_host or a.ollama_host)
    print(f"quick -> {cfg_q['base']} / clip -> {cfg_c['base']}  model={cfg['model']}  "
          f"repeat={a.repeat} warmup={a.warmup} schema={a.schema} vary_frames={a.vary_frames}")
    rows = []
    jobs = jobs_from_args(a)
    for idx, (label, etype, ir, la) in enumerate(jobs, 1):
        la.type, la.ir = etype, ir
        raw = m.load_frames(la)
        frames = [(ts, m.prep_image(b, a.max_side)) for ts, b in raw]
        print(f"\n[{idx}/{len(jobs)}] {label}: 프레임 {len(frames)}장, type={etype}, IR={ir}, bbox={a.bbox}")
        la.bbox = a.bbox
        res = measure(la, frames, cfg_q, cfg_c)
        s = summarize2(res, la)
        print_summary(label, s)
        path = out_dir / f"{label}_v2_{stamp}.json"
        path.write_text(json.dumps({"label": label, "type": etype, "ir": ir, "config": {
            k: v for k, v in vars(a).items() if k != "func"}, "summary": s, "runs": res["runs"],
            "overlap_quick": res["overlap_quick"]}, ensure_ascii=False, indent=2), encoding="utf-8")
        ap_ = s.get("appearance") or {}
        base_row = {"video": label, "type": etype, "ir": ir, "n": s["n_runs"],
                    "quick_p50": fmt(s["quick_ms"]), "quick_overlap_p50": fmt(s["overlap_quick_ms"]),
                    "quick_overlap_max": fmt(s["overlap_quick_ms"], "max"),
                    "appearance_p50": fmt(ap_.get("call_ms")), "appearance_fail": ap_.get("fail", "")}
        empty = {"clip_call_p50": "", "clip_from_started_p50": "", "clip_out_tokens_p50": "", "clip_fail": "",
                 "dispatch_true": "", "agree_dispatch": "", "agree_fp": ""}
        if not s["clip"]:
            rows.append({**base_row, "schema": "-", **empty})
        for sc, c in s["clip"].items():
            g = s.get("agree") or {}
            rows.append({**base_row, "schema": sc,
                         "clip_call_p50": fmt(c["call_ms"]), "clip_from_started_p50": fmt(c["from_started_ms"]),
                         "clip_out_tokens_p50": fmt(c["out_tokens"]), "clip_fail": c["fail"],
                         "dispatch_true": c["dispatch_true"],
                         "agree_dispatch": f"{g['dispatch_needed']}/{g['n']}" if g else "",
                         "agree_fp": f"{g['is_false_positive']}/{g['n']}" if g else ""})
    if rows:
        csv_path = out_dir / f"summary_v2_{stamp}.csv"
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:  # 엑셀에서 한글이 깨지지 않게 BOM
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print("\n=== 영상별 요약 (ms) ===")
        hdr = f"{'video':<14}{'type':<5}{'schema':<6}{'quick':>7}{'q겹침p50':>9}{'q겹침max':>9}{'clip호출':>9}" \
              f"{'시작점':>8}{'출력tok':>8}{'실패':>5}{'일치(d/fp)':>14}{'appear':>8}"
        print(hdr)
        for r in rows:
            ag = f"{r['agree_dispatch']} {r['agree_fp']}".strip()
            print(f"{r['video']:<14}{r['type']:<5}{r['schema']:<6}{r['quick_p50']:>7}{r['quick_overlap_p50']:>9}"
                  f"{r['quick_overlap_max']:>9}{r['clip_call_p50']:>9}{r['clip_from_started_p50']:>8}"
                  f"{r['clip_out_tokens_p50']:>8}{r['clip_fail']!s:>5}{ag:>14}{r['appearance_p50']:>8}")
        print(f"\n저장: {csv_path} (+ 영상별 JSON {len(jobs)}개)")
    print("* '시작점' 은 started_at=0, 구간 끝 N초 뒤 clip 호출로 가정한 계산값입니다 (실제 대기 없음).")
    print("* 겹침 측정은 --schema both 일 때 첫 스키마(full) 기준입니다. 침입·이탈은 clip 없이 quick + appearance 만 측정합니다.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="AIVIS VLM 지연 측정 v2 (영상 여러 개 / 프레임 변경 / 스키마 비교)",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="측정")
    r.add_argument("--model", default=m.DEFAULT_MODEL)
    r.add_argument("--ollama-host", default=None)
    r.add_argument("--quick-host", default=None, help="즉시판정 전용 서버 (예: 127.0.0.1:11435)")
    r.add_argument("--clip-host", default=None, help="구간판정 전용 서버 (예: 127.0.0.1:11437)")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--video-dir", help="영상 폴더 (전부 측정)")
    g.add_argument("--video", help="영상 파일 1개")
    g.add_argument("--frames", help="프레임 이미지 폴더")
    g.add_argument("--demo", action="store_true")
    r.add_argument("--glob", default="*.mp4", help="--video-dir 에서 고를 파일 패턴")
    r.add_argument("--types", default=None, help="접두어=유형 추가/덮어쓰기. 예: night=침입,xx=배회 (기본: lo,fp=배회 / bl,ab=침입)")
    r.add_argument("--ir-videos", default=None, help="IR(적외선)로 표기할 영상 이름(확장자 제외), 쉼표 구분")
    r.add_argument("--fps", type=float, default=2.0)
    r.add_argument("--max-seconds", type=float, default=60.0, help="영상에서 읽을 최대 길이(초). 프레임 변경에는 길수록 좋음")
    r.add_argument("--clip-frames", type=int, default=8)
    r.add_argument("--clip-window", type=int, default=40, help="--vary-frames 일 때 한 번에 고르는 구간 길이(프레임 수, 2fps 면 40=20초)")
    r.add_argument("--max-side", type=int, default=640)
    r.add_argument("--bbox", default="0.1,0.2,0.3,0.9")
    r.add_argument("--type", default="침입", choices=m.TYPES, help="유형을 모르는 영상의 기본값 (배회·쓰러짐=clip, 침입·이탈=appearance)")
    r.add_argument("--ir", action="store_true")
    r.add_argument("--schema", default="both", choices=["full", "slim", "both"], help="clip 출력 스키마")
    r.add_argument("--vary-frames", action="store_true", help="반복마다 다른 구간·프레임을 사용(캐시 효과 제거)")
    r.add_argument("--repeat", type=int, default=10)
    r.add_argument("--warmup", type=int, default=1)
    r.add_argument("--clip-wait-sec", type=float, default=3.0)
    r.add_argument("--dwell-sec", type=float, default=None,
                   help="entered_at~started_at(초). clip 시작 = started_at - min(dwell+10, 30). 기본: 유형별 임시값")
    r.add_argument("--appearance-frames", type=int, default=3)
    r.add_argument("--dispatch-events", type=int, default=1, help="출동 1건에 묶인 이벤트 수")
    r.add_argument("--no-appearance", action="store_true")
    r.add_argument("--appearance-max-tokens", type=int, default=300)
    r.add_argument("--overlap-quick", type=int, default=0)
    r.add_argument("--overlap-offset", type=float, default=0.3)
    r.add_argument("--quick-max-tokens", type=int, default=120)
    r.add_argument("--clip-max-tokens", type=int, default=900)
    r.add_argument("--timeout", type=float, default=180.0)
    r.add_argument("--out-dir", default=".", help="결과(JSON·CSV) 저장 폴더")
    r.set_defaults(func=cmd_run)
    a = ap.parse_args()
    sys.exit(a.func(a))


if __name__ == "__main__":
    main()
