# E0 LOG (날짜순, 추가만)

## 2026-12-09 E0 드라이런 도구를 experiments/E0/로 이동  (실측 없음, results 폴더 없음)
- 변경: `vlm/e0.py`(구 `mock/e0_mock.py`)를 `experiments/E0/e0_dryrun.py`로 옮기고 이름을 바꿨다. 코드 로직은 그대로, 사용법 문자열과 문서 경로만 고쳤다. 이 도구는 `vlm/`을 import하지 않는다.
- 이유: E0 전용 도구라서 공용 `vlm/`이 아니라 실험 폴더에 둔다(experiments/README.md 규칙). E4와 같은 방식.
- 수치: 없음. `make`가 만드는 이벤트 CSV의 `mock_fields` 열 값은 가짜이며 E0 결과가 아니다.
- 확인: 샘플 폴더(`D:\gpu_test\Sample`, `New_Sample`)로 `make`→`analyze`를 임시 폴더에 실행해 동작만 확인했다(결과로 저장하지 않음).
- 다음: 실제 E0는 팀 라벨로 채운 같은 열 구성의 CSV(`e0_dryrun.py`의 `COLS`)를 `analyze`에 넣어 돌린다. 라벨 데이터와 오탐 원인 분류 기준은 아직 정해지지 않았다.

## 2026-12-15 E0-1 러너로 개조: e0_dryrun.py -> e0_1_runner.py  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: `exp/E0-1`(origin/main 에서 분기)에서 `experiments/E0/`를 `experiments/E0-1/`로 옮기고 `e0_dryrun.py`를 `e0_1_runner.py`로 고쳐 썼다. 가짜 엔진 지표·가짜 오탐 생성과 원인 분해 집계는 뺐다(E0-2 몫). 대신 `vlm.dataset`·`vlm.judge`로 이벤트마다 quick(전체)·clip(배회·쓰러짐만)을 불러 오탐 제거율·VLM 미탐률(명세 8.4)의 분자/분모를 집계한다. 입력은 Sample2 근거 bbox(라벨 bbox 입력 기준, 이상적 입력)이고 오탐 등은 `--extra-csv`로 받는다.
- 확인(`--mock`, 모델 호출만 가짜): 6건 중 4건은 영상 읽기·요청 조립·판정·집계·저장이 끝까지 돌았다. 2건(lo_e1281 c2, bl_e0272 c1)은 `frame_id/15`로 만든 시각이 영상 길이(약 30초)를 넘어 프레임을 못 읽어 판정 실패로 집계됐다. 15fps 추정이 장면·시점마다 맞지 않는다는 뜻이며 label_fps 는 여전히 미확정이다.
- 수치: 없음. mock 응답은 가짜라 결과로 쓰지 않는다. 오탐 제거율 분모는 0(진짜 오탐 라벨이 없다).
- 다음: label_fps 확정 또는 시점별 시각 기준 정하기, 오탐 라벨 영상 확보(`--extra-csv`), 쓰러짐 bbox 입력 방식 결정, 그 뒤 실서버 스모크.
