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

## 2026-12-10 E4-1 본 측정 run01 (serial·concurrent, 서버 직접 실행)  results/E4/20261210_130759_run01
- 조건: 5080 서버에서 러너를 직접 실행(터널 없음, `http://127.0.0.1:8000`). vLLM `vllm/vllm-openai:v0.35.0`, Qwen3-VL-4B-Instruct(리비전 `ebb281ec70b05090aa6165b016eac8ec08e71b17`), BF16, `--max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt {"image":16,"video":0}`(스모크 값, 채택 아님), served-model-name `qwen3-vl-4b`. 컨테이너 `vlm-model-smoke`. `meta.json`의 precision·revision은 러너가 null로 남겼고 위 값은 여기에만 기록.
- 입력: `--scenes-dir`(이 PC에서 `--dump-scenes`로 미리 뽑은 프레임, fps 2.0·긴 변 640). 장면 4개 = Sample 쓰러짐 3(`00003_H_A_FY_C1`·`00015_H_A_SY_C1`·`00151_H_A_BY_C1`, 4K) + Sample2 배회 1(`lo_e1281_c1`, FHD). quick = 이미지 1장, clip = 이미지 8장. 모드 serial·concurrent, 카메라 1·2·4, repeat 10, warmup 1, `--quick-offset-sec` 0.3(임시값). 호출 실패 0건(전 구간).
- quick wall p50/p95 (ms, 장면 합산 `ALL`, n=40/80/160, p95≈최댓값):
  - 단독: serial 343.7 / 393.9, concurrent 343.5 / 393.3
  - serial worst: 1대 5539.4 / 5972.0, 2대 10755.5 / 12243.2, 4대 21477.3 / 24776.7
  - concurrent worst: 1대 380.7 / 431.8, 2대 383.9 / 400.5, 4대 421.5 / 453.1
- clip 호출 시간 p50/p95 (ms, 구간 대기 N=3초 제외, 명세 정의로는 +3000):
  - serial: 1대 5496.3 / 5931.1, 2대 7725.0 / 11858.2, 4대 13067.2 / 23706.8
  - concurrent: 1대 5365.0 / 5941.2, 2대 5618.4 / 6258.0, 4대 5900.1 / 6521.0
- 해석(측정 범위 안): 한 줄이면 quick이 카메라 수에 거의 비례해 늘었고(1→2→4대 5.5→10.8→21.5초), 같은 서버로 동시에 보내면 4대에서도 단독 대비 약 +78ms(p50)였다. 대신 clip이 1대 5.4초→4대 5.9초로 약 0.5초 늘었다. 합격 기준은 1/9 확정 전이라 좋다·나쁘다는 판정하지 않았다.
- 한계: 같은 입력을 반복(캐시 효과 가능, 단독 quick의 p50≈p95), repeat 10, 장면 합산, 최악의 경우 하나만(카메라별 이벤트 발생률 미반영), 서버 설정은 스모크 값, VRAM 피크·YOLO 동시 가동·split 미측정. 정답 이벤트 시각은 가정(배회).
- 12/09 예비 측정(`20261209_170845_run01`, 터널 경유·영상 1개)과 입력·경로가 달라 수치를 직접 비교하지 않는다. 예비 측정의 폴더 이름 `run01`은 옛 이름이다.

## 2026-12-10 E4-1 우선순위 스케줄링 확인 run02 / run03 (concurrent만)  results/E4/20261210_141543_run02-prio-off, 20261210_142728_run03-prio-on
- 변경: 러너에 `--priority-quick`·`--priority-clip` 추가(요청 본문에 `priority`를 덧붙임, 값이 작을수록 먼저). 공용 `vlm/core.py`는 수정하지 않고 러너 안에서 요청 직전에 덧붙인다. 지정하지 않으면 보내지 않는다. 가짜 서버로 값이 실려 가는지 확인(결과 아님).
- 조건: run01과 같은 모델·입력·반복. 서버만 `--scheduling-policy priority`를 더해 새로 띄움(컨테이너 `vlm-e4-prio`, 그 외 인자 동일). run02 = priority 안 보냄, run03 = quick 0 / clip 10. 모드 concurrent, 카메라 1·2·4, repeat 10, warmup 1. 호출 실패 0건. 서버가 `priority` 필드를 거부하지 않음(스모크로 확인).
- quick wall p50/p95 (ms, ALL) 없음(run02) → 있음(run03): 단독 327.8/344.4 → 329.4/344.0, 1대 374.8/382.5 → 376.0/383.5, 2대 381.5/412.7 → 386.7/415.7, 4대 415.3/434.2 → 412.7/440.9.
- clip 호출 시간 p50/p95 (ms) 없음 → 있음: 1대 5590.1/5941.3 → 5372.2/5940.6, 2대 5650.5/6254.9 → 5652.6/6259.3, 4대 5890.3/6522.2 → 5873.3/6518.4.
- 해석: 우선순위를 실어도 quick은 달라지지 않았다(차이는 측정 흔들림 범위). 카메라 4대(요청 8건)에서는 서버가 요청을 대기열에 세우지 않고 동시에 처리해서 우선순위가 작동할 일이 없었던 것으로 **추정**한다(서버 내부 지표로 확인하지 않음). 따라서 이 범위에서는 우선순위 설정 없이도 quick이 0.4초대로 유지됐다. 우선순위가 실제로 동작하는지는 이 실험으로 증명되지 않았다(요청이 거부되지 않았다는 것까지만 확인).
- 미측정: 서버 용량을 넘겨 줄을 세운 경우(예: `--max-num-seqs` 축소 스트레스, 명세 범위 밖), 긴 입력 분할, split. run02는 run01(정책 기본값)과 같은 조건끼리 일관됨(4대 quick 415.3 vs 421.5).
- 정리: 컨테이너 `vlm-e4-prio` 삭제 확인(`podman ps` 빈 목록).

