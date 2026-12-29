#!/usr/bin/env python3
"""experiments/E2/e2_runner.py - E2 입력 형태: E0-1 러너를 입력 조합만 바꿔 돌린다.

데이터 읽기·판정·집계·이어하기는 experiments/E0-1/e0_1_runner.py 를 그대로 불러 쓰고, 입력 조합(e2_inputs.py)만 끼운다.
조건 하나 = (--forms 의 형태) x (--sampling 의 프레임 뽑기) 이며 조건마다 결과 폴더 하나를 만든다.
명세에서 미정이거나 다른 실험 결과에 달린 값은 기본값 없이 인자로 받는다.

  --sampling count:N     구간에서 뽑은 프레임(--fps 간격)을 균등하게 N장 (clip 만)
  --sampling interval:S  S초 간격으로 뽑는다. 이미지 수가 --image-limit 를 넘으면 균등하게 줄인다
  quick 은 프레임 1장이라 --sampling 의 영향을 받지 않는다.

사용 예(배관 점검. 아래 값은 점검용이며 정한 값이 아니다)
  python experiments/E2/e2_runner.py --mock --run-id e2-mock01 --dataset caucafall --split tune --cauca-root <폴더>
    --forms orig,overlay,crop,both --sampling count:4 --fps 1 --window-sec 3 --max-side 640 --notation T1
    --image-limit 16 --crop-margin 0.2 --crop-mode union --crop-text none --box-color 255,0,0 --box-width 3
  python experiments/E2/e2_runner.py --compare <run 폴더> <run 폴더> ... --run-id e2-cmp01
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "E0-1"))
sys.path.insert(0, str(HERE))
import e0_1_runner as e0  # noqa: E402  (vlm/ 경로 설정도 여기서 된다)
import e2_inputs  # noqa: E402

core, prompts = e0.core, e0.prompts
SPLIT_DATASETS = ("caucafall", "charades", "meva-loiter", "meva-loiter-fp", "team-fall")


def parse_sampling(text):
    out = []
    for item in text.split(","):
        kind, _, value = item.strip().partition(":")
        try:
            v = int(value) if kind == "count" else float(value)
        except ValueError:
            v = 0
        if kind not in ("count", "interval") or v <= 0:
            raise argparse.ArgumentTypeError(f"--sampling 은 count:N 또는 interval:초 ({item!r})")
        out.append((kind, v))
    return out


def parse_color(text):
    v = tuple(int(x) for x in text.split(","))
    if len(v) != 3 or not all(0 <= x <= 255 for x in v):
        raise argparse.ArgumentTypeError("--box-color 는 R,G,B (0~255)")
    return v


def build_parser():
    ap = e0.build_parser()
    ap.description = __doc__
    # E0-1 의 기본값이 있는 입력 설정도 E2 에서는 비교 대상이거나 E5 와 겹치므로 명시해야 한다
    ap.set_defaults(results_root=str(HERE / "results"), fps=None, max_side=None, clip_frames=None)
    ap.add_argument("--forms", default=None, help=f"입력 형태(쉼표): {','.join(e2_inputs.FORMS)}")
    ap.add_argument("--sampling", type=parse_sampling, default=None, help="프레임 뽑기(쉼표): count:N, interval:초")
    ap.add_argument("--notation", choices=e2_inputs.NOTATIONS, default=None, help="시간 표기(E3 결과)")
    ap.add_argument("--t2-seed", type=int, default=None, help="T2: 이벤트별 임의 촬영 시각의 시드")
    ap.add_argument("--image-limit", type=int, default=None, help="서버의 요청당 이미지 수 한도(--limit-mm-per-prompt)")
    ap.add_argument("--crop-margin", type=float, default=None, help="crop·both: bbox 너비·높이 대비 사방 여유 비율(미정)")
    ap.add_argument("--crop-mode", choices=["frame", "union"], default=None,
                    help="crop·both 의 clip: frame = 프레임마다 그 bbox 를 따라 자름, union = 보낸 프레임 bbox 를 모두 담는 고정 창")
    ap.add_argument("--crop-text", choices=["none", "recalc"], default=None,
                    help="crop: 좌표 텍스트 없음, 또는 크롭 기준으로 다시 계산(명세 3장)")
    ap.add_argument("--box-color", type=parse_color, default=None, help="overlay: 상자 색 R,G,B")
    ap.add_argument("--box-width", type=int, default=None, help="overlay: 선 두께(보내는 이미지의 픽셀)")
    ap.add_argument("--compare", nargs="+", default=None, metavar="RUN_DIR",
                    help="끝난 E2 run 폴더들을 비교(첫 폴더가 기준). 모델 호출 없음")
    return ap


def check(a):
    """빠진 인자·조합 오류 목록."""
    forms = [f.strip() for f in (a.forms or "").split(",") if f.strip()]
    miss = [n for n, v in (("--forms", forms), ("--sampling", a.sampling), ("--notation", a.notation),
                           ("--max-side", a.max_side is not None), ("--image-limit", a.image_limit)) if not v]
    miss += [f"알 수 없는 형태 {f}" for f in forms if f not in e2_inputs.FORMS]
    if a.sampling and any(k == "count" for k, _ in a.sampling) and not a.fps:
        miss.append("--fps (count 는 이 간격으로 뽑은 프레임에서 고른다)")
    if {"crop", "both"} & set(forms):
        miss += [n for n, v in (("--crop-margin", a.crop_margin is not None), ("--crop-mode", a.crop_mode)) if not v]
    if "crop" in forms and not a.crop_text:
        miss.append("--crop-text")
    if "overlay" in forms:
        miss += [n for n, v in (("--box-color", a.box_color), ("--box-width", a.box_width)) if not v]
    if a.notation == "T2" and a.t2_seed is None:
        miss.append("--t2-seed")
    if a.sampling and a.image_limit:
        per = 2 if "both" in forms else 1
        miss += [f"count:{v} 는 이미지 {v * per}장이라 --image-limit {a.image_limit} 초과"
                 for k, v in a.sampling if k == "count" and v * per > a.image_limit]
    if a.dataset in SPLIT_DATASETS and not a.split:
        miss.append("--split (tune 으로 비교하고, eval 은 고른 조건 하나만 한 번)")
    conditions = len(forms) * len(a.sampling or [])
    if a.split == "eval" and conditions > 1:
        miss.append("--split eval 은 조건 하나만 (명세 8.2: 평가용은 한 번)")
    if a.resume and conditions > 1:
        miss.append("--resume 은 조건 하나만 (그 폴더를 만든 --forms·--sampling 하나를 준다)")
    if a.queue:
        miss.append("--queue 는 지원하지 않음")
    return miss


def conditions(a):
    for form in (f.strip() for f in a.forms.split(",") if f.strip()):
        for kind, value in a.sampling:
            yield form, kind, value


def condition_args(a, form, kind, value):
    """E0-1 run_one 에 넘길 인자와 입력 조합 설명."""
    ns = argparse.Namespace(**vars(a))
    for k in ("compare", "forms", "sampling"):
        delattr(ns, k)
    per = 2 if form == "both" else 1
    if kind == "count":
        ns.clip_frames = value
    else:
        ns.fps, ns.clip_frames = 1.0 / value, max(a.image_limit // per, 1)
    cond = {"form": form, "sampling": f"{kind}:{value:g}", "notation": a.notation, "max_side": a.max_side,
            "crop_margin": a.crop_margin if form in ("crop", "both") else None,
            "crop_mode": a.crop_mode if form in ("crop", "both") else None,
            "crop_text": a.crop_text if form == "crop" else None,
            "box_color": a.box_color if form == "overlay" else None,
            "box_width": a.box_width if form == "overlay" else None,
            "t2_seed": a.t2_seed if a.notation == "T2" else None,
            "image_limit": a.image_limit, "base_prompt": a.prompt_version or core.PROMPT_VERSION,
            "track_id": 1}  # E0-1 로더의 대상 번호(quick 요청에는 track_id 가 안 넘어온다)
    ns.e2_condition = cond
    ns.max_side = 0  # 원본 해상도로 읽고 자른 뒤 줄인다(e2_inputs)
    if ns.run_id:
        ns.run_id = f"{a.run_id}-{form}-{kind}{value:g}"
    return ns, cond


def run_condition(a, form, kind, value):
    ns, cond = condition_args(a, form, kind, value)
    state = {"path": None}

    def log(rec):
        if state["path"]:
            with open(state["path"], "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    base = prompts.VARIANTS.get(cond["base_prompt"], {})
    quick, clip = e2_inputs.make_builders(cond, base.get("quick", prompts._BASE["quick"]),
                                          base.get("clip", prompts._BASE["clip"]), log)
    name = f"e2[{cond['base_prompt']}].{form}.{a.notation}"
    prompts.VARIANTS[name] = {"quick": quick, "clip": clip}
    ns.prompt_version = name
    try:
        status, out = e0.run_one(ns, on_start=lambda d: state.update(path=Path(d) / "inputs.jsonl"))
    finally:
        del prompts.VARIANTS[name]
    if status == "done":
        annotate(Path(out), cond, a.mock)
    return status, Path(out)


def annotate(out, cond, mock):
    """방금 끝난 run 폴더에 E2 표시를 더한다(같은 실행 안에서만)."""
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    meta.update(experiment="E2", runner="experiments/E2/e2_runner.py (E0-1 러너 사용)", e2_condition=cond,
                max_side=cond["max_side"],
                e2_note="프롬프트에 데이터셋 ID 없음(공용 clip 프롬프트는 mock-v0.3 부터 event_id 를 넣지 않음). mock-v0.2 이전 E0-1·E1 수치와 비교하지 않는다")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    text = (out / "summary.txt").read_text(encoding="utf-8")
    head = f"E2 조건: {cond['form']}, {cond['sampling']}, {cond['notation']}, max_side {cond['max_side']}\n"
    (out / "summary.txt").write_text(head + text.replace("E0-1 집계", "E2 집계"), encoding="utf-8")


# --------------------------------------------------------------------------- 비교
def load_run(d):
    d = Path(d)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    with open(d / "summary.csv", encoding="utf-8-sig", newline="") as f:
        rows = {r["event_id"]: r for r in csv.DictReader(f) if r["rep"] == "1"}
    calls = [json.loads(x) for x in (d / "calls.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return {"dir": d, "meta": meta, "rows": rows, "calls": [c for c in calls if c["rep"] == 1]}


def correct(row):
    """True/False = VLM 오탐 판정이 정답과 일치하는지, None = 판정 실패."""
    if row["vlm_says_fp"] == "":
        return None
    return (row["vlm_says_fp"] == "True") == (row["truth"] == "오탐")


def compare(dirs):
    runs = [load_run(d) for d in dirs]
    base = runs[0]
    for r in runs:
        if r["meta"].get("experiment") != "E2":
            raise SystemExit(f"E2 run 이 아닙니다: {r['dir']}")
        same = ("model", "datasets", "split", "mock", "window_sec", "dataset_version")
        diff = [k for k in same if r["meta"].get(k) != base["meta"].get(k)]
        if diff or set(r["rows"]) != set(base["rows"]):
            raise SystemExit(f"조건 밖의 값이 달라 비교하지 않습니다: {r['dir'].name} {diff or '이벤트 목록'}")
    P = ["# E2 조건 비교 (합격선 미정, 판정하지 않음)", ""]
    if base["meta"].get("mock"):
        P.append("※ mock 결과다. 값이 가짜이며 결과가 아니다.")
    P += [f"기준: {base['dir'].name}", "",
          "| run | 형태 | 뽑기 | 미탐(진짜 중) | 오탐 제거 | 판정 실패 | is_person | 기준보다 맞음/틀림 | 입력 토큰 p50 quick/clip | 호출 ms p50 quick/clip |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    changed = []
    for r in runs:
        rows, c = list(r["rows"].values()), r["meta"]["e2_condition"]
        tr, fp = [x for x in rows if x["truth"] == "진짜"], [x for x in rows if x["truth"] == "오탐"]
        known = [x for x in rows if x["person_truth"] != ""]
        better = [e for e, x in r["rows"].items() if correct(x) is True and correct(base["rows"][e]) is False]
        worse = [e for e, x in r["rows"].items() if correct(x) is False and correct(base["rows"][e]) is True]
        changed += [f"- {r['dir'].name} {w}: {e}" for w, es in (("맞음", better), ("틀림", worse)) for e in es]

        def med(stage, key):
            v = [u[key] for x in r["calls"] if x["stage"] == stage for u in x.get("usage", []) if u.get(key) is not None]
            return f"{core.pct(v, 50):.0f}" if v else "-"
        P.append(f"| {r['dir'].name} | {c['form']} | {c['sampling']} | "
                 f"{e0.rate(sum(x['vlm_says_fp'] == 'True' for x in tr), len(tr))} | "
                 f"{e0.rate(sum(x['vlm_says_fp'] == 'True' for x in fp), len(fp))} | "
                 f"{sum(x['vlm_says_fp'] == '' for x in rows)} | "
                 f"{e0.rate(sum(x['quick_is_person'] == x['person_truth'] for x in known), len(known))} | "
                 f"{len(better)}/{len(worse)} | {med('quick', 'prompt_tokens')}/{med('clip', 'prompt_tokens')} | "
                 f"{med('quick', 'total_ms')}/{med('clip', 'total_ms')} |")
    P += ["", "1~2건 차이는 차이로 보지 않는다. 유형이 섞여 있으면 각 run 의 summary.txt 의 유형별 표를 함께 본다.",
          "", "## 기준과 달라진 이벤트"] + (changed or ["없음"])
    return "\n".join(P) + "\n"


def main():
    ap = build_parser()
    a = ap.parse_args()
    if a.compare:
        if not a.run_id:
            ap.error("필요한 인자: --run-id")
        text = compare(a.compare)
        out = Path(a.results_root) / f"{datetime.now():%Y-%m-%d_%H%M}_{a.run_id}"
        out.mkdir(parents=True, exist_ok=False)
        (out / "compare.md").write_text(text, encoding="utf-8")
        print(text + f"\n저장: {out}")
        return
    miss = check(a)
    if not miss:
        for form, kind, value in conditions(a):
            ns, _ = condition_args(a, form, kind, value)
            miss = e0.check_args(ns)
            if miss:
                break
    if not a.mock:  # 8.6 기록 항목. GPU 는 5080 지정 규칙 확인용이기도 하다
        miss += [n for n, v in (("--gpu", a.gpu), ("--precision", a.precision), ("--serving-image", a.serving_image),
                                ("--model-revision", a.model_revision), ("--serving-note", a.serving_note)) if not v]
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    for form, kind, value in conditions(a):
        print(f"== {form} / {kind}:{value:g}", flush=True)
        status, _ = run_condition(a, form, kind, value)
        if status != "done":
            sys.exit(3)


if __name__ == "__main__":
    main()
