# E4 LOG (날짜순, 추가만)

## 2026-12-09 E4 1차 러너 추가  (실측 없음, results 폴더 없음)
- 변경: `experiments/E4/e4_1_latency.py` 추가. `mock/qwen3mock_split.py`를 import해 같은 프롬프트·검증으로 quick/clip을 보낸다.
  - 모드: `serial`(한 줄) / `concurrent`(큐 분리의 클라이언트 쪽, 같은 서버에 동시 전송) / `split`(quick·clip 서버 분리)
  - 시나리오: `alone`(quick 단독), `worst`(카메라 1·2·4대가 동시에 clip 시작, `--quick-offset-sec` 뒤 카메라마다 quick 1건)
  - 지표: quick `wall_ms`(도착~응답), 한 줄 대기, 호출 시간, TTFT, 실패 수. clip도 같이 기록
- 이유: E4 1차 = 기준선 모델로 VLM 단독 지연을 재서 처리 분리 방식을 정한다(12/19 브리핑).
- 수치: 없음. 이 PC(MX450 2GB, Ollama에 VL 모델 없음)에서는 실측 불가. 가짜 서버로 모드별 동작만 확인(결과로 쓰지 않음).
- 가정: `--quick-offset-sec` 기본 0.3초는 명세 값이 아니라 임시 값. run마다 meta.json에 남긴다.
- 다음: 5080 서버에 SSH 터널(quick 11435, clip 11437)을 열고 run01 실행. 원본 정밀도 vLLM이 아니면 meta.json의 `precision`·`serving_image_tag_options`를 채우지 말고 예비 측정으로 표시. VRAM·엔진 동시 가동·서버 우선순위 스케줄링은 이 러너로 못 잰다.

## 2026-12-09 3.3 서빙 스모크 (5080 서버, 수치 측정 아님, results 폴더 없음)
- 변경: 팀 GPU 서버(RTX 5080 16GB, Ubuntu 26.04, 드라이버 595.112.07/CUDA 13.2)에서 podman(compose는 podman 연결)으로 `vllm/vllm-openai:v0.35.0` + `Qwen/Qwen3-VL-4B-Instruct`(리비전 `ebb281ec70b05090aa6165b016eac8ec08e71b17`, BF16, safetensors sha256 앞 16자리 일치 확인)를 띄웠다. `trust_remote_code` 미사용, `HF_HUB_OFFLINE=1`, 포트는 127.0.0.1:8000만.
- 확인한 것: GPU CDI(`nvidia.com/gpu=all`)로 컨테이너에서 5080이 보임. 모델 로딩 시 메모리 8.44GiB(가중치 8.27GiB), `/v1/models` 응답 `max_model_len` 16384, 텍스트 요청 1건 정상 응답(`finish_reason: stop`).
- 실패 1건: `--max-model-len 16384 --gpu-memory-utilization 0.85`에서 기동 실패. vLLM 오류 `2.25 GiB KV cache is needed ... larger than the available KV cache memory (2.1 GiB)`, 추정 최대 길이 15296. 같은 조건에서 `--gpu-memory-utilization 0.90`으로 올리면 기동. 이때 GPU 메모리 12513MiB/16303MiB(nvidia-smi, 한 시점 값).
- 사용한 스모크 값(채택 아님): `--max-model-len 16384`, `--gpu-memory-utilization 0.90`, `--limit-mm-per-prompt {"image":16,"video":0}`. E5에서 측정해 정할 값이고 YOLO 엔진 2개와 함께 쓸 때의 값이 아니다.
- 미측정/미확인: 지연(p50/p95), 콜드 스타트 시간, 이미지 입력 요청, 큐 분리·우선순위 동작, 엔진 동시 가동 VRAM. 터미널에 찍힌 응답 JSON에 `"refusal":nnull`로 보이는 표시가 있었으나 터미널 표시 문제인지 확인하지 못함.
- 다음: SSH 터널로 이 PC에서 8000에 접속해 `e4_1_latency.py`를 `--base http://127.0.0.1:8000/v1 --model qwen3-vl-4b`로 run01(예비). 위 vLLM 설정이 원본 정밀도(BF16)이므로 meta.json의 `precision`·서빙 옵션을 채울 수 있다.

## 2026-12-09 E4 1차 run01 (예비 측정)  results/E4/20261209_170845_run01
- 조건: 5080 서버 vLLM(`vllm/vllm-openai:v0.35.0`, Qwen3-VL-4B-Instruct 리비전 `ebb281ec70b05090aa6165b016eac8ec08e71b17`, BF16, `--max-model-len 16384 --gpu-memory-utilization 0.90`, 위 스모크 값·채택 아님)를 이 PC에서 SSH 터널(127.0.0.1:8000)로 호출. 클라이언트-서버 사이 네트워크·터널 시간이 wall에 포함됨. `meta.json`의 `precision`·`model_revision_hash`는 러너가 null로 남겼고 위 값은 여기에만 기록(폴더는 수정 안 함).
- 입력: `D:\gpu_test\clip.mp4`(5일 데모 영상), 유형 배회, 모드 serial/concurrent, 카메라 1·2·4, repeat 10, warmup 1, `--quick-offset-sec` 0.3(임시값). 호출 실패 0건(전 구간).
- quick wall p50/p95 (ms, n=10이라 p95≈최댓값):
  - 단독(카메라 1): 363.3 / 432.4
  - serial worst: 1대 4568.0 / 4670.0, 2대 9250.8 / 9450.7, 4대 18607.2 / 19167.1
  - concurrent worst: 1대 395.9 / 402.5, 2대 399.0 / 421.7, 4대 424.3 / 434.8
