# E1 서버 기동 준비 (2026-12-23 작성)

2026-12-28에 4개 모두 기동했다. Qwen3.5-4B는 `--max-num-seqs 128`을 더해야 뜬다(공통 옵션은 Mamba 캐시 블록 부족으로 실패). 모델 3개 다운로드는 2026-12-23에 끝났다(아래 3번). 컨테이너 기동은 아직 하지 않았고 사용자 확인 뒤에 한다. 명령은 모두 GPU 서버의 SSH 터미널에서 실행한다. 비밀번호는 사용자가 직접 입력한다.

## 1. 모델
| 프로필 | 저장소 | 리비전 | 전체 파일 (GiB) | 게이트 |
|---|---|---|---|---|
| `qwen3-vl-4b` | Qwen/Qwen3-VL-4B-Instruct | `ebb281ec70b05090aa6165b016eac8ec08e71b17` | 서버에 있음(E4-1) | 없음 |
| `qwen3.5-4b` | Qwen/Qwen3.5-4B | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` | 8.7 | 없음 |
| `qwen2.5-vl-3b` | Qwen/Qwen2.5-VL-3B-Instruct | `66285546d2b821cf421d4f5eb2576359d3770cd3` | 7.0 | 없음 |
| `gemma-4-e2b` | google/gemma-4-E2B-it | `4adf15748de9e1a0097b6274cee9c15836c41c37` | 9.6 | 없음 |

새로 받을 양은 약 27.1GB(25.3GiB)다. 리비전은 2026-12-23에 Hugging Face API로 확인한 `main`이다.

## 2. 먼저 확인 (읽기만)
```
nvidia-smi -L
nvidia-smi
~/bin/docker ps -a --format '{{.Names}}  {{.Status}}  {{.Image}}'
~/bin/docker images --digests | grep -i vllm
ls -l ~/vlm_e4/models/
du -sh ~/vlm_e4/models/* 2>/dev/null
ls ~/.cache/huggingface/hub 2>/dev/null
df -h ~
```

## 3. 다운로드 (GPU 서버에서 실행. 승인 뒤, 없는 것만. GPU를 붙이지 않음)
SSH가 끊겨도 계속 받도록 백그라운드 컨테이너 하나로 차례대로 받는다.
```
~/bin/docker run -d --name vlm-e1-dl --entrypoint bash -v ~/vlm_e4/models:/models vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56 -c "hf download Qwen/Qwen3.5-4B --revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a --local-dir /models/Qwen3.5-4B && hf download Qwen/Qwen2.5-VL-3B-Instruct --revision 66285546d2b821cf421d4f5eb2576359d3770cd3 --local-dir /models/Qwen2.5-VL-3B-Instruct && hf download google/gemma-4-E2B-it --revision 4adf15748de9e1a0097b6274cee9c15836c41c37 --local-dir /models/gemma-4-E2B-it && echo ALL_DONE"
~/bin/docker logs -f vlm-e1-dl
~/bin/docker rm vlm-e1-dl
```
로그 끝에 `ALL_DONE`이 나온 뒤에 컨테이너를 지운다. 2026-12-23 실행: 세 모델 모두 `ALL_DONE`까지 완료(이미지의 `hf` 사용, 토큰 없음).

## 4. 기동 (한 번에 하나. `vlm-e0` 등 다른 컨테이너가 GPU를 쓰는 동안에는 띄우지 않음)
옵션은 E0-1 기준선 실행과 같다(스모크 값, 채택값 아님). GPU는 5080 UUID만, `all` 금지.
```
IMG=vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56
GPU=GPU-69ff16c5-6279-eea8-570c-67d744a86679

# Qwen3-VL-4B (기준선)
~/bin/docker run -d --name vlm-e1-qwen3-vl-4b --device nvidia.com/gpu=$GPU --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3-VL-4B-Instruct:/models/Qwen3-VL-4B-Instruct:ro $IMG /models/Qwen3-VL-4B-Instruct --served-model-name qwen3-vl-4b \
  --dtype bfloat16 --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":0}'

# Qwen3.5-4B
~/bin/docker run -d --name vlm-e1-qwen3.5-4b --device nvidia.com/gpu=$GPU --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3.5-4B:/models/Qwen3.5-4B:ro $IMG /models/Qwen3.5-4B --served-model-name qwen3.5-4b \
  --dtype bfloat16 --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":0}'

# Qwen2.5-VL-3B
~/bin/docker run -d --name vlm-e1-qwen2.5-vl-3b --device nvidia.com/gpu=$GPU --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen2.5-VL-3B-Instruct:/models/Qwen2.5-VL-3B-Instruct:ro $IMG /models/Qwen2.5-VL-3B-Instruct --served-model-name qwen2.5-vl-3b \
  --dtype bfloat16 --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":0}'

# Gemma-4-E2B
~/bin/docker run -d --name vlm-e1-gemma-4-e2b --device nvidia.com/gpu=$GPU --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/gemma-4-E2B-it:/models/gemma-4-E2B-it:ro $IMG /models/gemma-4-E2B-it --served-model-name gemma-4-e2b \
  --dtype bfloat16 --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":0,"audio":0}'
```
확인과 내리기(내가 띄운 `vlm-e1-*`만):
```
~/bin/docker logs -f vlm-e1-qwen3.5-4b
curl -s http://127.0.0.1:8000/v1/models
~/bin/docker rm -f vlm-e1-qwen3.5-4b
nvidia-smi
```

피크 VRAM(명세 8.1)은 서버에서 모델마다 따로 남긴다. 러너를 돌리기 전에 켜고 끝나면 끈다.
```
nohup nvidia-smi -i GPU-69ff16c5-6279-eea8-570c-67d744a86679 --query-gpu=timestamp,memory.used --format=csv -l 1 > ~/e1_vram_<프로필>.csv 2>/dev/null &
kill %1
```

### 모델 하나의 순서
1. `vlm-e0`가 내려갔는지 `nvidia-smi`로 확인
2. 위 기동 명령 → `curl -s http://127.0.0.1:8000/v1/models`에 이름이 뜰 때까지 대기 → VRAM 기록 시작
3. PC에서(SSH 터널 연 상태) `python experiments/E1/run_e1.py --profile <프로필> --tag r1`
4. VRAM 기록 종료 → `~/bin/docker rm -f vlm-e1-<프로필>` → 다음 모델

## 5. vLLM v0.35.0 지원 (문서 확인)
| 모델 | 지원 목록(`docs/models/supported_models.md`, v0.35.0) | 주의 |
|---|---|---|
| Qwen3.5-4B | `Qwen3_5ForConditionalGeneration` 있음(예시는 9B) | 모델 카드는 출시 당시 nightly vLLM을 요구했음. 사고가 기본이라 요청에 `enable_thinking=false` |
| Qwen2.5-VL-3B | `Qwen2_5_VLForConditionalGeneration` 있음(3B가 예시) | 전처리가 공식 저장소와 약간 다를 수 있다고 적힘 |
| Gemma-4-E2B | `Gemma4ForConditionalGeneration` 있음(E2B가 예시) | 채팅 템플릿 기본이 사고 끔 |

## 불확실한 점
- 팀 이미지에서 세 모델이 실제로 뜨는지, 이미지의 `transformers` 버전(v0.35.0 요구 범위는 `>=5.16.1,<5.26.0`).
- 0.90 설정에서 KV 캐시가 충분한지.
- Gemma 4는 이미지당 토큰 예산(70~1120)이 있어 다른 모델과 보는 해상도가 다를 수 있다. 기본값 그대로 두고 `prompt_tokens`를 함께 본다. 좌표 표기 순서가 다를 가능성도 확인하지 못했다.
- Qwen2.5-VL은 0~1000 상대 좌표가 원래 표기와 다를 수 있다(추정). Qwen2.5-VL 3B는 연구용 라이선스다.
