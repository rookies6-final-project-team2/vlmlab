#!/usr/bin/env python3
"""experiments/E1/run_batch.py - 서버에 뜨는 모델을 차례로 받아 E1 조정·튜닝용을 돌린다(server_batch.sh 와 짝).

모델마다: 기본 프롬프트(공개 데이터 3종 + 팀 조정용) -> 보충 프롬프트 e1-s2(CAUCAFall + 팀 조정용) ->
"E1_DONE" 요청(없는 모델 이름이라 404)을 보내 서버 스크립트가 다음 모델로 넘어가게 한다. 평가용은 돌리지 않는다.
"""
import subprocess
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from models import PROFILES  # noqa: E402

BASE = "http://127.0.0.1:8010/v1"  # E0-1 등이 쓰는 8000 과 겹치지 않게
ORDER = ["qwen3-vl-4b", "qwen3.5-4b", "qwen2.5-vl-3b", "gemma-4-e2b"]
RUNS = [("v03", ["caucafall", "caviar", "meva-loiter", "team-fall"], []),
        ("sup2", ["caucafall", "team-fall"], ["--prompt-version", "e1-s2"])]


def served():
    try:
        return [m["id"] for m in requests.get(BASE + "/models", timeout=5).json()["data"]]
    except (requests.RequestException, ValueError, KeyError):
        return []


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def main():
    todo = list(ORDER)
    while todo and time.strftime("%H:%M") < "17:50":
        name = next((n for n in todo if PROFILES[n]["served"] in served()), None)
        if not name:
            time.sleep(30)
            continue
        for tag, datasets, extra in RUNS:
            log(f"{name} {tag} 시작")
            code = subprocess.run([sys.executable, str(HERE / "run_e1.py"), "--profile", name, "--tag", tag,
                                   "--base", BASE, "--split", "tune", "--only", *datasets, *extra],
                                  stdout=subprocess.DEVNULL).returncode
            log(f"{name} {tag} 끝 (exit {code})")
        todo.remove(name)
        try:
            requests.post(BASE + "/chat/completions", timeout=30,
                          json={"model": "E1_DONE", "messages": [{"role": "user", "content": "done"}]})
        except requests.RequestException as e:
            log(f"완료 신호 실패: {type(e).__name__}")
        while PROFILES[name]["served"] in served():
            time.sleep(10)
    log(f"종료. 남은 모델: {todo or '없음'}")


if __name__ == "__main__":
    main()
