# E2 조건 비교 (합격선 미정, 판정하지 않음)

기준: 2026-12-29_1513_e2-tune-cauca-orig-count8

| run | 형태 | 뽑기 | 미탐(진짜 중) | 오탐 제거 | 판정 실패 | is_person | 기준보다 맞음/틀림 | 입력 토큰 p50 quick/clip | 호출 ms p50 quick/clip |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-29_1513_e2-tune-cauca-orig-count8 | orig | count:8 | 2/25 | 13/15 | 0 | 40/40 | 0/0 | 437/2939 | 402/5741 |
| 2026-12-29_1517_e2-tune-cauca-overlay-count8 | overlay | count:8 | 0/25 | 12/15 | 0 | 40/40 | 2/1 | 400/2756 | 411/5471 |
| 2026-12-29_1522_e2-tune-cauca-crop-count8 | crop | count:8 | 2/25 | 15/15 | 0 | 40/40 | 3/1 | 214/1743 | 414/5388 |
| 2026-12-29_1526_e2-tune-cauca-both-count8 | both | count:8 | 4/25 | 14/15 | 0 | 40/40 | 2/3 | 538/4097 | 425/5780 |

1~2건 차이는 차이로 보지 않는다. 유형이 섞여 있으면 각 run 의 summary.txt 의 유형별 표를 함께 본다.

## 기준과 달라진 이벤트
- 2026-12-29_1517_e2-tune-cauca-overlay-count8 맞음: CAUCAFall:Subject.2:Fall forward
- 2026-12-29_1517_e2-tune-cauca-overlay-count8 맞음: CAUCAFall:Subject.4:Fall forward
- 2026-12-29_1517_e2-tune-cauca-overlay-count8 틀림: CAUCAFall:Subject.3:Pick up object
- 2026-12-29_1522_e2-tune-cauca-crop-count8 맞음: CAUCAFall:Subject.1:Kneel
- 2026-12-29_1522_e2-tune-cauca-crop-count8 맞음: CAUCAFall:Subject.3:Kneel
- 2026-12-29_1522_e2-tune-cauca-crop-count8 맞음: CAUCAFall:Subject.4:Fall forward
- 2026-12-29_1522_e2-tune-cauca-crop-count8 틀림: CAUCAFall:Subject.2:Fall backwards
- 2026-12-29_1526_e2-tune-cauca-both-count8 맞음: CAUCAFall:Subject.1:Kneel
- 2026-12-29_1526_e2-tune-cauca-both-count8 맞음: CAUCAFall:Subject.4:Fall forward
- 2026-12-29_1526_e2-tune-cauca-both-count8 틀림: CAUCAFall:Subject.2:Fall backwards
- 2026-12-29_1526_e2-tune-cauca-both-count8 틀림: CAUCAFall:Subject.2:Fall right
- 2026-12-29_1526_e2-tune-cauca-both-count8 틀림: CAUCAFall:Subject.3:Fall backwards
