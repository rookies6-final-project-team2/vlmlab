#!/usr/bin/env python3
"""experiments/E1/run_e1.py - 모델 하나를 E1 1차 목록(공개 데이터 3종)에 차례로 돌린다. 모델마다 인자가 같아야 해서 여기에 고정한다.

  python experiments/E1/run_e1.py --profile qwen3-vl-4b --tag r1
서버를 먼저 띄우고(SERVER.md 4번) SSH 터널을 연 뒤 실행한다. 프롬프트는 공용 기본(E0-1 기준선과 같음), --window-sec 3 은 임시값이다.
원본 데이터는 읽기만 한다.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from models import PROFILES  # noqa: E402

GPU = "GPU-69ff16c5-6279-eea8-570c-67d744a86679"  # 5080
IMAGE = "vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True, choices=sorted(PROFILES))
    ap.add_argument("--tag", required=True, help="run-id 뒤에 붙는 이름(r1 등)")
    ap.add_argument("--base", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--data-root", default="D:/vlmlab_data", help="공개 데이터 폴더(읽기만 함)")
    ap.add_argument("--only", nargs="+", choices=["caucafall", "caviar", "meva-loiter", "team-fall"],
                    default=["caucafall", "caviar", "meva-loiter"])
    ap.add_argument("--split", choices=["tune", "eval"], default=None,
                    help="CAUCAFall 피험자 분할(명세 8.2: 모델 비교는 tune). CAVIAR·MEVA 배회는 분할이 없어 전체를 돌리며 참고 결과")
    ap.add_argument("--mock", action="store_true", help="배관 점검(결과 아님)")
    ap.add_argument("--prompt-version", default=None, help="보충 실험용 프롬프트 이름(e1_prompts.py). 없으면 공용 기본")
    ap.add_argument("--results-root", default=None)
    a = ap.parse_args()
    served = PROFILES[a.profile]["served"]
    if not a.mock:
        try:
            up = [m["id"] for m in requests.get(a.base.rstrip("/") + "/models", timeout=10).json()["data"]]
        except (requests.RequestException, ValueError, KeyError) as e:
            sys.exit(f"{a.base} 에서 모델 목록을 읽지 못했습니다(서버 기동·SSH 터널 확인): {type(e).__name__}")
        if served not in up:
            sys.exit(f"서버에 떠 있는 모델이 {up} 입니다. {served} 를 띄운 뒤 실행하세요")
    root = Path(a.data_root)
    data = {"caucafall": ["--cauca-root", str(root / "caucafall/extracted/Dataset CAUCAFall/CAUCAFall")],
            "caviar": ["--caviar-root", str(root / "caviar/CAVIARDATA1"), "--video-cache", str(root / "caviar_cache")],
            "meva-loiter": ["--meva-root", str(root / "meva")],
            # 2차 평가셋(명세 8.2). 상자 JSON 은 E0-1 이 만든 것을 그대로 써서 입력을 맞춘다. 없으면 러너가 멈춘다
            "team-fall": ["--team-root", str(root / "team_eval/VLM 평가셋/구간판정_쓰러짐"),
                          "--team-boxes", str(root / "team_fall_boxes_v3.json"),
                          "--label-fps", "auto"]}  # 이 데이터는 frame_id 를 쓰지 않지만 러너가 인자를 요구한다(E0-1 README 와 같은 값)
    note = (f"container vlm-e1-{a.profile}, rootless docker CDI, max-model-len 16384, gpu-memory-utilization 0.90, "
            "limit image 16, speculative decoding off, SSH tunnel; window-sec 3 is temporary")
    if PROFILES[a.profile].get("serve_args"):
        note += f"; model-specific serving args: {PROFILES[a.profile]['serve_args']}"
    for name in a.only:
        cmd = [sys.executable, str(HERE / "e1_runner.py"), "--profile", a.profile,
               "--run-id", f"e1-{a.profile}-{name}-{a.tag}", "--dataset", name, *data[name], "--window-sec", "3",
               "--base", a.base, "--gpu", GPU, "--precision", "BF16", "--serving-image", IMAGE, "--serving-note", note]
        if name == "team-fall" and not a.split:
            sys.exit("team-fall 은 --split 을 지정합니다(평가용은 고른 모델만 1회)")
        if a.split and name in ("caucafall", "team-fall"):
            cmd += ["--split", a.split]
        if a.prompt_version:
            cmd += ["--prompt-version", a.prompt_version]
        if a.mock:
            cmd.append("--mock")
        if a.results_root:
            cmd += ["--results-root", a.results_root]
        print(f"== {a.profile} / {name}", flush=True)
        code = subprocess.run(cmd).returncode
        if code:
            sys.exit(code)


if __name__ == "__main__":
    main()
