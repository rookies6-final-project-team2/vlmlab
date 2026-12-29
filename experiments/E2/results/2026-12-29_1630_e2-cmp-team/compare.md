# E2 조건 비교 (합격선 미정, 판정하지 않음)

기준: 2026-12-29_1504_e2-tune-team-orig-count8

| run | 형태 | 뽑기 | 미탐(진짜 중) | 오탐 제거 | 판정 실패 | is_person | 기준보다 맞음/틀림 | 입력 토큰 p50 quick/clip | 호출 ms p50 quick/clip |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-29_1504_e2-tune-team-orig-count8 | orig | count:8 | 1/13 | 8/8 | 0 | 18/21 | 0/0 | 435/2624 | 399/4988 |
| 2026-12-29_1506_e2-tune-team-overlay-count8 | overlay | count:8 | 0/13 | 8/8 | 0 | 17/21 | 1/0 | 398/2548 | 402/4974 |
| 2026-12-29_1508_e2-tune-team-crop-count8 | crop | count:8 | 1/13 | 7/8 | 0 | 17/21 | 0/1 | 214/1335 | 416/5102 |
| 2026-12-29_1511_e2-tune-team-both-count8 | both | count:8 | 0/13 | 7/8 | 0 | 19/21 | 1/1 | 532/3469 | 411/5247 |

1~2건 차이는 차이로 보지 않는다. 유형이 섞여 있으면 각 run 의 summary.txt 의 유형별 표를 함께 본다.

## 기준과 달라진 이벤트
- 2026-12-29_1506_e2-tune-team-overlay-count8 맞음: TEAM:fall_IR_6_IR_R00007_3_20210924_02_006
- 2026-12-29_1508_e2-tune-team-crop-count8 틀림: TEAM:confusing_CAUCA_S09_sit-down
- 2026-12-29_1511_e2-tune-team-both-count8 맞음: TEAM:fall_IR_6_IR_R00007_3_20210924_02_006
- 2026-12-29_1511_e2-tune-team-both-count8 틀림: TEAM:confusing_CAUCA_S09_kneel
