# E3 LOG (날짜순, 추가만)

## 2026-12-22 E3 러너 작성  (mock·가짜 서버 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: `experiments/E3/e3_runner.py`, README 추가. `e0_1_runner`·`cctv_loader` 를 import 해 쓰고 `vlm/` 은 고치지 않았다. 시간 표기 T0~T3 를 `--notation` 으로 바꿔 같은 프레임에 clip 을 부르고, 시각 오차를 집계한다. 순서 정답률은 사람이 `order_review.csv` 를 채운 뒤 `--score` 로 계산한다. 프롬프트 `e3-v0.1`.
- 라벨 확인(읽기만): 시작·끝은 `evidence_text` 의 "프레임 범위"(30fps 로 봄), 순서는 `caption.cot` 3단계. 단계별 시각은 없다. `frame_id` 는 30fps 번호와 절반 번호가 섞여 있다(README 표).
- 확인: `py_compile` 통과, 기존 단위 테스트 83개 통과, `--mock`(Sample2 2건, 가짜 영상의 다각도 입력) 실행, `--score` 실행, 가짜 OpenAI 서버로 실제 `call_vlm` 경로에서 T0(시간 표기 없음)·T1·T2·T3(`video_url`) 요청 구성 확인. 점검 결과는 레포 밖 임시 폴더에 두었다.
- 확인하지 못한 것: 실서버·GPU(T3 지원 여부 포함), 다각도 실제 영상, 라벨 "프레임 범위"의 제공처 정의.
- 수치: 없음. mock·가짜 서버의 값은 가짜이며 결과가 아니다.
- 다음: README 의 임시 해석 4개와 `--pad-sec` 확인 → E0-1 데이터·E1 모델 결정 → T3 스모크 → 실측.