## 2026-12-11 실험 이름 정리: podman 측정은 `podman-` 접두, Docker 측정이 정식 (실측 없음, 폴더 변경 없음)
- 이유: 팀 GPU 서버의 정식 런타임을 Docker(rootless)로 보고 이후 측정은 Docker로 한다(사용자 결정, 12/11). 앞서 podman으로 한 측정은 같은 모델·설정이지만 런타임이 다른 선행 측정이다.
- 대응표(결과 폴더 이름은 바꾸지 않고, 여기서만 부르는 이름을 정한다. 위 항목의 옛 이름과 경로는 그대로 둔다):
  - `results/E4/20261209_170845_run01` = **primary test** (12/09 예비 측정, podman, 터널 경유, 영상 1개)
  - `results/E4/20261210_130759_run01` = **podman-run01** (12/10, podman, 서버 직접 실행, 장면 4개, serial·concurrent)
  - `results/E4/20261210_141543_run02-prio-off` = **podman-run02-prio-off**
  - `results/E4/20261210_142728_run03-prio-on` = **podman-run03-prio-on**
- 앞으로: Docker로 하는 측정은 접두 없이 `run01`, `run02-prio-off`, `run03-prio-on`으로 쌓는다. 폴더 이름은 날짜가 앞에 붙어 어제 폴더와 겹치지 않는다.
- podman 측정과 Docker 측정을 같이 쓸 때는 런타임이 다르다는 점을 같이 적고, 비교하기 전에는 같다/다르다고 쓰지 않는다. `meta.json`의 런타임 칸(`serving_image_tag_options`)은 러너가 `--serving-note`로 받은 글을 적는다(podman 측정 폴더에는 이 칸이 비어 있고 런타임은 위 항목 본문에만 있다).

## 2026-12-11 podman 결과를 `results/E4/past/`로 이동 (내용 변경 없음)
- 이유: 정식 기준이 Docker로 바뀌어(위 항목) podman 결과는 이후 정식 측정과 섞이지 않게 `past/` 아래로 옮긴다. 파일 내용은 수정하지 않고 폴더 위치만 바꿨다(`git mv`, 파일 83개 이름 변경으로 확인).
- 옛 경로 -> 새 경로 (위쪽 LOG 항목들에 적힌 경로는 그대로 두고, 아래 새 경로로 읽는다):
  - `results/E4/20261209_170845_run01` -> `results/E4/past/20261209_170845_run01` (primary test)
  - `results/E4/20261210_130759_run01` -> `results/E4/past/20261210_130759_run01` (podman-run01)
  - `results/E4/20261210_141543_run02-prio-off` -> `results/E4/past/20261210_141543_run02-prio-off` (podman-run02-prio-off)
  - `results/E4/20261210_142728_run03-prio-on` -> `results/E4/past/20261210_142728_run03-prio-on` (podman-run03-prio-on)
- 이 경로를 쓰는 다른 문서: `README.md`(E4 체크리스트)와 `docs/CLAUDE_CODE_SPEC.md`가 12/09 primary test 옛 경로를 적고 있다. 공용 문서라 이 브랜치에서 고치지 않고 main에서 고친다.
- 새 Docker 측정은 `results/E4/<날짜_시각>_run01/` 등 `results/E4/` 바로 아래에 쌓는다(`past/`는 podman 결과 보관용).

