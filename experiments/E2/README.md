# E2: 입력 형태

상태: 설계와 러너 준비. **실측 없음**(mock 배관 점검만). 설계와 결정할 것은 [DESIGN.md](DESIGN.md).

## 파일
- `e2_runner.py`: [E0-1 러너](../E0-1/e0_1_runner.py)를 불러 조건(형태 x 뽑기)마다 run 폴더 하나. 비교(`--compare`)도 여기.
- `e2_inputs.py`: 형태별 이미지(그리기·자르기)와 프롬프트 문장.

데이터·판정 시각·집계·`--resume` 은 E0-1 러너의 것을 그대로 쓴다. 데이터 인자도 같다([E0-1 README](../E0-1/README.md)).

## 실행
아래 값(`--max-side`, `--crop-margin`, `--box-color` 등)은 **배관 점검용이며 정한 값이 아니다.** 기본값이 없어 매번 준다.

```powershell
python experiments/E2/e2_runner.py --mock --run-id e2-mock01 --dataset caucafall --split tune --cauca-root "D:/vlmlab_data/caucafall/extracted/Dataset CAUCAFall/CAUCAFall" --limit 1 --forms orig,overlay,crop,both --sampling count:4,interval:2 --fps 1 --window-sec 3 --max-side 640 --notation T1 --image-limit 16 --crop-margin 0.2 --crop-mode union --crop-text none --box-color 255,0,0 --box-width 3
```

```powershell
python experiments/E2/e2_runner.py --compare <기준 run 폴더> <run 폴더> --run-id e2-cmp01
```

실서버는 `--mock` 을 빼고 `--base`, `--model`, `--model-revision`, `--gpu`, `--precision`, `--serving-image`, `--serving-note` 를 준다. 서버 GPU 는 5080 만 지정하고 `--image-limit` 는 서버의 `--limit-mm-per-prompt` 이미지 값과 같게 둔다(`both` 는 시각 수의 2배).

## 2026-12-29 튜닝 실행
조건: 형태 4개, `count:8`, T1, max_side 640, 3초, 크롭 여유 0.2·union·좌표 텍스트 없음, 상자 255,0,0 두께 3 (전부 임시값). 모델이 받는 글은 [PROMPTS_tune.md](PROMPTS_tune.md). **사용자가 읽은 뒤에 실행한다.**

서버: 5080 만(`all` 금지), 이미지 16장 허용. 기동 전에 `nvidia-smi -L` 로 UUID 를 확인하고 GPU 가 비어 있는지 본다(E1 이 끝난 뒤).

```
~/bin/docker run -d --name vlm-e2-qwen3-vl-4b --device nvidia.com/gpu=<5080 UUID> --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3-VL-4B-Instruct:/models/Qwen3-VL-4B-Instruct:ro \
  vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56 \
  /models/Qwen3-VL-4B-Instruct --served-model-name qwen3-vl-4b --dtype bfloat16 \
  --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":0}'
```

러너(이 PC, SSH 터널 8000). 데이터 4개를 차례로 돌린다. 각 명령이 형태 4개를 순서대로 실행한다.

```powershell
python experiments/E2/run_tune.py team --gpu <5080 UUID> --serving-note "vlm-e2-qwen3-vl-4b, max-model-len 16384, 추측 디코딩 없음"
```

`team` 자리에 `cauca`, `loiter`, `loiterfp` 를 차례로 넣는다. 끊기면 남은 형태만 `--forms` 로 준다(중간에 끊긴 폴더는 `--forms <그 형태> --resume <폴더>`). 끝나면 `~/bin/docker rm -f vlm-e2-qwen3-vl-4b` (18:00 전, 우리 컨테이너만).

## 결과 폴더
`results/<날짜_시각>_<run-id>-<형태>-<뽑기>/`: E0-1 의 `meta.json`(+`e2_condition`), `calls.jsonl`, `summary.csv`, `summary.txt`, `run_args.json` 과 `inputs.jsonl`(보낸 글, 이미지 크기, 크롭 크기, bbox 없는 프레임 수. 이미지는 저장하지 않는다). 기존 폴더는 수정하지 않는다.
