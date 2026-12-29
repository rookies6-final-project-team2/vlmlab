# vlmlab (AIVIS VLM 파트)

AIVIS(VLM 기반 무인 영상 관제) 중 VLM 파트의 실험·지연 측정용 레포.

## 기준
- **명세는 12/09를 무조건 따른다.** 코드·문서·README가 12/09 명세와 다르면 12/09가 맞다.
- **통합 명세 한 장: `docs/CLAUDE_CODE_SPEC.md`** (먼저 읽는다. 원문과 다르면 원문이 맞다).
- 명세 원문: `docs/spec/` (특히 `vlm_io_spec_v0.8.md`, `vlm_design_experiment_plan_v0.9.md`).
- 명세에서 "미정"인 값은 임의로 정하지 말고 그대로 두거나 사용자에게 묻는다.
- `docs/base-repo-vlm-extract.md`는 팀 베이스 레포(Final_Project develop)에서 뺀 VLM 내용이며, 그쪽 문서는 낡은 곳이 있다(⚠ 표시).

## 구조
- `vlm/core.py`: 프롬프트·검증·후처리·호출 + quick/clip/appearance 지연 측정 CLI (`python -m vlm.core`)
- `vlm/contract.py`: API 계약(명세 4장) 순수 함수: 요청 검증(400), 오류 본문, 응답 조립(`stage`·`attempt`·`meta`, timeline ms, `is_false_positive`→`dispatch_needed`=false). 한도·타임아웃·엔드포인트 이름 등 미정 값은 넣지 않았다. 테스트는 `python -m unittest discover -s tests -t .`
- `vlm/judge.py`: 요청 1건 -> (HTTP 상태, 응답) 로 contract 와 core 를 잇는다. quick·clip 연결됨, appearance 는 형식 미정이라 미연결. 이미지 형식·프레임 출처·제한 시간은 호출하는 쪽이 넘긴다(미정 값을 정하지 않음).
- `vlm/server.py`: 연동용 HTTP 서버 뼈대(`python -m vlm.server`). `judge` 를 감싸 quick·clip 만 받고 appearance 는 400. clip 프레임은 MediaMTX Playback(`/get`, stream_path=camera_id)에서 받는다. 경로·이미지 형식·제한 시간·max_tokens·bbox 허용 시간차 등 미정·임시 값은 기본값 없이 실행 인자로 넘긴다. 2026-12-29에 실제 MediaMTX 녹화 읽기는 확인했고(모델은 가짜), 실제 vLLM 을 붙인 연결은 아직이다. 실행 예는 `README.md`.
- `vlm/dataset.py`: 로컬 `datasets/`(git 제외, `docs/datasets.md`)의 영상·라벨을 읽는 입구: 폴더 훑기(`scan_sample`·`scan_sample2`), 근거 bbox·낙상 구간 해석, 프레임 추출, `judge`용 `make_frame_source`. 라벨 `frame_id`의 fps는 미정이라 `label_fps`를 호출하는 쪽이 넘긴다.
- `vlm/bench.py`: 영상 여러 개 일괄, `--vary-frames`, full/slim 스키마 비교 (core를 import, `python -m vlm.bench`)
- `experiments/E4-1/e4_1_latency.py`: E4-1 러너(serial·concurrent·split, 카메라 1·2·4대 워스트 케이스). 결과는 `experiments/E4-1/results/`, 기록은 `experiments/E4-1/LOG.md`, 서버·러너 사용법은 `experiments/E4-1/README.md`
- `experiments/E1/`(모델 비교)·`experiments/E2/`(입력 형태)·`experiments/E3/`(시간 표기): 각 `LOG.md`·`README.md`. E5·E7은 `exp/*` 브랜치에 있다.
- `tests/`: 공통 코드 단위 테스트(네트워크·모델 없음). `python -m unittest discover -s tests -t .`
- `experiments/E0-1/e0_1_runner.py`: E0-1 러너(Sample2·다각도 CCTV·공개 데이터의 bbox 입력, quick·clip 호출, 오탐 제거율·미탐률 집계). 5080 실측을 했다. 12/29 이전의 구간 판정 결과는 정답 누출 상태라 `results/past-leak/`에 있다(`experiments/E0-1/LOG.md`·`README.md`, 합격선 미정, mock 값은 가짜라 결과로 쓰면 안 됨). 옛 `experiments/E0/e0_dryrun.py`는 태그 `exp-E0-done`에 남아 있고 `main`에서는 E0-1로 옮겨졌다
- 백엔드는 OpenAI 호환 `/chat/completions`. `vlm/core.py`의 `DEFAULT_MODEL`(`qwen3-vl:4b-instruct`)은 옛 Ollama 태그라서 vLLM 서버에 붙일 때는 `--model qwen3-vl-4b`를 반드시 명시한다(기본값을 바꾸면 Ollama `setup`·`run`이 깨져 그대로 둠). 5080 서버는 vLLM(`qwen3-vl-4b`, BF16)을 8000번으로 띄우고(정식 측정 기준은 Docker(rootless)+CDI. 12/09·12/10 podman 선행 측정은 12/14에 레포에서 제거했고 커밋 `2dab931`의 `results/E4/past/`에 있다), 이 PC에서는 SSH 터널 `-L 8000:127.0.0.1:8000`로 쓴다. 서버 기동·러너 사용법·컨테이너 이름 규칙은 `experiments/E4-1/README.md`, 서버 설정값(`--max-model-len`, `--gpu-memory-utilization` 등)은 스모크 값이며 채택값이 아니다(`experiments/E4-1/LOG.md`).
- 예전 Ollama 데모(포트 11435·11437, `--quick-host`·`--clip-host`)는 서버에서 내려 있다. 12/05 Ollama 수치는 다른 조건이라 최종값으로 쓰지 않는다.