## 2026-12-11 E4-1 Docker 재측정 run01 / run02-prio-off / run03-prio-on  results/E4/20261211_103731_run01, 20261211_131559_run02-prio-off, 20261211_132738_run03-prio-on
- 목적: 12/10 podman 측정 3건을 같은 조건으로 Docker(rootless)에서 다시 측정한다. 이후 정식 기준은 이 Docker 측정이다(아래 `past/`의 podman 결과는 선행 측정).
- 조건: 서버 직접 실행(터널 없음), 장면 4개(`--scenes-dir scenes`), BF16, 모델 `Qwen3-VL-4B-Instruct` rev `ebb281ec70b05090aa6165b016eac8ec08e71b17`, vLLM v0.35.0, 서버 옵션은 podman 때와 같음(`--max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt {"image":16,"video":0}`, 스모크 값이며 채택값 아님). run01 = 정책 기본값(컨테이너 `vlm-e4`), run02/run03 = `--scheduling-policy priority` 추가(컨테이너 `vlm-e4-prio`). run01 serial·concurrent, run02/03 concurrent만, 카메라 1·2·4, repeat 10, warmup 1, quick-offset 0.3초. 호출 실패 0건(세 폴더 모두 summary.csv 실패 합 0).
- 런타임: Docker 29.10.1 rootless, 이미지 `vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56`(id `626d4b152473`, Docker에서 새로 pull, 다이제스트로 고정). GPU RTX 5080 16GB, 모델 로딩 후 12,497MiB 사용. 값은 `meta.json`의 `serving_image_tag_options`에 기록.
- **이미지가 podman 측정과 다르다**: 같은 태그 `v0.35.0`인데 podman 이미지(id `0fcb2f51127d`, 다이제스트 `sha256:d1fdd7c6…cbef0`)와 Docker 이미지(id `626d4b152473`, 다이제스트 `sha256:626d4b15…3c56`)의 id·다이제스트·레이어 해시(`RootFS.Layers` JSON의 sha256: Docker `fea53198…`, podman `26690981…`)가 모두 다르다. 같은 내용을 런타임이 다르게 표기한 것일 수도 있고 태그가 다른 빌드를 가리키게 된 것일 수도 있어 이 기록만으로는 가를 수 없다. 따라서 podman과 Docker의 차이는 런타임 차이와 이미지 차이가 섞여 있다.
- 같은 서버 상황: run01 측정 중에는 다른 컨테이너가 없었고, 팀원이 띄운 `team2-mediamtx`(`dockisig/mediamtx-cam1:1.1.0`)는 run01 종료(11:16:18, KST) 26초 뒤(11:16:44)에 생성됐다. run02(13:15:59 시작)·run03(13:27:38 시작)은 이 컨테이너가 떠 있는 상태에서 측정했다(GPU 사용 여부는 확인하지 않음, CPU·네트워크는 공유 가능). podman 측정 때는 다른 컨테이너가 없었다.
- Docker run01 결과, quick wall p50/p95 (ms, ALL): 단독 328.4/345.7(serial), 329.0/345.9(concurrent). serial worst 1대 5558.5/5975.5, 2대 11077.3/12248.9, 4대 22112.5/24783.8. concurrent worst 1대 373.5/385.0, 2대 390.1/445.3, 4대 422.3/481.7. clip 호출 시간(N 제외): serial 1대 5529.4/5932.4, 2대 7871.1/11861.5, 4대 13287.3/23707.5. concurrent 1대 5487.6/5940.8, 2대 5669.2/6537.8, 4대 5808.7/6521.4.
- Docker run02(priority 안 보냄) → run03(quick 0 / clip 10), quick wall p50/p95: 단독 343.5/346.0 → 330.7/345.9, 1대 376.5/384.9 → 380.5/384.6, 2대 384.5/402.4 → 382.5/402.6, 4대 413.0/435.1 → 414.6/431.8. clip 호출 시간: 1대 5368.4/5682.9 → 5486.9/5968.4, 2대 5676.8/6213.8 → 5679.7/6263.5, 4대 5904.4/6535.8 → 5916.8/6534.0.
- podman 측정(`past/`)과 나란히 본 결과(같다/다르다 판정은 하지 않음): 경향은 같다(serial은 카메라 수에 비례해 늘어 4대 quick p50 22112.5 대 21477.3, concurrent는 4대에서도 quick 0.42초대: 422.3 대 421.5). 단독·1~2대 quick은 Docker가 몇 ms~십수 ms 차이로 나뉘고(예: 단독 328.4 대 343.7, concurrent 2대 390.1 대 383.9) 방향이 일정하지 않다. 반복 10회로는 측정 흔들림과 런타임·이미지 차이를 가르지 못한다.
- 우선순위: podman 때와 같이 카메라 4대 이하에서는 우선순위를 줘도 quick이 달라지지 않았다. 서버가 요청을 줄 세우지 않았기 때문일 가능성이 높으나 서버 내부 지표로 확인하지 않았다. 우선순위가 실제로 동작하는지는 증명되지 않았다.
- 미측정: split(별도 GPU 필요), 우선순위 실동작(`--max-num-seqs` 축소 조건), 캐시 끈 재측정, 반복 20~30회, 카메라 8·16대. 합격선은 1/9까지 미정이라 좋다/나쁘다는 판단하지 않는다.
- 정리: 컨테이너 `vlm-e4`, `vlm-e4-prio`는 내가 삭제(`team2-mediamtx`는 팀원 것이라 건드리지 않음). 서버에 남은 파일: `~/docker_run0{1,2,3}.log`, `~/smoke_res_docker`.

