# E2 조건 비교 (합격선 미정, 판정하지 않음)

기준: 2026-12-29_1532_e2-tune-loiterfp-orig-count8

| run | 형태 | 뽑기 | 미탐(진짜 중) | 오탐 제거 | 판정 실패 | is_person | 기준보다 맞음/틀림 | 입력 토큰 p50 quick/clip | 호출 ms p50 quick/clip |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-29_1532_e2-tune-loiterfp-orig-count8 | orig | count:8 | 산출 불가 (분모 0) | 10/30 | 0 | 28/30 | 0/0 | 397/2626 | 377/5423 |
| 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 | overlay | count:8 | 산출 불가 (분모 0) | 6/30 | 0 | 29/30 | 3/7 | 360/2442 | 397/5280 |
| 2026-12-29_1543_e2-tune-loiterfp-crop-count8 | crop | count:8 | 산출 불가 (분모 0) | 11/30 | 0 | 30/30 | 4/3 | 220/1581 | 400/4866 |
| 2026-12-29_1548_e2-tune-loiterfp-both-count8 | both | count:8 | 산출 불가 (분모 0) | 10/30 | 0 | 28/30 | 4/4 | 504/3716 | 439/5793 |

1~2건 차이는 차이로 보지 않는다. 유형이 섞여 있으면 각 run 의 summary.txt 의 유형별 표를 함께 본다.

## 기준과 달라진 이벤트
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 맞음: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:2239371642928145751-3024979379687827110
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 맞음: MEVA:2018-03-11.11-30-00.11-35-00.school.G419:background:0
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:9158066341582218483-4612970329088402281
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-07.17-20-00.17-25-00.school.G638:background:3600
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:background:0
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:6541712515116147311-4827322532496974977
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:3355642307722355485-1856721223431627559
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:object:M271
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-11.12-00-00.12-05-00.school.G420:background:0
- 2026-12-29_1538_e2-tune-loiterfp-overlay-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:4062846763723694210-5674159060332979316
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 맞음: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:3564140555001242956-6829007776859367202
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 맞음: MEVA:2018-03-11.11-30-00.11-35-00.school.G419:background:0
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:4280491988986111388-7555578180720240038
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:9158066341582218483-4612970329088402281
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:6541712515116147311-4827322532496974977
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:3355642307722355485-1856721223431627559
- 2026-12-29_1543_e2-tune-loiterfp-crop-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:4062846763723694210-5674159060332979316
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 맞음: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:723295422925972174-2777188894367262013
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 맞음: MEVA:2018-03-11.11-30-00.11-35-00.school.G419:background:0
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:9158066341582218483-4612970329088402281
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:switch:2686789122084218455-5127489632369387187
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 틀림: MEVA:2018-03-07.17-20-00.17-25-00.school.G638:background:3600
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 틀림: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:background:0
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:switch:3355642307722355485-1856721223431627559
- 2026-12-29_1548_e2-tune-loiterfp-both-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:object:M271