- clip wall p50 (ms): serial 1대 4515.9, 2대 6754.2, 4대 11260.5 / concurrent 1대 4527.6, 2대 4758.3, 4대 4987.8
- 해석(측정 범위 안): 한 줄로 보내면 quick이 앞선 clip을 기다려 카메라 수에 따라 4.6~18.6초까지 늘고, 같은 서버에 동시에 보내면 quick은 단독 대비 약 +30~60ms(p50) 수준이었다. 다만 clip 4건 동시 + quick 1건 조건이고 서버 우선순위 스케줄링·YOLO 동시 가동·VRAM은 재지 않았다. 합격 기준은 1/9 확정 전이라 판정 안 함.
- 한계: 영상 1개, 카메라별 이벤트 발생률 미반영, 터널 경유. 큐 분리 vs 모델 서빙 분리(split)는 아직 측정 안 함.

## 2026-12-09 러너 import 경로 변경 (실측 없음)
- 변경: PR #7(`mock/` -> `vlm/`)을 exp/E4에 병합하고 `e4_1_latency.py`의 import를 `from vlm import core as m`으로 바꿨다. 로직·옵션 변경 없음.
- run01(`results/E4/20261209_170845_run01`)은 옛 이름 `mock/qwen3mock_split.py`로 실행한 결과다. core의 프롬프트·검증·호출 코드는 이름 변경 전후 같지만 재실행으로 같은 수치가 나오는지는 확인하지 않았다.
- 확인: 가짜 서버 `--demo` 실행으로 serial·concurrent 동작 확인(수치는 결과 아님, 저장 위치도 results/E4 밖).

## 2026-12-10 E4-1 러너: datasets 장면 입력 추가, 서버에서 직접 실행 (실측 없음, results 폴더 없음)
- 변경: `e4_1_latency.py`에 `--scenes sample-fall,sample2-loiter`(+`--datasets-root`, `--sample-camera` 기본 C1, `--sample2-view` 기본 c1) 추가. 장면별로 raw·요약 행을 따로 쓰고 장면 2개 이상이면 `ALL`(전 장면 합산) 행을 더한다. summary.csv에 `scene`, 입력·출력 토큰 통계 열 추가. 기존 `--video`/`--frames`/`--demo` 방식은 그대로(장면 이름 `single`). `datasets/`는 읽기만 한다.
- 이유: primary test는 영상 1개(`clip.mp4`)·고정 bbox였다. 보강된 데이터셋으로 유형(쓰러짐·배회)과 해상도(4K·FHD)가 다른 입력에서 재기 위해.
- 입력 규칙(가정 포함): 쓰러짐 = Sample 낙상 장면의 지정 카메라 영상 1개씩(장면 3개), `started_at` = 라벨 `fall_start_frame`/영상 fps. 배회 = Sample2 `lo_e1281`의 지정 시점. 정답 이벤트 시각이 없고 근거 `frame_id` fps가 미확정이라 `started_at`을 영상 끝 − N초로 **가정**했고 bbox는 근거 첫 항목(시각 매핑 안 함). Sample은 대상 bbox 라벨이 없어 `--bbox` 고정값(`0.1,0.2,0.3,0.9`)을 쓴다. 지연 측정용이라 정답 시각·bbox 정확도는 이 실험의 지표가 아니다. 장면별 구간·프레임 수·bbox 출처는 run마다 `meta.json`에 남는다.
- 실행 위치: 터널(127.0.0.1:8000)이 아니라 5080 서버에서 직접 실행한다. 이 경우 primary test에 섞여 있던 터널·네트워크 시간이 wall에서 빠진다(같은 조건 비교가 아님). 서버에 코드, 필요한 데이터(Sample 낙상 영상·라벨, Sample2 `lo_e1281`), 파이썬 환경(requests, opencv, pillow)이 있어야 한다.
- 확인: 가짜 서버로 장면 4개 읽기, serial·concurrent 집계, 장면별+ALL 행 확인(수치는 결과 아님). 단위 테스트 83건 통과.
- 미확인/미측정: 실제 서버 지연, VRAM, 서버에 데이터·환경이 준비됐는지, 서버 도착 후 vLLM 설정(스모크 값, 채택 아님).

## 2026-12-10 서버에 opencv 없음 -> 장면을 프레임 폴더로 미리 저장 (실측 없음, results 폴더 없음)
- 상황: 5080 서버(team2)에 git·pip·opencv가 없고 `sudo apt`가 거부됐으며 venv도 `ensurepip` 부재로 만들어지지 않았다. 시스템 패키지는 바꾸지 않았다.
- 변경: `e4_1_latency.py`에 `--dump-scenes DIR`(이 PC에서 `--scenes` 장면을 프레임 JPEG + `scene.json`으로 저장하고 끝, datasets/ 안에는 쓰지 않음)와 `--scenes-dir DIR`(저장된 폴더로 측정, opencv·datasets/ 불필요)를 추가했다.
- 영향: 영상 디코딩·리사이즈는 이 PC에서 하고 서버에서는 JPEG을 읽어 서버(vLLM)로 보내므로, 측정하는 구간(요청 전송~응답)은 같다. 프레임 fps(2.0)·긴 변(640)은 저장할 때 값이고 `meta.json`의 `prepared`에 남는다.
- 확인: opencv를 막은 상태(`sys.modules['cv2']=None`)에서 가짜 서버로 4개 장면 실행 확인(수치는 결과 아님). 단위 테스트 83건 통과.
- 미확인: 서버에서 실제 실행, 서버 파이썬 3.14와의 호환(requests·PIL은 import 확인됨).