## 2026-12-11 E4-1 우선순위 실동작 확인 run04 / run05 (서버 동시 처리 2건으로 제한, concurrent만)  results/E4/20261211_155057_run04-seqs2-prio-off, 20261211_160652_run05-seqs2-prio-on
- 목적: run02/run03에서는 요청이 줄을 서지 않아 우선순위가 작동할 일이 없었던 것으로 추정했다. 서버가 동시에 처리하는 요청 수를 일부러 줄여 줄이 서는 조건에서 우선순위가 quick을 앞세우는지 본다. 이 조건은 **스트레스 시험이며 명세 범위 밖, 채택값 아님**이다.
- 조건: Docker 29.10.1 rootless, 이미지 `vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56`, 서버 옵션은 run02/run03과 같고 `--scheduling-policy priority`에 **`--max-num-seqs 2`**를 더함(2는 내가 정한 시험값, 명세에 값 없음). 컨테이너 `vlm-e4-seqs`. run04 = priority 안 보냄, run05 = quick 0 / clip 10. 모드 concurrent, 카메라 1·2·4, 장면 4개, repeat 10, warmup 1, quick-offset 0.3초. 호출 실패 0건. 측정 중 팀원 컨테이너 `team2-mediamtx`가 떠 있었다.
- quick wall p50/p95 (ms, ALL) 우선순위 없음(run04) → 있음(run05): 단독 340.9/349.3 → 329.7/345.1, 1대 374.2/385.0 → 375.8/384.8, 2대 5679.8/6315.3 → 5681.4/6312.1, **4대 11410.1/12905.4 → 5763.5/6671.9**.
- clip wall p50/p95 (ms) 없음 → 있음: 1대 5358.0/5514.8 → 5346.2/5378.2, 2대 5664.5/6267.2 → 5667.7/6263.3, 4대 8369.7/12506.7 → 8689.7/13214.1.
- 관찰: 동시 처리 2건으로 줄이면 quick이 서버 대기열에서 clip 뒤에 서서 2대에서 약 5.7초, 4대에서 약 11.4초로 밀렸다(제한 없는 run02는 4대 413.0ms). 우선순위를 주면 4대에서 quick이 약 11.4초에서 약 5.8초로 줄었고(약 절반) clip은 8.4초에서 8.7초로 조금 늘었다. 2대에서는 차이가 없었다(2건이 이미 두 자리를 clip이 차지해 quick이 빈 자리를 기다리는 구조로 **추정**, 우선순위로 실행 중인 요청을 중단시키지는 않는 것으로 보임, 서버 내부 지표로 확인하지 않음).
- 해석: 줄이 서는 조건에서는 우선순위가 대기 중인 quick을 앞세우는 효과가 관찰됐다(4대). 즉 run02/run03에서 효과가 없었던 것은 줄이 안 서서라는 추정과 맞는 결과이나, 서버 대기열 지표로 직접 확인한 것은 아니다. 우선순위를 줘도 quick은 실행 중인 clip이 끝나기를 기다려야 해서 4대 quick이 약 5.8초로, 제한 없는 조건(약 0.4초)과는 크게 다르다. 이 조건은 서버 용량을 인위적으로 낮춘 것이라 실제 운영 값으로 옮기지 않는다.
- 한계: 반복 10회라 p95는 최댓값에 가깝고, 시험값 2 하나만 봤다(다른 값 미측정). 같은 서버에 mediamtx가 떠 있었다. 합격선 미정이라 좋다/나쁘다는 판단하지 않는다.
- 미측정: `--max-num-seqs` 다른 값, 캐시 끈 재측정, 반복 20~30회, 카메라 8·16대, split.
- 정리: 컨테이너 `vlm-e4-seqs` 삭제(GPU 15MiB 확인), `team2-mediamtx`는 팀원 것이라 건드리지 않음. 서버에 남은 파일: `~/docker_run0{4,5}.log`.

## 2026-12-11 E4-1 캐시 끈 재측정 run06-cache-off (serial·concurrent)  results/E4/20261211_163028_run06-cache-off
- 목적: run01은 같은 입력을 10회 반복하고 카메라 K대가 같은 장면을 쓰므로 캐시(prefix·멀티모달 전처리)가 도왔을 수 있다. 캐시를 끄고 run01과 같은 조건으로 다시 잰다.
- 조건: run01과 같다(Docker 29.10.1 rootless, 이미지 `vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56`, BF16, 모델 rev `ebb281ec70b05090aa6165b016eac8ec08e71b17`, 정책 기본값, serial·concurrent, 카메라 1·2·4, 장면 4개, repeat 10, warmup 1, quick-offset 0.3초) + 서버 옵션 `--no-enable-prefix-caching --mm-processor-cache-gb 0`. 서버 로그에서 `enable_prefix_caching False`, `mm_processor_cache_gb 0.0` 확인. **인코더 캐시는 서버가 `Raising encoder_cache_size from 2048 to 16384 tokens so one image item fits`로 자동 상향해 별개로 남아 있으므로 모든 캐시를 껐다고는 하지 않는다.** 컨테이너 `vlm-e4-nocache`. 호출 실패 0건. 측정 중 `team2-mediamtx`가 떠 있었다(run01 때는 없었음).
- run01(캐시 기본값) → run06(캐시 끔), wall p50/p95 (ms, ALL):
  - quick 단독: serial 328.4/345.7 → 365.8/382.2, concurrent 329.0/345.9 → 367.3/381.4.
  - serial worst quick: 1대 5558.5/5975.5 → 5708.6/6291.7, 2대 11077.3/12248.9 → 11537.0/12873.6, 4대 22112.5/24783.8 → 23203.0/26044.8 (약 +3~5%).
  - concurrent worst quick: 1대 373.5/385.0 → 403.5/426.6, **2대 390.1/445.3 → 679.9/708.1, 4대 422.3/481.7 → 1305.0/1347.0**.
  - concurrent worst clip(호출 시간, N 제외): 1대 5487.6/5940.8 → 5797.1/6020.5, 2대 5669.2/6537.8 → 6263.6/6761.6, 4대 5808.7/6521.4 → 7315.8/7960.5.
  - serial worst clip: 1대 5529.4/5932.4 → 5654.6/6210.1, 2대 7871.1/11861.5 → 8255.7/12413.9, 4대 13287.3/23707.5 → 13938.1/24825.8.
