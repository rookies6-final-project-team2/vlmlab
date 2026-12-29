#!/usr/bin/env python3
"""2026-12-29 E2 튜닝용 실행 묶음. 값은 전부 명세에 없는 임시값이다(LOG.md). 평가용은 넣지 않았다.

  python experiments/E2/run_tune.py team                     # 형태 4개, 조건마다 run 폴더 하나
  python experiments/E2/run_tune.py loiter --forms crop,both # 일부 형태만
  python experiments/E2/run_tune.py team --mock              # 배관 점검(결과 아님)
E0-1 v04 조정용(2026-12-29)과 같은 목록·같은 입력 설정이다. 반복은 1회(E0-1 의 팀·CAUCA 는 2회였고 판정이 같았다).
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
D = "D:/vlmlab_data/"
MEVA = ["--meva-root", D + "meva", "--label-fps", "auto"]
DATA = {
    "team": ["--dataset", "team-fall", "--team-root", D + "team_eval/VLM 평가셋/구간판정_쓰러짐",
             "--team-boxes", D + "team_fall_boxes_v3.json", "--team-human-boxes", D + "team_fall_boxes_human.json",
             "--label-fps", "auto"],
    "cauca": ["--dataset", "caucafall", "--cauca-root", D + "caucafall/extracted/Dataset CAUCAFall/CAUCAFall"],
    "loiter": ["--dataset", "meva-loiter", *MEVA],
    "loiterfp": ["--dataset", "meva-loiter-fp", *MEVA, "--yolo-model", D + "models/yolo11n.pt",
                 "--loiter-review", "experiments/E0-1/results/2026-12-28_loiter-review/review.json"],
}
INPUT = ["--split", "tune", "--datasets-root", "D:/vlmlab/datasets", "--sampling", "count:8", "--notation", "T1",
         "--fps", "1", "--window-sec", "3", "--max-side", "640", "--image-limit", "16", "--crop-margin", "0.2",
         "--crop-mode", "union", "--crop-text", "none", "--box-color", "255,0,0", "--box-width", "3"]
SERVER = ["--base", "http://127.0.0.1:8000/v1", "--model", "qwen3-vl-4b", "--precision", "BF16",
          "--model-revision", "ebb281ec70b05090aa6165b016eac8ec08e71b17",
          "--serving-image", "vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", choices=list(DATA))
    ap.add_argument("--forms", default="orig,overlay,crop,both")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--gpu", default=None, help="서버가 쓴 5080 의 UUID (실행 때 nvidia-smi -L 로 확인)")
    ap.add_argument("--serving-note", default=None, help="컨테이너 이름과 서버 옵션")
    a, rest = ap.parse_known_args()
    cmd = [sys.executable, str(HERE / "e2_runner.py"), "--run-id", f"e2-tune-{a.data}", "--forms", a.forms,
           *DATA[a.data], *INPUT]
    if a.mock:
        cmd.append("--mock")
    else:
        if not (a.gpu and a.serving_note):
            ap.error("--gpu 와 --serving-note 를 준다")
        cmd += [*SERVER, "--gpu", a.gpu, "--serving-note", a.serving_note]
    sys.exit(subprocess.call(cmd + rest, cwd=ROOT))


if __name__ == "__main__":
    main()
