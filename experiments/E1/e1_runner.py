#!/usr/bin/env python3
"""experiments/E1/e1_runner.py - E1 모델 비교: E0-1 러너를 모델 프로필만 바꿔 돌린다.

입력·판정·집계·이어하기는 experiments/E0-1/e0_1_runner.py 를 그대로 불러 쓴다(E0-1 이 바뀌면 여기에도 반영된다).
E1 이 더하는 것:
  1. --profile <이름> (models.py): 서빙 모델 이름과 요청에 더할 값(사고 끄기)
  2. raw_calls.jsonl: 호출마다 총 시간·첫 토큰 시간·토큰 수·원문·규격 통과 여부·사고 출력 여부
  3. summary.txt 끝의 호출 지연 p50/p95·스키마 준수율(첫 통과/재시도 후)·쓰러짐 검증 정확도·우선 확인할 이벤트 수(명세 8.4),
     meta.json 의 experiment=E1·model_profile
  4. 실서버 실행은 8.6 기록 항목(--gpu --precision --serving-image --serving-note)을 요구한다. 리비전은 프로필에서 채운다
지연은 이 러너가 한 건씩 보낸 값이다. 카메라 N대 worst 지연은 experiments/E4-1/e4_1_latency.py 로 따로 잰다.
모델은 16GB 한 장에 하나씩 띄우므로 실행 1번 = 모델 1개다(--queue 는 지원하지 않음).

사용 예 (worktree 에는 datasets/ 가 없으므로 --datasets-root 로 원본 위치를 준다)
  python experiments/E1/e1_runner.py --profile qwen3-vl-4b --run-id e1-run01 --mock --label-fps auto --window-sec 3 --datasets-root D:/vlmlab/datasets
  python experiments/E1/e1_runner.py --profile qwen3.5-4b --run-id e1-run02 --base http://127.0.0.1:8000/v1 --label-fps auto --window-sec 3 --datasets-root D:/vlmlab/datasets
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "E0-1"))
sys.path.insert(0, str(HERE))
import e0_1_runner as e0  # noqa: E402  (vlm/ 경로 설정도 여기서 된다)
import e1_prompts  # noqa: E402,F401  (보충 프롬프트 이름 등록)
from models import PROFILES  # noqa: E402

core = e0.core


class Recorder:
    """core.call_vlm 대신 쓰는 호출기. core 와 같은 요청에 extra_body 만 더하고, 호출마다 raw_calls.jsonl 에 남긴다."""

    def __init__(self, extra_body):
        self.extra_body = extra_body
        self.path = None  # run 폴더가 생긴 뒤 정해진다
        self.last_messages, self.last_ok = None, True

    def __call__(self, cfg, messages, max_tokens, timeout):
        # core.run_stage 는 규격 위반 때 같은 messages 객체로 한 번 더 부른다 -> 그것은 재시도
        retry = messages is self.last_messages and not self.last_ok
        stage = "clip" if sum(c["type"] == "image_url" for c in messages[-1]["content"]) > 1 else "quick"
        rec = {"stage": stage, "retry": retry}
        try:
            r = self.post(cfg, messages, max_tokens, timeout)
        except Exception as e:
            self.write(dict(rec, error=f"{type(e).__name__}: {e}"[:300]))
            self.last_messages, self.last_ok = messages, True
            raise
        parsed = core.parse_json(r["text"])
        validator = core.validate_clip if stage == "clip" else core.validate_quick
        ok = parsed is not None and not validator(parsed)
        self.last_messages, self.last_ok = messages, ok
        self.write(dict(rec, schema_ok=ok, **r))
        return r

    def post(self, cfg, messages, max_tokens, timeout):
        headers = {"Content-Type": "application/json"}
        if cfg["key"]:
            headers["Authorization"] = f"Bearer {cfg['key']}"
        body = {"model": cfg["model"], "messages": messages, "temperature": 0, "max_tokens": max_tokens,
                "stream": True, "stream_options": {"include_usage": True}, **self.extra_body}
        if cfg.get("json_mode", True):
            body["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        ttft, parts, usage, thought = None, [], {}, False
        with requests.post(cfg["base"].rstrip("/") + "/chat/completions", headers=headers, json=body,
                           stream=True, timeout=timeout) as r:
            if r.status_code == 400 and cfg.get("json_mode", True) and "response_format" in r.text:
                cfg["json_mode"] = False
                return self.post(cfg, messages, max_tokens, timeout)
            if r.status_code != 200:
                raise core.VlmError(f"HTTP {r.status_code}: {r.text[:300]}")
            r.encoding = "utf-8"
            for raw in r.iter_lines(decode_unicode=True):
                if not raw or not raw.startswith("data:"):
                    continue
                data = raw[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ev = json.loads(data)
                except ValueError:
                    continue
                usage = ev.get("usage") or usage
                for ch in ev.get("choices") or []:
                    delta = ch.get("delta") or {}
                    thought = thought or bool(delta.get("reasoning_content") or delta.get("reasoning"))
                    piece = delta.get("content")
                    if piece:
                        if ttft is None:
                            ttft = (time.perf_counter() - t0) * 1000
                        parts.append(piece)
        text = "".join(parts)
        return {"text": text, "ttft_ms": ttft, "total_ms": (time.perf_counter() - t0) * 1000,
                "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
                "thought": thought or "<think>" in text}

    def write(self, rec):
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def call_report(path):
    """raw_calls.jsonl -> 단계별 지연·스키마 준수율 표. 이어하기로 다시 부른 호출도 모두 센다."""
    recs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []
    P = ["", "호출 지연(한 건씩 보낸 값, 재시도 호출 포함)과 스키마 준수율(분모는 재시도 아닌 첫 호출)",
         "clip 지연은 호출 시간만이다. 명세 정의(started_at~응답, N초 대기 포함)와 다르며 워스트 케이스·카메라 대수별 값도 아니다.",
         "| 단계 | 호출 | 호출 실패 | p50 ms | p95 ms | 스키마 첫 통과 | 재시도 후 통과 | 사고 출력 |", "|---|---|---|---|---|---|---|---|"]
    for stage in ("quick", "clip"):
        g = [r for r in recs if r["stage"] == stage]
        ok = [r for r in g if "error" not in r]
        first = [r for r in ok if not r["retry"]]
        ms = [r["total_ms"] for r in ok]
        lat = [f"{core.pct(ms, p):.0f}" if ms else "-" for p in (50, 95)]
        passed = sum(r["schema_ok"] for r in first)
        after = passed + sum(r["schema_ok"] for r in ok if r["retry"])
        P.append(f"| {stage} | {len(g)} | {len(g) - len(ok)} | {lat[0]} | {lat[1]} | {e0.rate(passed, len(first))} | "
                 f"{e0.rate(after, len(first))} | {sum(r['thought'] for r in ok)} |")
    return "\n".join(P)


def event_report(path):
    """summary.csv(1회차) -> 8.4 의 쓰러짐 검증 정확도·우선 확인할 이벤트 수. split 이 있으면 합치지 않는다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["rep"] == "1"]
    P = ["", "| split | 쓰러짐 검증 정확도 | 우선 확인할 이벤트 수(전체 - LOW) / 전체 |", "|---|---|---|"]
    for split in sorted({r["split"] for r in rows}):
        g = [r for r in rows if r["split"] == split]
        fall = [r for r in g if r["type"] == "fall"]
        # 판정 실패(vlm_says_fp 빈칸)는 쓰러짐 정확도에서 불일치, 우선순위는 LOW 가 아닌 것으로 센다
        match = sum(r["vlm_says_fp"] == ("True" if r["truth"] == "오탐" else "False") for r in fall)
        low = sum(r["vlm_says_fp"] == "True" for r in g)
        P.append(f"| {split or '-'} | {e0.rate(match, len(fall))} | {len(g) - low} / {len(g)} |")
    return "\n".join(P)