- 관찰: 캐시를 끄면 한 줄(serial)은 약 3~5% 늘어 큰 차이가 없었고, **동시 전송(concurrent)의 quick이 카메라가 늘수록 크게 늘었다**(4대 약 0.42초 → 약 1.31초, 약 3.1배). concurrent clip도 4대에서 약 5.8초 → 약 7.3초. 단독 quick은 약 +12%(329 → 367). 경향(한 줄은 카메라 수에 비례해 밀리고 동시 전송이 훨씬 빠르다)은 유지됐다.
- 해석(추정, 서버 내부 지표로 확인하지 않음): run01의 동시 전송 수치는 같은 입력 반복·카메라 간 같은 장면 사용으로 캐시 도움을 받았을 가능성이 있다. 카메라마다 다른 장면이 들어오는 실제 입력은 캐시를 끈 값에 더 가까울 수 있다. 어느 캐시(prefix, 전처리)가 얼마나 기여하는지는 가르지 못했다(둘을 같이 껐다).
- mediamtx 혼입 여부: run06에는 mediamtx가 있었고 run01에는 없었다. 다만 mediamtx가 떠 있던 캐시 기본값 측정(run02·run03)의 4대 quick은 413.0·414.6ms로 run01(422.3)과 같았으므로 mediamtx만으로는 이 차이를 설명하기 어렵다(같은 서버 상황의 직접 비교는 아님).
- 한계: 반복 10회라 p95는 최댓값에 가깝다. 두 캐시를 함께 껐고 인코더 캐시는 켜져 있다. 합격선이 정해지지 않아 좋다/나쁘다는 판단하지 않는다. 이 결과로 run01~run05의 동시 전송 수치를 폐기하지는 않으며, 입력이 반복·공유되는 조건의 값으로 읽는다.
- 미측정: 캐시를 하나씩 끈 분리, 카메라마다 서로 다른 장면을 쓰는 조건, 우선순위(캐시 끈 상태), 반복 20~30회, 카메라 8·16대, split.
- 정리: 컨테이너 `vlm-e4-nocache` 삭제(GPU 15MiB 확인, 17:13), `team2-mediamtx`는 건드리지 않음. 서버에 남은 파일: `~/docker_run06.log`.

## 2026-12-14 split 측정 계획과 가설 (측정 전, 실측 없음)  — 총괄 세션이 전한 계획을 옮겨 적음
- 출처: 총괄 세션(VLM split 측정용 GPU 추가 검토)이 교차 세션 메시지로 전한 내용이다. 팀장 측 제안(RTX 4060 Ti 16GB 추가)을 사용자가 검토한 결과라고 전해졌고, 이 세션은 사용자에게 직접 확인하지 못했다. **하드웨어(4060 Ti)가 아직 없고 장착·엔진(YOLO) 일정 대기라 측정은 12/21 이후이며, 이 항목의 수치는 모두 가설이지 측정값이 아니다.** 서버·GPU 값은 실제로 확인하기 전까지 적지 않는다.
- 구성(계획): quick 서버 = RTX 4060 Ti 16GB + Qwen3-VL-4B BF16, clip 서버 = RTX 5080 16GB + Qwen3-VL-4B BF16. 같은 모델·리비전·BF16이라 모델 변경이나 정밀도 낮추기는 하지 않는다. GPU가 달라 절대값(초)을 5080의 기존 결과와 직접 비교하지 않고 "이 하드웨어 조합의 실측"으로 표시한다. 12/14~16에는 4060 Ti를 엔진(YOLO)이 쓰므로 측정할 수 없고, 측정 중에는 엔진을 내리고 그 사실을 기록한다.
- 측정 3개(계획): A = 4060 Ti 단독 서버, concurrent(alone + worst 카메라 1·2·4대). B = split(4060 Ti quick + 5080 clip), 같은 시나리오. C = 5080 단독 concurrent와 B의 clip 비교. 비교의 핵심은 A와 B의 quick(같은 GPU라 차이는 clip과 서버를 같이 쓰느냐뿐). 5080의 기존 serial·concurrent 값과 4060 Ti 값은 직접 비교하지 않는다.
- 용어(러너 기준): serial = 클라이언트가 한 줄로 처리, concurrent = 한 서버에 동시 전송(순서는 vLLM 스케줄러, 큐 분리, 우선순위는 선택), split = quick 서버와 clip 서버 분리(클라이언트 동작은 concurrent와 같고 주소만 다름, `--modes split --quick-base --clip-base`).
- 가설(측정 전, 맞는지 모름): (1) serial 대비 split의 quick 지연은 크게 줄 것(5080 serial 4대 quick 약 22초 기준). (2) concurrent 대비 split의 이득은 작을 수 있다(5080 concurrent 4대 quick은 캐시 기본값 0.42초, 캐시 끔 1.31초). 4060 Ti는 메모리 대역폭이 낮다고 알려져 있어(스펙은 미확인) quick 절대값이 5080 concurrent보다 클 수도 있다. (3) clip 지연은 거의 변하지 않을 것(quick 요청이 가벼움).
- 측정 조건(계획): 두 서버의 이미지 다이제스트(`vllm/vllm-openai@sha256:626d4b152473…3c56`)·모델 리비전·BF16·서버 옵션을 같게, GPU는 CDI로 UUID 지정. 캐시 끔(`--no-enable-prefix-caching --mm-processor-cache-gb 0`, run06 조건), 카메라마다 다른 장면(`--scenes-dir`), 반복 20~30. 4060 Ti에서 4B BF16 한 개가 실제로 뜨는지, 4대 clip 동시에서 KV 캐시 부족이 생기는지 확인하고, 부족하면 실패가 아니라 결과로 기록한다. 합격 기준은 1/9 전이라 판정하지 않고 수치만 기록한다.
- 일정: 분리 방식 결정은 명세상 12/19(E4 1차 후)인데 split은 12/21 이후라 그날은 split "미측정"으로 남는다(12/19는 concurrent 결과로 판단하고 split은 후속 확인으로 두자는 제안이 팀에 갈 예정이라고 전해짐, 결정 아님).
- 러너 변경: `--quick-note`, `--clip-note` 추가. split에서 서버별 GPU·이미지·옵션을 사람이 적어 `meta.json`의 `server_notes.quick`·`.clip`에 기록한다(러너가 확인하지 않음, 안 적으면 null이고 split 모드에서는 경고를 낸다). 가짜 서버 2개(다른 포트)로 split 모드가 quick 요청은 quick 주소로, clip 요청은 clip 주소로만 보내는지 확인했다(실제 서버·GPU 미측정, 가짜 값은 결과가 아님).

