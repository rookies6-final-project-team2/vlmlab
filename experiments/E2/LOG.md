# E2 LOG (날짜순, 추가만)

## 2026-12-29 설계와 러너  (mock 점검만, 실측 없음, results 폴더 없음)
- 변경: `DESIGN.md`(제안), `e2_runner.py`, `e2_inputs.py`, `README.md`. E0-1 러너를 import 해 쓰고 `vlm/`·`tests/`는 고치지 않았다.
- 확인: `py_compile`; `--mock` CAUCAFall 튜닝 8건, 형태 4 x 뽑기 2 = 8조건 실패 0; `--compare`(mock 4조건); `orig`+`T1` 메시지가 event_id 를 빼면 `core` 와 같음; 형태·표기·크롭 방식 조합과 bbox 없는 프레임; 프롬프트 글에 데이터셋 ID·동작 이름 없음; 합성 이미지로 상자·크롭 위치 눈 확인.
- 확인하지 못한 것: 실서버(토큰·지연·이미지 16장 초과), 팀 평가셋·MEVA 입력의 E2 실행, 실제 영상의 크롭 화면.
- 발견: E0-1 로더의 event_id 가 clip 프롬프트에 정답(동작 이름, `fall_`/`normal_`/`confusing_`)을 넣는다. E2 는 UUID 로 바꿨다(DESIGN 5절). E0-1·E1 기록은 고치지 않았다.
- 수치: 없음. mock 값은 가짜다.
- 다음: DESIGN 7절 결정, E1·E3 결과 반영 뒤 튜닝용 실측.