## 규칙
- 커밋·브랜치·PR 규칙은 `CONTRIBUTING.md`. 커밋은 `[type(scope)] 요약`, `exp`/`perf`는 본문에 `변경 전:`/`변경 후:` 수치 필수. 클론 후 `sh scripts/setup-hooks.sh`.
- 수치를 지어내지 않는다. 측정하지 않은 값은 커밋·문서에 쓰지 않는다.
- `datasets/`의 원본 영상·라벨은 읽기만 한다. 수정·덮어쓰기·이동·삭제하거나 그 안에 파일을 쓰지 않는다(git에도 없어 복구할 수 없다). 자르기·리사이즈·인코딩은 메모리에서만 하고 결과물은 `experiments/<실험>/results/`나 임시 폴더에 둔다. 쓰기 방지 테스트: `tests/test_dataset.py`의 `ReadOnlyGuardTests`.
- 이탈(leaving)은 룰 구현이 12/21 이후라 아직 샘플이 없다.

## 측정 전 확인 (2026-12-29부터)
- 본 측정 전에 모델에 실제로 나가는 프롬프트 전문을 읽는다. 데이터셋 ID·정답 단서가 들어가면 안 된다(자세한 건 `experiments/README.md`).
- 평가 결과에는 건수와 장면 수를 함께 적는다. 같은 장면을 조정용·평가용에 나눠 넣지 않는다.

## GPU 지정 (2026-12-15, E0-1·E1 등 앞으로 진행할 모든 실험)
- 서버 GPU는 2장: 5080(호스트 0번)은 VLM, 4060 Ti(호스트 1번)는 엔진. VLM 서버는 `nvidia.com/gpu=all`이 아니라 5080만 지정해서 띄운다(`gpu=0`/UUID, 직접 실행은 `CUDA_VISIBLE_DEVICES=0`). 실행한 GPU는 `meta.json`·LOG에 적는다. 4060 Ti는 쓰지 않는 게 기본이고, 쓸 일이 생기면 미리 팀과 정한 뒤 러너 자동 연결이 아니라 수동(서버를 직접 띄워 주소를 넘김)으로만 쓴다. 자세한 건 `experiments/README.md`.

