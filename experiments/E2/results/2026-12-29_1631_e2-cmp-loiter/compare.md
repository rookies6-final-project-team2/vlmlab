# E2 조건 비교 (합격선 미정, 판정하지 않음)

기준: 2026-12-29_1553_e2-tune-loiter-orig-count8

| run | 형태 | 뽑기 | 미탐(진짜 중) | 오탐 제거 | 판정 실패 | is_person | 기준보다 맞음/틀림 | 입력 토큰 p50 quick/clip | 호출 ms p50 quick/clip |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-29_1553_e2-tune-loiter-orig-count8 | orig | count:8 | 7/61 | 산출 불가 (분모 0) | 0 | 59/61 | 0/0 | 397/2626 | 375/5299 |
| 2026-12-29_1602_e2-tune-loiter-overlay-count8 | overlay | count:8 | 2/61 | 산출 불가 (분모 0) | 0 | 59/61 | 5/0 | 360/2442 | 395/5374 |
| 2026-12-29_1611_e2-tune-loiter-crop-count8 | crop | count:8 | 6/61 | 산출 불가 (분모 0) | 0 | 61/61 | 7/6 | 214/1309 | 410/5113 |
| 2026-12-29_1620_e2-tune-loiter-both-count8 | both | count:8 | 11/61 | 산출 불가 (분모 0) | 0 | 60/61 | 5/9 | 498/3444 | 435/5709 |

1~2건 차이는 차이로 보지 않는다. 유형이 섞여 있으면 각 run 의 summary.txt 의 유형별 표를 함께 본다.

## 기준과 달라진 이벤트
- 2026-12-29_1602_e2-tune-loiter-overlay-count8 맞음: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:loiter:1951151056698648088
- 2026-12-29_1602_e2-tune-loiter-overlay-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:4145228157844005132
- 2026-12-29_1602_e2-tune-loiter-overlay-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:9158066341582218483
- 2026-12-29_1602_e2-tune-loiter-overlay-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:2891012526884366007
- 2026-12-29_1602_e2-tune-loiter-overlay-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:6266325848240366074
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-11.16-15-01.16-20-01.school.G336:loiter:2883033623591199120
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-11.16-15-01.16-20-01.school.G336:loiter:3418754673899938010
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:loiter:1951151056698648088
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:4145228157844005132
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:9158066341582218483
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:2891012526884366007
- 2026-12-29_1611_e2-tune-loiter-crop-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:6266325848240366074
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:8953691290468983924
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:4827322532496974977
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:2150296925531841472
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:8415432281306408612
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:394119135286830601
- 2026-12-29_1611_e2-tune-loiter-crop-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:5674159060332979316
- 2026-12-29_1620_e2-tune-loiter-both-count8 맞음: MEVA:2018-03-11.16-15-01.16-20-01.school.G336:loiter:3418754673899938010
- 2026-12-29_1620_e2-tune-loiter-both-count8 맞음: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:loiter:1951151056698648088
- 2026-12-29_1620_e2-tune-loiter-both-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:4145228157844005132
- 2026-12-29_1620_e2-tune-loiter-both-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:9158066341582218483
- 2026-12-29_1620_e2-tune-loiter-both-count8 맞음: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:2891012526884366007
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:3307789432762312586
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-11.11-25-00.11-30-00.school.G330:loiter:394119135286830601
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-07.17-35-06.17-40-06.school.G339:loiter:1480165898918733505
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:623567776541417782
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:7555578180720240038
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:7670634436282098779
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:4062846763723694210
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:5674159060332979316
- 2026-12-29_1620_e2-tune-loiter-both-count8 틀림: MEVA:2018-03-15.15-15-00.15-20-00.school.G421:loiter:2686789122084218455
