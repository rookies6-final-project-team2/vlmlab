# E0 LOG (날짜순, 추가만)

## 2026-12-09 E0 드라이런 도구를 experiments/E0/로 이동  (실측 없음, results 폴더 없음)
- 변경: `vlm/e0.py`(구 `mock/e0_mock.py`)를 `experiments/E0/e0_dryrun.py`로 옮기고 이름을 바꿨다. 코드 로직은 그대로, 사용법 문자열과 문서 경로만 고쳤다. 이 도구는 `vlm/`을 import하지 않는다.
- 이유: E0 전용 도구라서 공용 `vlm/`이 아니라 실험 폴더에 둔다(experiments/README.md 규칙). E4와 같은 방식.
- 수치: 없음. `make`가 만드는 이벤트 CSV의 `mock_fields` 열 값은 가짜이며 E0 결과가 아니다.
- 확인: 샘플 폴더(`D:\gpu_test\Sample`, `New_Sample`)로 `make`→`analyze`를 임시 폴더에 실행해 동작만 확인했다(결과로 저장하지 않음).
- 다음: 실제 E0는 팀 라벨로 채운 같은 열 구성의 CSV(`e0_dryrun.py`의 `COLS`)를 `analyze`에 넣어 돌린다. 라벨 데이터와 오탐 원인 분류 기준은 아직 정해지지 않았다.