## 2026-12-14 E4-1 캐시를 하나씩 끈 재측정 run07 / run08 (concurrent만)  results/E4/20261214_103122_run07-prefix-cache-off, 20261214_105916_run08-mm-cache-off
- 목적: run06(prefix 캐시와 멀티모달 전처리 캐시를 같이 끔)에서 동시 전송 quick이 크게 늘었지만 어느 캐시 때문인지 가르지 못했다. 캐시를 하나씩 끄고 같은 조건으로 다시 쟀다.
- 조건: Docker 29.10.1 rootless, 이미지 `vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56`, BF16, 모델 rev `ebb281ec70b05090aa6165b016eac8ec08e71b17`, 정책 기본값, 모드 concurrent, 카메라 1·2·4, 장면 4개, repeat 10, warmup 1, quick-offset 0.3초. run07 = `--no-enable-prefix-caching`만(컨테이너 `vlm-e4-nopfx`), run08 = `--mm-processor-cache-gb 0`만(컨테이너 `vlm-e4-nomm`). 서버 로그의 기동 인자에서 각각 `enable_prefix_caching False`, `mm_processor_cache_gb 0.0`만 확인(다른 쪽은 기본값). 호출 실패 0건. 인코더 캐시는 서버가 자동 상향해 둘 다 별개로 남는다(run06 항목 참고).
- 서버 상황: **측정 중 팀원 컨테이너 `team2-mediamtx`와 `team2-gst-engine`(엔진으로 추정, 용도는 확인하지 못함)이 같이 떠 있었다**(run01·run06 때 gst-engine은 없었음). 측정 시작 시점 GPU 메모리는 15MiB(엔진이 GPU 메모리를 잡고 있지 않았음). GPU 사용률·메모리를 5초마다 `gpu_run07.csv`, `gpu_run08.csv`에 기록했다(run07 평균 52%·최대 100%, run08 평균 87%·최대 100%이며 VLM 추론 자체가 섞여 있어 엔진 사용분을 가르지 못하고, 두 측정의 길이가 달라 서로 비교하지 않는다).
- concurrent wall p50/p95 (ms, ALL), run01(기본값) / run06(둘 다 끔) / run07(prefix만 끔) / run08(전처리만 끔):
  - quick 단독: 329.0/345.9 / 367.3/381.4 / 360.5/372.4 / 342.7/356.7.
  - quick 1대: 373.5/385.0 / 403.5/426.6 / 387.6/406.6 / 389.9/447.1.
  - quick 2대: 390.1/445.3 / 679.9/708.1 / 538.4/563.6 / 400.6/458.4.
  - **quick 4대: 422.3/481.7 / 1305.0/1347.0 / 1029.4/1059.4 / 437.7/500.7.**
  - clip 호출 시간 4대(N 제외): 5808.7/6521.4 / 7315.8/7960.5 / 7049.0/7662.2 / 5917.6/6595.0. 2대: 5669.2/6537.8 / 6263.6/6761.6 / 6209.5/6788.8 / 5669.1/6294.5. 1대: 5487.6/5940.8 / 5797.1/6020.5 / 5760.6/6163.6 / 5106.9/5695.5.
