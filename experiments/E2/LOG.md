# E2 LOG (날짜순, 추가만)

## 2026-12-29 설계와 러너  (mock 점검만, 실측 없음, results 폴더 없음)
- 변경: `DESIGN.md`(제안), `e2_runner.py`, `e2_inputs.py`, `README.md`. E0-1 러너를 import 해 쓰고 `vlm/`·`tests/`는 고치지 않았다.
- 확인: `py_compile`; `--mock` CAUCAFall 튜닝 8건, 형태 4 x 뽑기 2 = 8조건 실패 0; `--compare`(mock 4조건); `orig`+`T1` 메시지가 event_id 를 빼면 `core` 와 같음; 형태·표기·크롭 방식 조합과 bbox 없는 프레임; 프롬프트 글에 데이터셋 ID·동작 이름 없음; 합성 이미지로 상자·크롭 위치 눈 확인.
- 확인하지 못한 것: 실서버(토큰·지연·이미지 16장 초과), 팀 평가셋·MEVA 입력의 E2 실행, 실제 영상의 크롭 화면.
- 발견: E0-1 로더의 event_id 가 clip 프롬프트에 정답(동작 이름, `fall_`/`normal_`/`confusing_`)을 넣는다. E2 는 UUID 로 바꿨다(DESIGN 5절). E0-1·E1 기록은 고치지 않았다.
- 수치: 없음. mock 값은 가짜다.
- 다음: DESIGN 7절 결정, E1·E3 결과 반영 뒤 튜닝용 실측.

## 2026-12-29 튜닝 실행 준비  (실측 없음)
- 변경: `main` 병합(clip 프롬프트에서 event_id 제거, `mock-v0.4`). `e2_inputs.py` 는 `rule` 같은 나머지 인자를 공용 함수에 넘기게 함. `run_tune.py`(오늘 조건 묶음), `PROMPTS_tune.md`, README 실행 절 추가.
- 오늘 값(전부 명세에 없는 임시값): Qwen3-VL-4B(잠정), T1, `count:8`, fps 1, 구간 3초, max_side 640, 크롭 여유 0.2, 크롭 창 union, 크롭 좌표 텍스트 none, 상자 색 255,0,0, 두께 3. 튜닝용만(CAUCAFall 40, 팀 조정 21, MEVA 배회 61, 구성 오탐 30). 반복 1회.
- 확인: `py_compile`, 단위 테스트 105개. mock 에서 `orig` 가 E0-1(v0.4 설정)과 글 동일·이미지 화소차 0(CAUCAFall 16호출, 팀 6, 배회 8). 형태 4개 호출 글에 데이터셋 ID·동작 이름 0건.
- 읽고 정할 점: `crop` 의 clip 은 좌표도 상자도 없어, union 창에 사람이 둘 이상 들어오면 대상이 누구인지 글로는 알 수 없다(배회의 사람 바꿔치기 오탐에 영향 가능). 크롭 이미지는 작다(배회 quick 예: 103x250).
- 확인하지 못한 것: 실서버(토큰·지연, `both` 16장).