# 12/23 E0-1 측정에 쓴 카메라 10대. 12/28에 더 받은 영상은 E0-1 배회 평가용이라 E1 에서 열지 않는다(원본은 그대로 두고 코드에서 거름).
MEVA_LOITER_CAMERAS = ("G328", "G329", "G330", "G336", "G339", "G419", "G420", "G421", "G423", "G638")


def meva_camera(event_id):
    """'MEVA:<날짜>.<시작>.<끝>.<장소>.<카메라>:loiter:<id>' -> 카메라 이름."""
    return event_id.split(":")[1].rsplit(".", 1)[-1]


def keep_meva_loiter_cameras():
    """E0-1 로더의 meva_events 결과에서 배회만 위 카메라로 거른다."""
    import public_loader
    load = public_loader.meva_events

    def filtered(root, mode, *args, **kw):
        evs, skipped = load(root, mode, *args, **kw)
        if mode != "loiter":
            return evs, skipped
        keep = [e for e in evs if meva_camera(e["event_id"]) in MEVA_LOITER_CAMERAS]
        print(f"MEVA 배회: 기존 카메라 10대 {len(keep)}건만 사용(제외 {len(evs) - len(keep)}건)")
        return keep, [k for k in skipped if meva_camera(k["event_id"]) in MEVA_LOITER_CAMERAS]

    public_loader.meva_events = filtered


