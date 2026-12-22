# E7 LOG (날짜순, 추가만)

## 2026-12-22 E7 러너 준비  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: `exp/E7`(main 에서 분기)에 `e7_runner.py`, `README.md`를 만들었다. E0-1 러너를 import 해 N(3/5/10)과 시작점 상한(20/30/60)을 바꿔 돌리고 clip 판정과 판정 완료 시간(N + clip 호출 시간)을 함께 남긴다. 재판단은 구현하지 않았다. `vlm/`·`tests/`·`datasets/`·공용 문서는 바꾸지 않았다.
- 이유: E7 실측은 E1 모델·E3 시간 표기가 정해진 뒤라 코드만 먼저 준비한다(사용자 결정).
- 확인: `py_compile` 통과, unittest 83개 통과. `--plan`(label_fps 15·30), `--mock`(Sample2 배회, 그리고 `--extra-csv`로 오탐·쓰러짐·뒤 잘림·없는 영상)을 임시 폴더에 실행해 조합별 구간이 E0-1 호출 기록의 구간과 맞는 것, 같은 구간 재사용, 잘림 표시를 확인했다. `extra-csv`의 bbox·시각은 점검용으로 지어낸 값이다.
- 확인하지 못한 것: 실제 vLLM 서버, `--dataset cctv` 경로(원천 영상 없음).
- 수치: 없음. mock 응답·지연은 가짜다. 데이터로 가능한 조합의 건수는 README 에 있다.
- 다음: E1·E3 결과와 label_fps·체류 시간·평가 데이터가 정해지면 `--plan`으로 구간을 확인한 뒤 실측(사용자 승인 필요).

## 2026-12-22 --label-fps auto 기준으로 예시·설명 갱신  (라벨 읽기·mock 점검만, 실측 없음)
- 변경: PR #68 리뷰(총괄 전달). main(#67)을 머지해 `--label-fps auto`를 받고, 러너 사용 예·meta `label_fps_note`·README 예시와 조합 표를 auto 기준으로 고쳤다. 앞 항목의 label_fps 15·30 점검과 그 건수는 auto 이전 값이다.
- 확인: `py_compile`, unittest, `--plan`·`--mock`(Sample2, `--label-fps auto`). 다각도는 라벨만으로 다시 셌다(영상 fps 30 가정).
- 수치: 없음(실측 아님). 건수는 README 에 있다.