- 관찰: **prefix 캐시만 꺼도 4대 quick이 약 0.42초에서 약 1.03초로 늘었고, 전처리 캐시만 끈 쪽은 약 0.44초로 run01과 거의 같았다.** clip도 prefix를 끈 쪽(run07)만 4대에서 약 7.0초로 늘었고 전처리만 끈 쪽(run08)은 약 5.9초로 run01(약 5.8초)과 비슷했다. 따라서 run06에서 본 동시 전송 지연 증가는 대부분 prefix 캐시를 끈 데서 온 것으로 보인다.
- 해석(추정, 서버 내부 지표로 확인하지 않음): 동시 전송에서 quick 요청이 앞부분을 재사용하지 못하면 prefill 계산이 늘어 clip과 자원을 더 다투는 것으로 보이나 이 측정으로는 원인을 직접 확인하지 못했다. 둘 다 끈 run06(1305ms)이 prefix만 끈 run07(1029ms)보다 큰 차이(약 276ms)가 전처리 캐시의 몫인지 측정 흔들림인지는 가르지 못했다(전처리만 끈 run08은 거의 차이 없음, 두 효과가 단순히 더해지지 않을 수 있음).
- 한계: 각 조건 1회씩, 반복 10회라 p95는 최댓값에 가깝다. 같은 입력 반복·카메라 간 같은 장면 사용은 그대로라 prefix 캐시가 도울 여지가 크다(run06 항목 참고). 서버에 엔진 컨테이너가 같이 돌고 있었다. 합격선 미정이라 좋다/나쁘다는 판단하지 않는다. 메모리 사용 이득(캐시를 끄면 얼마나 아끼는지)은 측정하지 않았다(VRAM 미측정).
- 미측정: 카메라마다 다른 장면(새 입력), 캐시를 끈 상태의 우선순위, 반복 20~30회, 엔진 부하 하의 분리 측정, split.
- 정리: 컨테이너 `vlm-e4-nopfx`, `vlm-e4-nomm` 삭제(GPU 15MiB 확인, 11:12), `team2-mediamtx`·`team2-gst-engine`은 건드리지 않음. 서버에 남은 파일: `~/docker_run0{7,8}.log`, `~/gpu_run0{7,8}.csv`.

## 2026-12-14 podman 선행 측정과 예비 측정을 레포에서 제거 (일회성 예외)
- 사용자 결정(작업 폴더 용량 정리). 12/10 podman 3건과 12/09 예비 측정(primary test)을 레포에서 뺐다. Docker 정식 재측정 결과와 경향이 같았고(run01~run03 항목 참고), 이 4건은 정식 기준이 아니다.
- **기록 보존 원칙(`results/`는 기존 폴더를 수정하지 않는다)의 일회성 예외다.** 실행 컨테이너가 podman에서 Docker로 바뀌어 정식 기준이 어긋난 선행 측정에만 적용하고, 규칙 자체는 바꾸지 않았다. 이후 측정 결과에는 적용하지 않는다.
- 제거한 폴더(83개 파일, 약 1.8MB, 내용 변경 없음): `results/E4/past/20261209_170845_run01`, `20261210_130759_run01`, `20261210_141543_run02-prio-off`, `20261210_142728_run03-prio-on`.
- 내용은 git 기록에 남아 있다. 복구: `git show 2dab931:results/E4/past/<폴더>/summary.csv` 처럼 읽거나 `git checkout 2dab931 -- results/E4/past`. 사용자가 USB로 별도 보관한다.
- 위 날짜(12/09~12/11)의 LOG 항목은 추가 전용 규칙에 따라 고치지 않았다. 항목에 적힌 `results/E4/past/` 경로는 이제 레포에 없고 위 커밋에서만 볼 수 있다.
- 경로를 쓰던 `README.md`, `docs/CLAUDE_CODE_SPEC.md`, `CLAUDE.md`의 문장은 "12/14에 레포에서 제거함(커밋 2dab931)"으로 바꿨다. 내용 지시가 아니라 위치 안내라 규칙 변경이 아니다.
- 이 PC의 작업 폴더 두 곳(`D:\vlmlab-E4`, `D:\vlmlab`)에서도 `results/E4/past/`를 치웠다. 사용자가 별도로 보관한다(zip 사본). 그 사본의 83개 파일이 커밋 `2dab931`의 `results/E4/past/`와 내용이 일치함을 해시로 확인했다(줄바꿈 형식 차이 포함). 보관 위치는 개인 저장소라 적지 않는다.
- 확인하지 못한 것: 서버 `~/vlmlab/results/E4`에 같은 폴더가 남아 있는지.