def annotate(out, name, profile, mock):
    """방금 끝난 run 폴더에 E1 표시를 더한다(같은 실행 안에서만)."""
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    meta.update(experiment="E1", runner="experiments/E1/e1_runner.py (E0-1 러너 사용)",
                model_profile=dict(profile, name=name), raw_calls=None if mock else "raw_calls.jsonl")
    if "MEVA-loiter" in meta.get("datasets", []):
        meta["meva_loiter_cameras"] = list(MEVA_LOITER_CAMERAS)
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    text = (out / "summary.txt").read_text(encoding="utf-8").replace("E0-1 집계", f"E1 집계 [{name}]")
    report = event_report(out / "summary.csv") + ("" if mock else "\n" + call_report(out / "raw_calls.jsonl"))
    (out / "summary.txt").write_text(text + report + "\n", encoding="utf-8")
    print(report)


def main():
    ap = e0.build_parser()
    ap.description = __doc__
    ap.add_argument("--profile", required=True, choices=sorted(PROFILES), help="models.py 의 모델 프로필")
    ap.set_defaults(results_root=str(HERE / "results"))
    a = ap.parse_args()
    if a.queue:
        ap.error("E1 은 --queue 를 지원하지 않습니다(모델마다 서버를 다시 띄워 한 번씩 실행)")
    profile = PROFILES[a.profile]
    a.model = a.model or profile["served"]
    a.model_revision = a.model_revision or profile["revision"]
    miss = e0.check_args(a)
    if not a.mock:  # 8.6 기록 항목. GPU 는 5080 지정 규칙 확인용이기도 하다
        miss += [n for n, v in (("--gpu", a.gpu), ("--precision", a.precision), ("--serving-image", a.serving_image),
                                ("--serving-note", a.serving_note)) if not v]
    if miss:
        ap.error("필요한 인자: " + ", ".join(miss))
    if not a.mock and not profile["checked"]:
        print(f"주의: {a.profile} 는 팀 서버에서 확인한 적이 없는 프로필입니다. {profile['note']}")

    keep_meva_loiter_cameras()
    rec = Recorder(profile["extra_body"])
    e0.REAL_CALL_VLM = rec  # run_one 이 --mock 이 아니면 이것을 core.call_vlm 에 끼운다
    status, out = e0.run_one(a, on_start=lambda d: setattr(rec, "path", Path(d) / "raw_calls.jsonl"))
    if status == "done":
        annotate(Path(out), a.profile, profile, a.mock)
    sys.exit(0 if status == "done" else 3)


if __name__ == "__main__":
    main()
