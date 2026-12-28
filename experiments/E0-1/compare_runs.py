#!/usr/bin/env python3
"""experiments/E0-1/compare_runs.py - 두 실행(A, B)의 판정 필드를 비교 (예: 추측 디코딩 켠 서버 vs 끈 서버)

e0_1_runner.py 가 만든 결과 폴더 둘의 summary.csv 를 읽어, 같은 이벤트·같은 반복 번호의 판정 필드가 같은지 센다.
  교차 일치 = A 와 B 사이(같은 이벤트·같은 회차). 반복 일치 = 한 실행 안에서 1회차와 나머지 회차(서버 비결정성 기준선).
교차 불일치가 반복 불일치 정도라면 서버의 원래 흔들림과 구분되지 않는다. 비교 대상 필드:
  quick_is_person, clip_is_false_positive, clip_dispatch_needed, clip_needs_more_frames, vlm_says_fp (+ confidence 차이)
합격선이 없어 판정하지 않고 일치 개수만 적는다. 읽기만 하고 입력 폴더는 수정하지 않는다. 결과는 새 폴더에 쓴다.

사용 예
  python experiments/E0-1/compare_runs.py --a experiments/E0-1/results/<A> --b experiments/E0-1/results/<B> \
      --label-a spec_on --label-b spec_off --run-id e0-1-cmp01
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ["quick_is_person", "clip_is_false_positive", "clip_dispatch_needed", "clip_needs_more_frames", "vlm_says_fp"]
CONF = ["quick_confidence", "clip_confidence"]


def load(d):
    with open(Path(d) / "summary.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    meta = json.loads((Path(d) / "meta.json").read_text(encoding="utf-8"))
    return {(r["event_id"], int(r["rep"])): r for r in rows}, meta


def agree(pairs, field):
    """(같은 수, 비교한 수). 둘 다 빈 값(호출 안 함)인 쌍은 제외, 한쪽만 비면 불일치로 센다."""
    same = n = 0
    for x, y in pairs:
        vx, vy = x[field], y[field]
        if vx == "" and vy == "":
            continue
        n += 1
        same += vx == vy
    return same, n


def conf_gap(pairs, field):
    gaps = []
    for x, y in pairs:
        try:
            gaps.append(abs(float(x[field]) - float(y[field])))
        except ValueError:
            pass
    return (max(gaps), sum(gaps) / len(gaps), len(gaps)) if gaps else None


def cost(d):
    """calls.jsonl 의 usage(call_vlm 1회마다 토큰·시간)를 단계별로 모은다. usage 가 없는 옛 run 은 빈 dict."""
    out = {}
    for line in (Path(d) / "calls.jsonl").read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        r = json.loads(line)
        u = [x for x in r.get("usage") or [] if x.get("completion_tokens") is not None]
        if u:
            out.setdefault(r["stage"], []).append((sum(x["completion_tokens"] for x in u), sum(x["total_ms"] for x in u)))
    return out


def cost_lines(name, d):
    lines = []
    for stage, v in sorted(cost(d).items()):
        tok, ms = [x[0] for x in v], sorted(x[1] for x in v)
        lines.append(f"| {name} | {stage} | {len(v)} | {sum(tok) / len(tok):.1f} | {sum(ms) / len(ms):.0f} | {statistics.median(ms):.0f} |")
    return lines or [f"| {name} | - | 0 | 기록 없음 | - | - |"]


def within_pairs(rows):
    base = {k[0]: r for k, r in rows.items() if k[1] == 1}
    return [(base[k[0]], r) for k, r in rows.items() if k[1] > 1 and k[0] in base]


def cross_pairs(ra, rb):
    return [(ra[k], rb[k]) for k in ra if k in rb]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True, help="실행 A 결과 폴더")
    ap.add_argument("--b", required=True, help="실행 B 결과 폴더")
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    ap.add_argument("--run-id", required=True, help="비교 결과 폴더 이름(예: e0-1-cmp01)")
    ap.add_argument("--results-root", default=str(ROOT / "experiments" / "E0-1" / "results"))
    a = ap.parse_args()

    ra, ma = load(a.a)
    rb, mb = load(a.b)
    cross, wa, wb = cross_pairs(ra, rb), within_pairs(ra), within_pairs(rb)
    mock = ma.get("mock") or mb.get("mock")
    P = [f"E0-1 실행 비교: {a.label_a} = {Path(a.a).name}, {a.label_b} = {Path(a.b).name}"]
    if mock:
        P.append("※ 입력 중 --mock 실행이 있다. 응답이 가짜라 이 표는 배관 확인용이며 결과가 아니다.")
    P.append(f"입력 종류: A={ma.get('input_kind')}, B={mb.get('input_kind')}  /  repeat: A={ma.get('repeat')}, B={mb.get('repeat')}")
    P.append(f"서버 메모: A={ma.get('serving_note')} (gpu {ma.get('gpu')}), B={mb.get('serving_note')} (gpu {mb.get('gpu')})")
    for k in ("label_fps", "window_sec", "fps", "max_side", "model", "clip_frames", "dwell_sec", "tol_sec", "max_tokens",
              "dataset_version", "datasets", "limit", "prompt_version"):
        if ma.get(k) != mb.get(k):
            P.append(f"! 두 실행의 {k} 가 다르다: A={ma.get(k)}, B={mb.get(k)} (같은 입력이 아니면 비교가 성립하지 않는다)")
    for name, only in ((a.label_a, sorted(set(ra) - set(rb))), (a.label_b, sorted(set(rb) - set(ra)))):
        if only:
            P.append(f"! {name} 에만 있는 (event_id, rep) {len(only)}건(비교에서 빠짐): " + "; ".join(f"{e} rep{r}" for e, r in only))
    P.append(f"비교 쌍: 교차 {len(cross)}, 반복(A 안) {len(wa)}, 반복(B 안) {len(wb)}. 합격선 없음, 판정하지 않음.")
    P.append("")
    P.append(f"| 필드 | 교차 일치 ({a.label_a} vs {a.label_b}) | 반복 일치 ({a.label_a} 안) | 반복 일치 ({a.label_b} 안) |")
    P.append("|---|---|---|---|")
    out_rows = []
    for fld in FIELDS:
        c, x, y = agree(cross, fld), agree(wa, fld), agree(wb, fld)
        f = lambda t: f"{t[0]}/{t[1]}" if t[1] else "비교 없음"  # noqa: E731
        P.append(f"| {fld} | {f(c)} | {f(x)} | {f(y)} |")
        out_rows.append({"field": fld, "cross": f(c), f"within_{a.label_a}": f(x), f"within_{a.label_b}": f(y)})
    P.append("")
    P.append("confidence 차이(최대 / 평균 / 쌍 수)")
    for fld in CONF:
        for name, pr in (("교차", cross), (f"{a.label_a} 안", wa), (f"{a.label_b} 안", wb)):
            g = conf_gap(pr, fld)
            P.append(f"- {fld} {name}: " + (f"{g[0]:.3f} / {g[1]:.3f} / {g[2]}" if g else "비교 없음"))
    P.append("")
    P.append("출력 토큰·지연 (요청 1건 기준, 반복 전부. 재시도가 있으면 합)")
    P.append("| 실행 | 단계 | 요청 수 | 출력 토큰 평균 | 지연 평균 ms | 지연 중앙값 ms |")
    P.append("|---|---|---|---|---|---|")
    P += cost_lines(a.label_a, a.a) + cost_lines(a.label_b, a.b)
    diffs = [(x["event_id"], x["rep"], fld, x[fld], y[fld]) for x, y in cross for fld in FIELDS if x[fld] != y[fld]]
    if diffs:
        P.append("")
        P.append("교차 불일치 목록 (event_id, rep, 필드, A, B):")
        P += [f"- {d}" for d in diffs]
    text = "\n".join(P)
    print(text)

    out = Path(a.results_root) / f"{datetime.now().strftime('%Y-%m-%d_%H%M')}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)
    (out / "compare.txt").write_text(text + "\n", encoding="utf-8")
    with open(out / "compare.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    (out / "meta.json").write_text(json.dumps(
        {"experiment": "E0-1", "kind": "compare", "run_id": a.run_id, "a": str(a.a), "b": str(a.b),
         "label_a": a.label_a, "label_b": a.label_b, "mock": bool(mock)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n저장: {out}")


if __name__ == "__main__":
    sys.exit(main())