## 코드 변경 시 리뷰 (2026-12-09부터)
- 코드를 바꿀 때마다 커밋·푸시 전에 리뷰를 한다. 사용자도 매 변경을 리뷰한다.
- 리뷰 항목: 12/09 명세와 다른 곳이 없는지, `py_compile`과 가짜 서버(또는 실제 서버) 실행 결과, `exp`/`perf`라면 변경 전후 수치.
- 보고할 때는 무엇을 바꿨는지와 리뷰에서 확인한 것·확인하지 못한 것(예: 실제 서버 미측정)을 함께 적는다.

## 실험 작업 방식 (2026-12-09 결정)
- 이 레포는 기능 구현이 아니라 **실험**이다. 결과를 덮어쓰지 않고 로그처럼 누적한다.
- 실험당 브랜치 하나(`exp/E1`~`exp/E7`, 단계가 둘 이상인 실험은 `-1`·`-2`를 붙임: `E0-1`·`E0-2`, `E4-1`·`E4-2`), 이름 변형·재시도용 새 브랜치 금지. 브랜치는 지우지 않고 끝나면 태그(`exp-E3-done`).
- A/B/C로 나눈 실험은 단계마다 브랜치 하나(2026-12-11 결정): E0는 `exp/E0-1`(VLM 자체, A)과 `exp/E0-2`(엔진 연계, B). E4는 1차가 `exp/E4-1`, 2차가 `exp/E4-2`다(2026-12-22 결정). 옛 `exp/E0` 브랜치는 태그 `exp-E0-done`만 남기고 지웠다. E1·E2·E3·E7의 C 재확인(`EB-1237`)은 시작할 때 이름을 정한다. 태그는 `exp-E0-1-done`처럼, 커밋 scope는 `e0-1`처럼 쓴다.
- 실험별 변형은 `experiments/<실험>/`에 두고 공용 도구(`vlm/`)를 import해서 쓴다. 공용 도구 변경은 main에 PR로 올린다.
- 실행 한 번 = `experiments/<실험>/results/<날짜>_<run-id>/` 폴더 하나 (원본 JSON, 요약 CSV, 메타데이터). 기존 폴더는 수정하지 않는다. `experiments/<실험>/LOG.md`에는 날짜순으로 추가만 한다.
- 각 실험 폴더(`experiments/E0-1/` 등)에는 그 실험 내용만 두고, 레포 루트와 `experiments/README.md`·`adopted.yaml`은 전체 실험을 모아 보는 곳이다(2026-12-14 결정). 실험 전용 세부(서버·러너 사용법 등)는 그 실험 폴더의 README에 쓰고 루트에는 현황과 링크만 둔다.
- 실험 세션과 `exp/*` 브랜치는 자기 `experiments/<실험>/`만 바꾼다(2026-12-15). 실험 때문에 경로가 바뀌거나(이동·삭제·이름 변경) 공용 문서(`CLAUDE.md`·`README.md`·`docs/`·`.coderabbit.yaml`)를 고쳐야 하면 직접 고치지 말고 총괄 세션에 알려 `main`에 PR로 반영한다. 공용 도구(`vlm/`·`tests/`) 변경도 같다.
- 채택된 설정은 `experiments/adopted.yaml`에만 쓴다. 값이 `null`이면 아직 정해지지 않은 것이다.
- 자세한 구조는 `experiments/README.md`.

## 명세 동기화 (2026-12-10부터)
- 팀 Drive 폴더 0·1·2의 명세가 바뀌면 읽어서 `docs/spec/`의 해당 MD 파일을 **VLM과 관련 없어 보여도 바뀐 부분 전부 그대로** 고치고(2026-12-17 결정, 일부만 골라 옮기지 않는다), (VLM에 직접 닿는 변경이면) `docs/CLAUDE_CODE_SPEC.md`, 노션에 검토 뒤 반영한다. 대상 문서·Drive ID·확인 시각·절차는 `docs/spec/DRIVE_SYNC.md`.
- Sheets·xlsx는 커넥터로 일부만 읽혀 전체 대조가 안 된다. 바뀐 것으로 보이면 사용자에게 파일을 요청한다.
