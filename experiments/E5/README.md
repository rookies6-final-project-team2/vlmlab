# E5 서빙 설정: 해상도 · max-model-len · 프레임 수

상태(2026-12-29): 설계([`DESIGN.md`](DESIGN.md)) 초안과 러너만 있다. **실측 없음**(mock 배관 점검만). 실행 전에 정할 것은 `DESIGN.md` 8절.

## 러너 `e5_runner.py`
| 모드 | 하는 일 | 서버 |
|---|---|---|
| `plan` | 조합별 실제 이미지 크기·장수·바이트 | 필요 없음 |
| `quality` | 조합별 quick·clip 판정, E0-1 집계, 기준 대비 뒤집힌 건수 | 필요 |
| `latency` | 호출 시간(단독 + 카메라 N대 동시), 입력 토큰 | 필요 |

- 조합은 `--combos 640x8,1280x8`(긴 변 x clip 프레임 수, 0 = 원본, 첫 조합이 기준).
- 명세에서 미정인 값(`--combos`, `--window-sec`, max tokens, `--timeout`, `--notation`, 모델)은 기본값이 없다.
- E0-1 러너(입력·판정·집계)와 E1(모델 프로필·호출기)을 import 한다. `vlm/` 은 고치지 않는다.
- 러너는 서버를 띄우지 않는다. 적은 `--max-model-len` 이 서버의 `/v1/models` 값과 다르면 멈춘다. 나머지 서버 설정은 적은 그대로 `meta.json` 에 남는다.
- 결과: `results/<날짜_시각>_<run-id>/` 에 `calls.jsonl`(호출 단위, 이미지 없음), `summary.csv`, `summary.txt`, `meta.json`(quality 는 `judgements.jsonl` 도). 기존 폴더는 수정하지 않는다. 이어하기는 없다.

## 실행
데이터는 읽기만 한다. 아래의 값(조합·`--window-sec 3`·900/120·180초)은 예시이며 채택값이 아니다.

배관 점검(결과로 쓰지 않고, `--results-root` 를 레포 밖으로):
```powershell
python experiments/E5/e5_runner.py --mode quality --mock --run-id e5-mock01 --dataset caucafall --data-root D:/vlmlab_data/caucafall/extracted --split tune --limit 2 --combos 640x8,1280x8,640x12 --window-sec 3 --clip-max-tokens 900 --quick-max-tokens 120 --timeout 180 --notation T1 --model mock --results-root $env:TEMP/e5-mock
```

크기(모델 호출 없음):
```powershell
python experiments/E5/e5_runner.py --mode plan --run-id e5-plan01 --dataset meva-loiter --data-root D:/vlmlab_data/meva --split all --per-camera 2 --combos 640x8,320x8,960x8,1280x8,0x8,640x4,640x12,640x16 --window-sec 3 --clip-max-tokens 900 --quick-max-tokens 120 --timeout 180 --notation T1
```

품질(튜닝용). `<...>` 는 띄운 서버의 값:
```
python experiments/E5/e5_runner.py --mode quality --run-id e5-tune01 --dataset caucafall --data-root D:/vlmlab_data/caucafall/extracted --split tune \
  --combos 640x8,320x8,960x8,640x4,640x12,640x16 --window-sec 3 --clip-max-tokens 900 --quick-max-tokens 120 --timeout 180 --notation <T0|T1|T2> \
  --profile qwen3-vl-4b --max-model-len <값> --gpu-memory-utilization <값> --limit-images <값> --gpu <5080 UUID> --precision BF16 \
  --serving-image <다이제스트> --serving-note "<캐시 옵션, 컨테이너 이름>"
```
지연(같은 인자에서 `--mode latency`, 다음을 더한다): `--repeat <n> --cameras 1,2,4 --quick-offset-sec <초>`

## 서버 (5080, 사용자 승인 뒤에만)
접속·공용 서버 규칙은 [`../E4-1/README.md`](../E4-1/README.md) 의 "서버" 절을 따른다. **GPU 는 5080 하나만**(`nvidia-smi -L` 로 UUID 확인, `all` 금지), 내가 띄운 `vlm-e5-*` 만 내린다. 서버는 18:00 에 꺼지고 다른 실험이 쓰는 중이면 띄우지 않는다.

설정마다 컨테이너를 새로 띄운다. 바꾸는 값은 `MML`(max-model-len)과 `IMAGES` 뿐이다.
```
IMG=vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56
GPU=<5080 UUID>
MML=<max-model-len>      # 후보(제안): 8192 16384 32768
IMAGES=16                # 가장 큰 clip 프레임 수 이상. 모든 설정에서 같은 값

~/bin/docker run -d --name vlm-e5-mml$MML --device nvidia.com/gpu=$GPU --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3-VL-4B-Instruct:/models/Qwen3-VL-4B-Instruct:ro $IMG /models/Qwen3-VL-4B-Instruct \
  --served-model-name qwen3-vl-4b --dtype bfloat16 --max-model-len $MML --gpu-memory-utilization 0.90 \
  --limit-mm-per-prompt "{\"image\":$IMAGES,\"video\":0}" --no-enable-prefix-caching --mm-processor-cache-gb 0
```
- 다른 모델(E1 결정)은 [`../E1/SERVER.md`](../E1/SERVER.md) 의 경로·추가 옵션(`qwen3.5-4b` 는 `--max-num-seqs 128`)을 쓴다.
- 캐시 끔 두 옵션은 지연 비교용 제안이다. 켜고 재면 `--serving-note` 에 적는다.
- `--gpu-memory-utilization 0.90` 은 E4-1 스모크 값이며 채택값이 아니다.

설정마다 함께 남길 것(결과는 `LOG.md` 에):
```
~/bin/docker logs vlm-e5-mml$MML 2>&1 | grep -iE "kv cache|maximum concurrency|max_model_len|error"
nohup nvidia-smi -i $GPU --query-gpu=timestamp,memory.used --format=csv -l 1 > ~/e5_vram_mml$MML.csv 2>/dev/null &
# 러너 실행 뒤
curl -s http://127.0.0.1:8000/metrics | grep -iE "preemption|kv_cache_usage|gpu_cache_usage"
kill %1
~/bin/docker rm -f vlm-e5-mml$MML
nvidia-smi
```
기동에 실패한 설정도 `LOG.md` 에 오류 문구와 함께 적는다.

## 지표를 읽을 때
- 합격선 미정이라 판정하지 않는다. 1~2건 뒤집힘은 차이로 보지 않는다.
- 입력이 똑같으면 `reused` 로 표시된다. 원본보다 큰 긴 변끼리(예: CAUCAFall 의 960·1280)와, 영상이 짧아 장수가 더 안 늘어난 조합이 그렇다. CAUCAFall 은 720 이하만 비교가 되고, 프레임 수를 보려면 `--fps` 를 올린다.
- 분할이 있는 데이터(CAUCAFall·팀 평가셋·MEVA)는 `--split` 이 필요하다. `all` 은 `plan`·`--mock` 에서만 된다.
- 요청한 프레임 수가 안 나오는 조합이 있다. `summary` 의 장수를 먼저 확인한다.
- `latency` 는 호출 시간만이다. 명세의 clip 지연(started_at~응답)은 N초 대기가 더해진다.
- `vram` 은 vLLM 선점 때문에 입력 크기를 거의 반영하지 않는다.
