# E4 (VLM 단독 지연 · 처리 분리 방식)

E4-1(1차) 실험 전용 안내다. 결과·판단은 `LOG.md`가 기준이고, 이 문서는 서버를 띄우고 러너를 돌리는 방법만 적는다. 수치는 `LOG.md`에 있는 것만 인용하고 여기서 새로 만들지 않는다. 실험의 목적·합격선·명세 근거는 `docs/spec/vlm_design_experiment_plan_v0.9.md` 8.3 E4와 `docs/CLAUDE_CODE_SPEC.md`를 본다.

## 무엇을 재나
- 최악의 경우(카메라 N대가 동시에 clip을 시작하고 `--quick-offset-sec`초 뒤 quick이 도착)에서 quick이 얼마나 기다리는가. 카메라 1·2·4대. quick 도착 간격 0.3초는 명세에 값이 없는 가정이다.
- 방식: `serial`(클라이언트가 한 줄로), `concurrent`(같은 서버에 동시 전송 = 큐 분리), `split`(quick 서버와 clip 서버를 따로, 아직 실제 하드웨어로는 측정하지 않음).
- 합격선은 1/9 전까지 미정이라 좋다/나쁘다는 판정하지 않는다.

## 파일
| 경로 | 내용 |
| --- | --- |
| `e4_1_latency.py` | 러너(serial·concurrent·split) |
| `LOG.md` | 날짜순 추가 전용 기록(옛 항목은 고치지 않는다) |
| `results/<날짜_시각>_<run-id>/` | 실행 한 번당 폴더 하나(`meta.json`, `summary.csv`, `raw/`, 서버 로그). 기존 폴더는 수정하지 않는다 |

결과 폴더와 `LOG.md`의 run 대응은 `LOG.md`의 2026-12-15 항목에 있다(옛 `results/E4/` 경로 → 현재 `experiments/E4-1/results/`).

## 서버 (5080, 팀 공용)
- 접속 주소·계정·비밀번호는 이 문서에 적지 않는다. 팀 안내를 따르고, 비밀번호는 본인이 직접 입력한다.
- 서버는 팀 공용이고 GPU 전원이 매일 18:00에 꺼진다. 측정 전에 `nvidia-smi`로 GPU가 비어 있는지 확인한다. 팀원 컨테이너(`team2-mediamtx`, `team2-gst-engine` 등)는 건드리지 않고, **내가 띄운 컨테이너만** 내린다.
- 정식 기준 런타임은 Docker(rootless)이고 GPU는 CDI로 붙인다. 이미지는 태그가 아니라 다이제스트로 고정한다.
- **GPU는 5080만 지정한다(`--device nvidia.com/gpu=<번호 또는 UUID>`). `all`은 쓰지 않는다.** 서버에 RTX 4060 Ti가 장착됐고 AI 엔진 전용이라, `all`로 붙이면 vLLM이 4060 Ti까지 잡아 엔진을 뺏을 수 있다(모든 실험 공통 규칙, `experiments/README.md`의 "GPU 지정" 절 참고). 실행 전에 `nvidia-smi -L`로 5080의 번호와 UUID를 확인한다. 번호는 서버 상태에 따라 달라질 수 있어 이 문서에 값을 적지 않는다.
- 서버에서 vLLM을 띄우는 실행부터 사용한 GPU(번호나 UUID)를 `--serving-note`(`meta.json` 서버 메모)와 `LOG.md`에 적는다.

### vLLM 기동 (BF16)
```
~/bin/docker run -d --name <컨테이너 이름> --device nvidia.com/gpu=<5080 번호 또는 UUID> --ipc=host \
  -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3-VL-4B-Instruct:/models/Qwen3-VL-4B-Instruct:ro \
  vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56 \
  /models/Qwen3-VL-4B-Instruct --served-model-name qwen3-vl-4b --dtype bfloat16 \
  --max-model-len 16384 --gpu-memory-utilization 0.90 \
  --limit-mm-per-prompt '{"image":16,"video":0}'
```
- `--max-model-len`, `--gpu-memory-utilization` 등은 **스모크 값이며 채택값이 아니다**(`LOG.md` 참고).
- 모델은 Qwen3-VL-4B-Instruct, 리비전은 `LOG.md`에 적힌 값으로 고정한다.
- 필요할 때만 추가하는 옵션: `--scheduling-policy priority`(요청 본문 `priority`를 쓸 때), `--max-num-seqs 2`(줄을 일부러 세우는 스트레스 시험, 채택값 아님), `--no-enable-prefix-caching`, `--mm-processor-cache-gb 0`(캐시 영향 시험).
- 컨테이너 이름은 실험 조건이 드러나게 붙이고 팀원 것과 겹치지 않게 한다(`LOG.md`에 쓴 `vlm-e4`, `vlm-e4-prio`, `vlm-e4-nocache`, `vlm-e4-nopfx`, `vlm-e4-nomm` 형식). 측정이 끝나면 내가 띄운 것만 `docker rm -f <이름>`으로 내리고 GPU 메모리가 돌아왔는지 확인한다.