## 2026-12-15 결과 폴더를 `results/E4/`에서 `experiments/E4/results/`로 이동 (내용 변경 없음, 실측 없음)
- 이유: 2026-12-14 구조 규칙 변경(PR #36 머지)에 따라 결과는 `experiments/<실험>/results/<날짜>_<run-id>/`에 둔다. 총괄 세션의 이동 요청에 따라 옮겼다.
- 이동: `git mv`로 8개 폴더(186개 파일)를 위치만 옮겼다. 폴더 이름과 파일 내용은 바꾸지 않았다.
- 경로 대응(앞쪽 `results/E4/` → `experiments/E4/results/`):
  - `20261211_103731_run01`
  - `20261211_131559_run02-prio-off`
  - `20261211_132738_run03-prio-on`
  - `20261211_155057_run04-seqs2-prio-off`
  - `20261211_160652_run05-seqs2-prio-on`
  - `20261211_163028_run06-cache-off`
  - `20261214_103122_run07-prefix-cache-off`
  - `20261214_105916_run08-mm-cache-off`
- 이 파일의 12/11~12/14 항목에 적힌 `results/E4/...` 경로는 추가 전용 규칙에 따라 고치지 않았다. 위 대응표로 읽는다. 폴더 안 `meta.json`·`raw/`에 기록된 경로(예: 결과 위치)도 당시 값 그대로다.
- 러너: `experiments/E4/e4_1_latency.py`의 결과 기본 경로(`--results-root`)와 docstring·`--run-id` 도움말의 경로 문구를 `experiments/E4/results/`로 바꿨다. 가짜 서버(`--demo`, concurrent, 카메라 1, repeat 1)로 새 경로에 폴더가 만들어지는 것을 확인했고 그 폴더는 지웠다(가짜 값이라 결과가 아님). 단위 테스트 83건 통과.
- 서버 `~/vlmlab/results/E4`는 옮기지 않았다(서버 명령은 사용자가 직접 입력하고, 같은 구조로 맞출지는 정하지 않았다). 서버의 결과 위치는 이전과 같다. 서버 쪽을 옮기면 이 파일에 따로 적는다.
- 같은 날 `experiments/E4/README.md`를 새로 만들었다(E4 전용 세부).

## 2026-12-15 러너의 옛 Ollama 포트를 vLLM 8000번 기준으로 변경 (실측 없음)
- 변경 전: `experiments/E4/e4_1_latency.py`의 사용 예와 `--base` 기본값이 옛 Ollama 포트(`http://127.0.0.1:11435/v1`, split 예는 11437도)였다. 이 포트는 서버에서 내려 있어 기본값 그대로 실행하면 접속이 안 됐다. 지금까지의 서버 직접 실행은 `--base`를 명시해서 돌렸으므로 기존 결과(run01~run08)에는 영향이 없다.
- 변경 후: 사용 예와 `--base` 기본값을 `http://127.0.0.1:8000/v1`(vLLM, 터널 `-L 8000:127.0.0.1:8000`)로, 예시 모델 이름을 서버의 `--served-model-name`인 `qwen3-vl-4b`로 바꿨다. split 예는 quick·clip 서버 주소를 사람이 직접 넘기는 형태로 두고, RTX 4060 Ti는 AI 엔진 전용이라 팀과 정하기 전에는 쓰지 않는다는 주석을 달았다(`experiments/README.md` "GPU 지정"). `--model` 기본값(`vlm.core`의 `DEFAULT_MODEL`)은 공용 코드라 건드리지 않았다.
- 확인: `py_compile` 통과, `--help` 정상, 단위 테스트 83건 통과. 가짜 서버를 8000번에 띄우고 `--base` 없이 `--demo`로 실행해 기본값이 그 서버로 가는 것을 확인했고 그 결과 폴더는 지웠다(가짜 값이라 결과가 아님). 실제 서버 접속·측정은 하지 않았다.

## 2026-12-17 12/14 run07·run08의 엔진 컨테이너 정정(추가)과 결과 재대조 (실측 없음)
- 정정(추가): 12/14 run07·run08 항목에 "측정 중 팀원 컨테이너 `team2-gst-engine`이 같이 떠 있었다(용도는 확인하지 못함)"고 적었다. 총괄 세션이 전한 내용으로는 `gst-engine`은 탐지 엔진이고 RTX 4060 Ti를 쓴다고 한다(팀 리뷰 피드백 12/15). 이 내용은 이 세션이 서버에서 직접 확인한 것이 아니다. 그 말이 맞다면 run07·run08은 5080에서만 VLM이 돌았으므로 엔진과의 GPU 간섭은 없었다고 읽는다(CPU·네트워크 공유 여부는 확인하지 않았다). 12/14 항목은 고치지 않았다.
- 재대조: run01~run08의 `summary.csv` ALL 행을 다시 읽어 노션 로그 페이지와 LOG의 수치를 대조했다. 3절 한 줄·동시 전송, 우선순위(run02·03, run04·05), 캐시 4종(run01·06·07·08) 표가 원본과 맞았고, 8개 run의 호출 실패는 모두 0건이었다. 모든 run의 `meta.json`에서 이미지 다이제스트, 모델 리비전, BF16, 반복 10·워밍업 1, 카메라 1·2·4가 같았다. 오류는 찾지 못했다. 노션 8-1절의 결과 위치 문구가 옛 `results/E4/`였던 것은 `experiments/E4/results/`로 고쳤다.
- 같은 날 프롬프트 순서 확인(공용 코드 `vlm/core.py` 읽기만, 변경 없음): quick은 사용자 메시지 맨 앞이 이미지이고 지시문이 뒤에 있다. clip은 지시문이 먼저지만 `event_id`·`track_id`·규칙 충족 시각이 지시문 앞부분에 섞여 있다. 그래서 장면이 달라지면 prefix 캐시가 맞는 구간이 줄 수 있다고 추정하지만 측정하지 않았다. 12/14까지의 캐시 효과 수치는 같은 장면이 반복·공유되는 조건의 값이고 실제 입력에서는 줄 수 있다. 프롬프트 순서 변경은 프롬프트 버전·정확도에 영향이 있어 이번 측정 조건을 바꾸지 않고 후속 변형 후보로 둔다(`vlm/` 변경은 총괄 세션이 판단).
- 재실행 후보(오늘 split에는 넣지 않음): 시연 영상(카메라 1 trespass03 주간, 카메라 2 야간 IR 쓰러짐)을 데이터셋 보강 재실행의 장면에 넣어 12/19 시연과 같은 조건의 근거와 IR 입력 확인을 함께 얻는다.
