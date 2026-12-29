#!/usr/bin/env python3
"""experiments/E5/e5_runner.py - E5: 해상도·프레임 수·max-model-len 에 따른 판정 품질·지연·요청 크기

설계: experiments/E5/DESIGN.md, 실행법·서버 기동 명령: experiments/E5/README.md. 합격선 미정이라 판정하지 않는다.
서버는 이 러너가 띄우지 않는다. 사람이 띄운 서버의 설정을 인자로 적으면 meta.json 에 남는다.

모드(--mode)
  plan     모델 호출 없음. 조합별 실제 이미지 크기·장수·바이트(요청 크기 413 근거)
  quality  조합별 quick·clip 판정과 E0-1 집계. 모델에 들어가는 입력이 앞 조합과 같으면 응답을 함께 쓴다(reused)
  latency  입력을 먼저 만든 뒤 호출 시간만 잰다. 단독(한 건씩) + --cameras N 이면 카메라 N대 동시 clip 중 quick 도착

조합은 --combos 640x8,1280x8 (긴 변px x clip 프레임 수, 0 = 원본). 첫 조합이 기준이다. 입력 로더·요청 조립·판정은
E0-1 러너를 import 해 쓰고, 모델 프로필·호출기는 E1 을 import 한다. 데이터는 읽기만 한다. --mock 결과는 결과가 아니다.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import re
import statistics
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "E0-1"))
sys.path.insert(0, str(ROOT / "experiments" / "E1"))
import requests  # noqa: E402
import e0_1_runner as e01  # noqa: E402
import e1_runner  # noqa: E402  (보충 프롬프트 이름도 등록된다)
import prompts  # noqa: E402
import public_loader  # noqa: E402
from models import PROFILES  # noqa: E402
from vlm import core, dataset  # noqa: E402

DATASETS = ("caucafall", "team-fall", "meva-loiter", "sample2", "extra")
# core.build_clip 의 T1 문구. 바뀌면 T0/T2 변환이 조용히 틀리지 않게 확인한다
T1_HEAD = "- 각 프레임 앞의 [t=+N.Ns] 는 클립 시작 후 경과 시간입니다."
HEADS = {"T0": "- 프레임은 시간 순서대로 주어집니다. timeline 의 t_sec 는 클립 시작 후 경과 초입니다.",
         "T1": T1_HEAD,
         "T2": "- 각 프레임 앞의 [HH:MM:SS] 는 촬영 현지 시각입니다. timeline 의 t_sec 는 첫 프레임 시각부터의 경과 초입니다."}
TAG = re.compile(r"^\[t=\+([0-9.]+)s\] ")


# --------------------------------------------------------------------------- 입력 조건
def parse_combos(text):
    out = []
    for x in text.split(","):
        m = re.fullmatch(r"\s*(\d+)x(\d+)\s*", x)
        if not m or int(m[2]) < 2:
            raise argparse.ArgumentTypeError(f"'긴변x프레임수'(프레임 2 이상) 형식이어야 합니다: {x!r}")
        out.append((int(m[1]), int(m[2])))
    if len(set(out)) != len(out):
        raise argparse.ArgumentTypeError("같은 조합이 두 번 있습니다")
    return out


def name_of(combo):
    return f"{combo[0] or 'src'}x{combo[1]}"


def clock(sec):
    s = int(round(sec)) % 86400
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def apply_notation(notation, seed):
    """prompts.apply 뒤에 부른다. 시간 표기 T0/T2 는 T1 요청의 글자만 바꾼다(프레임·bbox 는 같음)."""
    if notation == "T1":
        return
    build = core.build_clip

    def wrapped(frames, bbox, is_ir, ev, *args, **kw):
        msgs = build(frames, bbox, is_ir, ev, *args, **kw)
        content = msgs[1]["content"]
        head = content[0]["text"]
        assert T1_HEAD in head, "clip 안내의 시간 문구가 바뀌었다. 시간 표기 변환을 고쳐야 한다"
        content[0]["text"] = head.replace(T1_HEAD, HEADS[notation])
        base = int(hashlib.sha1(f"{seed}:{ev}".encode()).hexdigest()[:8], 16) % 86400  # T2 의 임의 시작 시각
        n = 0
        for part in content[1:]:
            m = TAG.match(part.get("text", ""))
            if m:
                tag = f"[{clock(base + float(m[1]))}] " if notation == "T2" else ""
                part["text"], n = tag + part["text"][m.end():], n + 1
        assert n == len(frames), "프레임 시각 글자를 모두 찾지 못했다"
        return msgs
    core.build_clip = wrapped


def load_events(a):
    if a.dataset == "team-fall" and not (a.team_boxes and Path(a.team_boxes).is_file()):
        sys.exit("team-fall 은 --team-boxes(이미 만든 상자 JSON)가 필요합니다")
    if a.dataset == "caucafall":
        evs, skipped = public_loader.cauca_events(a.data_root, a.limit)
    elif a.dataset == "team-fall":
        evs, skipped = public_loader.team_fall_events(a.data_root, a.team_boxes, a.limit, a.team_human_boxes)
    elif a.dataset == "meva-loiter":
        evs, skipped = public_loader.meva_events(a.data_root, "loiter", a.per_camera, a.limit, None)
    elif a.dataset == "sample2":
        evs, skipped = e01.sample2_events(a.data_root, "auto")
    else:
        evs, skipped = [], []
    if a.extra_csv:
        evs += e01.extra_events(a.extra_csv, a.data_root)
    if a.split and a.split != "all":
        evs = [e for e in evs if e.get("split") == a.split]
        skipped = [s for s in skipped if s.get("split", a.split) == a.split]
    return evs, skipped


def judge_args(a, combo):
    """E0-1 judge_event 가 읽는 인자."""
    return argparse.Namespace(max_side=combo[0], clip_frames=combo[1], fps=a.fps, tol_sec=a.tol_sec,
                              window_sec=a.window_sec, dwell_sec=a.dwell_sec, timeout=a.timeout,
                              quick_max_tokens=a.quick_max_tokens, clip_max_tokens=a.clip_max_tokens)


# --------------------------------------------------------------------------- 요청 살펴보기
def images_of(messages):
    return [base64.b64decode(p["image_url"]["url"].split(",", 1)[1])
            for p in messages[-1]["content"] if p["type"] == "image_url"]


def image_info(messages):
    """요청에 실제로 들어간 이미지의 장수·크기·바이트. 저장은 하지 않는다."""
    from PIL import Image
    imgs = images_of(messages)
    w, h = Image.open(io.BytesIO(imgs[0])).size
    return {"images": len(imgs), "width": w, "height": h, "jpeg_bytes": sum(map(len, imgs)),
            "request_bytes": len(json.dumps(messages, ensure_ascii=False).encode())}


def digest(messages, max_tokens):
    return hashlib.sha1(json.dumps([messages, max_tokens], sort_keys=True).encode()).hexdigest()


def capture(ev, a, combo):
    """모델을 부르지 않고 E0-1 판정 경로를 돌려 실제 요청을 모은다 -> [(stage, messages, max_tokens)]."""
    got = []

    def fake(cfg, messages, max_tokens, timeout):
        got.append(("clip" if len(images_of(messages)) > 1 else "quick", messages, max_tokens))
        return e01.mock_call_vlm(cfg, messages, max_tokens, timeout)
    core.call_vlm = fake
    e01.judge_event(ev, judge_args(a, combo), {"base": "", "key": None, "model": "capture"})
    e01._USAGE.clear()
    return got


class Caller:
    """실제(또는 가짜) 호출 1번 + 기록. use_cache 면 똑같은 요청의 응답을 다시 쓴다(quality 전용)."""

    def __init__(self, post, path, use_cache):
        self.post, self.path, self.cache = post, path, {} if use_cache else None
        self.tags, self.lock = {}, threading.Lock()

    def __call__(self, cfg, messages, max_tokens, timeout, **tags):
        key = digest(messages, max_tokens) if self.cache is not None else None
        rec = dict(self.tags, **tags, stage="clip" if len(images_of(messages)) > 1 else "quick",
                   reused=key in (self.cache or {}))
        t0 = time.perf_counter()
        try:
            r = self.cache[key] if rec["reused"] else self.post(cfg, messages, max_tokens, timeout)
        except Exception as e:  # 400(컨텍스트 초과)·시간 초과도 기록하고 위로 넘긴다
            self.write(dict(rec, error=f"{type(e).__name__}: {e}"[:300],
                            failed_after_ms=(time.perf_counter() - t0) * 1000, **image_info(messages)))
            raise
        if key:
            self.cache[key] = r
        self.write(dict(rec, **image_info(messages), **r))
        return r

    def write(self, rec):
        with self.lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def mock_post(cfg, messages, max_tokens, timeout):
    time.sleep(0.001)
    return e01.mock_call_vlm(cfg, messages, max_tokens, timeout)


def check_server(a):
    """서버가 알려 주는 max_model_len 이 적은 값과 다르면 멈춘다(다른 설정의 서버에 재는 실수 방지)."""
    r = requests.get(a.base.rstrip("/") + "/models", timeout=10,
                     headers={"Authorization": f"Bearer {a.key}"} if a.key else {})
    r.raise_for_status()
    found = {m["id"]: m.get("max_model_len") for m in r.json()["data"]}
    if a.model not in found:
        sys.exit(f"서버에 모델 {a.model!r} 이 없습니다: {list(found)}")
    if found[a.model] != a.max_model_len:
        sys.exit(f"--max-model-len {a.max_model_len} 인데 서버는 {found[a.model]} 입니다")
    return found[a.model]


# --------------------------------------------------------------------------- 모드
def nstat(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "-"
    return f"{core.pct(vals, 50):.0f}/{core.pct(vals, 95):.0f}/{max(vals):.0f}"


def write_csv(path, rows):
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def run_plan(a, evs, out):
    rows = []
    for ev in evs:
        box = ev["boxes"][0]["bbox"]
        info = dataset.video_info(ev["video"])
        snap = dataset.read_frames(ev["video"], ev["started_sec"], ev["started_sec"] + 1.0, 1.0, 0)
        for combo in a.combos:
            for stage, messages, _ in capture(ev, a, combo):
                rows.append({"event_id": ev["event_id"], "combo": name_of(combo), "stage": stage,
                             "source_size": f"{info['width']}x{info['height']}",
                             "bbox_h_px": round((box[3] - box[1]) * info["height"]),
                             "snapshot_src_b64_bytes": len(base64.b64encode(snap[0][1])) if snap else "",
                             **image_info(messages)})
    write_csv(out / "summary.csv", rows)
    P = ["E5 plan: 모델 호출 없음. 실제 입력의 크기만 잰 값이다.",
         "", "| 조합 | 단계 | 이벤트 | 이미지 크기 | 장수 min~max | JPEG KB p50/p95/max | vLLM 요청 KB p50/p95/max |",
         "|---|---|---|---|---|---|---|"]
    for combo in a.combos:
        for stage in ("quick", "clip"):
            g = [r for r in rows if r["combo"] == name_of(combo) and r["stage"] == stage]
            if not g:
                continue
            sizes = sorted({f"{r['width']}x{r['height']}" for r in g})
            P.append(f"| {name_of(combo)} | {stage} | {len(g)} | {', '.join(sizes[:4])} | "
                     f"{min(r['images'] for r in g)}~{max(r['images'] for r in g)} | "
                     f"{nstat([r['jpeg_bytes'] / 1024 for r in g])} | {nstat([r['request_bytes'] / 1024 for r in g])} |")
    snaps = [r["snapshot_src_b64_bytes"] / 1024 for r in rows if r["snapshot_src_b64_bytes"] != ""]
    P += ["", f"원본 해상도 snapshot base64 KB p50/p95/max: {nstat(snaps)} (JPEG 품질 90, 엔진 값은 모름)"]
    return "\n".join(P)


def run_quality(a, evs, skipped, cfg, call, out):
    rows, verdicts, texts = [], {}, []
    for combo in a.combos:
        call.tags = {"combo": name_of(combo)}
        g = []
        for ev in evs:
            call.tags["event_id"] = ev["event_id"]
            core.call_vlm = call
            try:
                calls = e01.judge_event(ev, judge_args(a, combo), cfg)
            except Exception as e:  # 한 이벤트의 실패가 전체를 멈추지 않게
                calls = [{"stage": "quick", "http": None, "error": f"{type(e).__name__}: {e}"}]
            e01._USAGE.clear()
            with open(out / "judgements.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"combo": name_of(combo), "event_id": ev["event_id"], "calls": calls},
                                   ensure_ascii=False) + "\n")
            row = e01.make_row(ev, 1, calls)
            g.append(row)
            rows.append({"combo": name_of(combo), **row})
            verdicts[name_of(combo), ev["event_id"]] = row["vlm_says_fp"]
            print(f"{name_of(combo)} {ev['event_id']}: vlm_says_fp={row['vlm_says_fp']}")
        texts.append(f"===== 조합 {name_of(combo)} =====\n" + e01.summarize_splits(g, skipped, a.mock))
    write_csv(out / "summary.csv", rows)
    base = name_of(a.combos[0])
    P = ["E5 quality. 합격선 미정이라 판정하지 않음."] + texts
    P += ["", f"## 기준 {base} 와 판정이 갈린 건수", "| 조합 | 맞게 바뀜 | 틀리게 바뀜 | 판정 실패 |", "|---|---|---|---|"]
    truth = {e["event_id"]: e["truth"] == "오탐" for e in evs}
    for combo in a.combos:
        n = name_of(combo)
        pairs = [(verdicts[n, e], verdicts[base, e], t) for e, t in truth.items()]
        P.append(f"| {n} | {sum(x != y and x is t for x, y, t in pairs)} | {sum(x != y and y is t for x, y, t in pairs)} "
                 f"| {sum(x == '' for x, _, _ in pairs)} |")
    return "\n".join(P)


def run_latency(a, evs, cfg, call, out):
    inputs = {}  # 조합 -> {"quick": [(event_id, messages, max_tokens)], "clip": [...]}
    for combo in a.combos:
        inputs[combo] = {"quick": [], "clip": []}
        for ev in evs:
            for stage, messages, max_tokens in capture(ev, a, combo):
                inputs[combo][stage].append((ev["event_id"], messages, max_tokens))

    def one(item, **tags):
        eid, messages, max_tokens = item
        try:
            call(cfg, messages, max_tokens, a.timeout, event_id=eid, **tags)
        except Exception as e:
            print(f"  실패 {eid}: {type(e).__name__}: {str(e)[:120]}")

    for combo in a.combos:
        for stage in ("quick", "clip"):
            for item in inputs[combo][stage][: 1] * a.warmup:
                one(item, combo=name_of(combo), scenario="warmup", cameras=0, rep=0)
    for rep in range(1, a.repeat + 1):
        k = (rep - 1) % len(a.combos)  # 호출 순서를 돌려 캐시·시간대 효과가 한 조합에 몰리지 않게
        for combo in a.combos[k:] + a.combos[:k]:
            tags = {"combo": name_of(combo), "rep": rep}
            for stage in ("quick", "clip"):
                for item in inputs[combo][stage]:
                    one(item, scenario="alone", cameras=1, **tags)
            clips, quicks = inputs[combo]["clip"], inputs[combo]["quick"]
            for n in a.cameras if clips else []:
                th = [threading.Thread(target=one, args=(clips[(rep + i) % len(clips)],),
                                       kwargs=dict(scenario="worst", cameras=n, **tags)) for i in range(n)]
                for t in th:
                    t.start()
                time.sleep(a.quick_offset_sec)
                th2 = [threading.Thread(target=one, args=(quicks[(rep + i) % len(quicks)],),
                                        kwargs=dict(scenario="worst", cameras=n, **tags)) for i in range(n)]
                for t in th2:
                    t.start()
                for t in th + th2:
                    t.join()
            print(f"[rep {rep}] {name_of(combo)} 완료")

    recs = [json.loads(x) for x in call.path.read_text(encoding="utf-8").splitlines()]
    rows = []
    for combo in a.combos:
        for scenario, n in [("alone", 1)] + [("worst", n) for n in a.cameras]:
            for stage in ("quick", "clip"):
                g = [r for r in recs if (r["combo"], r["scenario"], r["cameras"], r["stage"])
                     == (name_of(combo), scenario, n, stage)]
                if not g:
                    continue
                ok = [r for r in g if "error" not in r]
                med = lambda k: statistics.median(v) if (v := [r[k] for r in ok if r.get(k) is not None]) else ""  # noqa: E731
                maxi = lambda k: max((r[k] for r in ok if r.get(k) is not None), default="")  # noqa: E731
                rows.append({"combo": name_of(combo), "scenario": scenario, "cameras": n, "stage": stage,
                             "calls": len(g), "failed": len(g) - len(ok), "images_max": max(r["images"] for r in g),
                             "prompt_tokens_p50": med("prompt_tokens"), "prompt_tokens_max": maxi("prompt_tokens"),
                             "completion_tokens_p50": med("completion_tokens"),
                             "ttft_ms_p50/p95/max": nstat([r.get("ttft_ms") for r in ok]),
                             "total_ms_p50/p95/max": nstat([r.get("total_ms") for r in ok])})
    write_csv(out / "summary.csv", rows)
    P = ["E5 latency: 호출 시간만(프레임 추출·Playback·N초 대기 제외). 합격선 미정이라 판정하지 않음.", "",
         "| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    P += ["| " + " | ".join(str(v) for v in r.values()) + " |" for r in rows]
    return "\n".join(P)


# --------------------------------------------------------------------------- main
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", required=True, choices=["plan", "quality", "latency"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--mock", action="store_true", help="모델 호출만 가짜(배관 점검, 결과 아님)")
    # 비교 조건: 명세에서 미정이라 기본값이 없다
    ap.add_argument("--combos", required=True, type=parse_combos, help="예: 640x8,1280x8 (0 = 원본, 첫 조합이 기준)")
    ap.add_argument("--window-sec", type=float, required=True, help="clip 구간의 N초 (E7, 미정)")
    ap.add_argument("--clip-max-tokens", type=int, required=True)
    ap.add_argument("--quick-max-tokens", type=int, required=True)
    ap.add_argument("--timeout", type=float, required=True, help="측정용 클라이언트 한도(초). 504 값이 아님")
    ap.add_argument("--notation", required=True, choices=sorted(HEADS), help="시간 표기 (E3 에서 정함). T3 은 미지원")
    ap.add_argument("--profile", choices=sorted(PROFILES), help="E1 models.py 의 모델 프로필")
    ap.add_argument("--model", help="서빙 모델 이름(프로필 대신 또는 덮어씀)")
    ap.add_argument("--prompt-version", default=None, help="E0-1 prompts.py 의 이름(없으면 공용 기본)")
    # 데이터
    ap.add_argument("--dataset", required=True, choices=DATASETS)
    ap.add_argument("--data-root", required=True, help="데이터 폴더(읽기만 함)")
    ap.add_argument("--team-boxes", help="team-fall: 자동 생성 상자 JSON(있는 파일만 읽음)")
    ap.add_argument("--team-human-boxes")
    ap.add_argument("--extra-csv", help="E0-1 형식의 추가 영상 목록")
    ap.add_argument("--split", choices=["tune", "eval", "all"], help="분할이 있는 데이터에서 필수. all 은 --mock·plan 만")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--per-camera", type=int)
    # 러너 설정(E0-1 과 같은 값. 명세 값 아님)
    ap.add_argument("--fps", type=float, default=1.0, help="구간에서 읽는 간격(그 뒤 균등 샘플링)")
    ap.add_argument("--tol-sec", type=float, default=1.0)
    ap.add_argument("--dwell-sec", type=float)
    ap.add_argument("--t2-seed", type=int, default=0)
    # latency
    ap.add_argument("--repeat", type=int, help="latency: 반복 횟수")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--cameras", type=lambda s: [int(x) for x in s.split(",")], default=[],
                    help="latency: 카메라 N대 동시 조건(예: 1,2,4). 없으면 단독만")
    ap.add_argument("--quick-offset-sec", type=float, help="--cameras: clip 시작 뒤 quick 이 도착하는 간격(초)")
    # 서버(이 러너는 서버를 띄우지 않는다)
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--key")
    ap.add_argument("--max-model-len", type=int)
    ap.add_argument("--gpu-memory-utilization", type=float)
    ap.add_argument("--limit-images", type=int, help="서버의 --limit-mm-per-prompt image 값")
    ap.add_argument("--gpu", help="5080 의 번호나 UUID (all 금지)")
    ap.add_argument("--model-revision")
    ap.add_argument("--precision")
    ap.add_argument("--serving-image")
    ap.add_argument("--serving-note", help="캐시 옵션·추측 디코딩·컨테이너 이름 등")
    ap.add_argument("--results-root", default=str(HERE / "results"))
    return ap


def check_args(a, evs):
    """실행 전에 막을 것 -> 문구 목록."""
    bad = []
    if a.mode != "plan" and not a.model:
        bad.append("--profile 또는 --model 이 필요합니다")
    if a.gpu and "all" in a.gpu.lower():
        bad.append("--gpu all 은 쓰지 않습니다(4060 Ti 는 엔진 전용)")
    if a.mode == "latency":
        if not a.repeat or a.repeat < 1:
            bad.append("latency 는 --repeat(1 이상)이 필요합니다")
        if a.cameras and a.quick_offset_sec is None:
            bad.append("--cameras 에는 --quick-offset-sec 이 필요합니다")
    if a.mode != "plan" and not a.mock:
        miss = [n for n, v in (("--max-model-len", a.max_model_len), ("--gpu-memory-utilization", a.gpu_memory_utilization),
                               ("--limit-images", a.limit_images), ("--gpu", a.gpu), ("--precision", a.precision),
                               ("--model-revision", a.model_revision), ("--serving-image", a.serving_image),
                               ("--serving-note", a.serving_note)) if not v]
        if miss:
            bad.append("서버 설정 기록이 필요합니다: " + ", ".join(miss))
        if a.limit_images and a.limit_images < max(f for _, f in a.combos):
            bad.append("--limit-images 가 가장 큰 프레임 수보다 작습니다")
    splits = {e.get("split") for e in evs} - {None, ""}
    if splits and not a.split:
        bad.append("이 데이터는 tune/eval 분할이 있습니다. --split 이 필요합니다")
    if a.split == "all" and a.mode != "plan" and not a.mock:
        bad.append("--split all 은 --mock 또는 plan 에서만 됩니다")
    if a.split == "eval" and a.mode == "quality" and len(a.combos) > 2:
        bad.append("평가용은 기준 조합과 고른 조합, 2개까지만 (평가용은 한 번)")
    return bad


def run(a):
    if a.profile:
        profile = PROFILES[a.profile]
        a.model = a.model or profile["served"]
        a.model_revision = a.model_revision or profile["revision"]
    prompts.apply(a.prompt_version)
    apply_notation(a.notation, a.t2_seed)
    evs, skipped = load_events(a)
    bad = check_args(a, evs)
    if bad:
        sys.exit("; ".join(bad))
    if not evs:
        sys.exit("이벤트가 없습니다: " + "; ".join(f"{s['event_id']} {s['reason']}" for s in skipped[:5]))
    server_len = None if a.mock or a.mode == "plan" else check_server(a)
    out = Path(a.results_root) / f"{datetime.now():%Y-%m-%d_%H%M}_{a.run_id}"
    out.mkdir(parents=True, exist_ok=False)  # 기존 폴더는 수정하지 않는다
    post = mock_post if a.mock else e1_runner.Recorder(PROFILES[a.profile]["extra_body"] if a.profile else {}).post
    call = Caller(post, out / "calls.jsonl", use_cache=a.mode == "quality")
    cfg = {"base": a.base, "key": a.key, "model": a.model or "mock"}
    t0 = time.time()
    if a.mode == "plan":
        text = run_plan(a, evs, out)
    elif a.mode == "quality":
        text = run_quality(a, evs, skipped, cfg, call, out)
    else:
        text = run_latency(a, evs, cfg, call, out)
    if a.mock:
        text = "※ --mock: 모델 응답과 지연이 가짜다. 배관 확인용이며 결과가 아니다.\n" + text
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    meta = {"experiment": "E5", "git_rev": e01.git_rev(), "server_reported_max_model_len": server_len,
            **{k: v for k, v in vars(a).items() if k not in ("key", "results_root")},
            "combos": [name_of(c) for c in a.combos], "prompt_version": core.PROMPT_VERSION,
            "input_kind": "team-fall·extra 는 자동 생성 또는 고정 bbox, 그 밖은 라벨 bbox",
            "dataset_version": public_loader.fingerprint(a.data_root, a.dataset),
            "n_events": len(evs), "skipped": skipped, "elapsed_sec": round(time.time() - t0, 1),
            "note": "합격선 미정이라 판정하지 않음. 서버 설정 값은 사람이 적은 것이며 max_model_len 만 서버 응답과 대조"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n" + text + f"\n\n저장: {out}")


if __name__ == "__main__":
    run(build_parser().parse_args())