## 러너
서버 안에서 직접 실행하면 네트워크·터널 시간이 섞이지 않는다. 서버에는 opencv가 없으므로 장면은 PC에서 미리 프레임 폴더로 만들어 서버로 복사한다.

1. PC에서 장면 준비(`datasets/`는 읽기만 한다):
   ```
   python experiments/E4-1/e4_1_latency.py --run-id prep --scenes <장면 종류> --dump-scenes <프레임 폴더>
   ```
   만든 프레임 폴더를 서버의 `~/vlmlab/scenes/`로 복사한다.
2. 서버에서 측정(예: serial·concurrent, 카메라 1·2·4대):
   ```
   python3 -u experiments/E4-1/e4_1_latency.py --run-id <이름> --scenes-dir scenes \
     --modes serial,concurrent --cameras 1,2,4 --base http://127.0.0.1:8000/v1 \
     --model qwen3-vl-4b --repeat 10 --warmup 1 --serving-note "<런타임·이미지·옵션>"
   ```
   오래 걸리므로 `nohup ... > ~/<로그> 2>&1 &`로 돌린다.
3. 우선순위: 서버를 `--scheduling-policy priority`로 띄웠을 때만 `--priority-quick`, `--priority-clip`을 준다(작을수록 먼저).
4. split(quick 서버와 clip 서버가 따로 있을 때): `--modes split --quick-base <주소>/v1 --clip-base <주소>/v1 --quick-note "<GPU·이미지·옵션>" --clip-note "<GPU·이미지·옵션>"`. 두 서버의 GPU·이미지·옵션은 사람이 적고 러너는 확인하지 않는다.
5. 배관 점검용 `--demo`(합성 프레임)는 결과로 쓰지 않는다.

결과는 기본으로 `experiments/E4-1/results/<날짜_시각>_<run-id>/`에 저장된다(`--results-root`로 바꿀 수 있다). 같은 이름을 재사용하지 말고 폴더를 새로 쌓는다.

### 이 PC에서 서버를 직접 호출할 때
서버의 8000번을 SSH 터널로 가져온다(터널은 사용자가 직접 연다).
```
ssh -N -L 8000:127.0.0.1:8000 <계정>@<서버 주소>
```
그 뒤 `--base http://127.0.0.1:8000/v1`로 호출한다. 터널 시간이 지연에 섞이므로 정식 측정에는 쓰지 않는다.

## 결과 가져오기와 기록
1. 서버의 `~/vlmlab/results/E4/<폴더>`를 PC의 `experiments/E4-1/results/`로 복사한다. 서버 쪽 위치는 아직 `results/E4`다(`LOG.md` 2026-12-15 항목).
2. `summary.csv`를 서버 로그 값과 대조한 뒤 `LOG.md`에 날짜순으로 추가한다(이전 항목은 고치지 않는다).
3. `meta.json`의 `git_rev`, `dataset_version`, `gpu`는 러너가 채우지 않는다. 사용 커밋과 데이터셋 버전, GPU는 `LOG.md`에 직접 적는다.
4. 커밋 메시지는 `[exp(e4)] 요약` 형식이고 본문에 `변경 전:`/`변경 후:` 수치를 쓴다(`CONTRIBUTING.md`). 측정하지 않은 값은 적지 않는다.

## 알려진 한계 (자세한 내용은 `LOG.md`)
- 같은 입력이 반복되고 카메라끼리 같은 장면을 쓰므로 서버 캐시 효과가 섞였을 수 있다.
- 반복 10회라 p95는 최댓값에 가깝다.
- 측정 중 서버에 팀원 컨테이너가 같이 떠 있었던 경우가 있다(`LOG.md`에 날짜별로 기록).
- clip 지연은 구간 대기 N=3초를 제외한 값이다. 명세 정의로 쓰려면 N을 더한다.
- split은 아직 측정하지 못했다.
