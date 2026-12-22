# E1 모델 비교

상태: 코드만 준비. 실측 없음. 명세 v0.9 8.3, 지표 8.4.

## 구성
- `models.py`: 모델 분류(프로필). 모델마다 다른 것은 여기만 고친다.
- `e1_runner.py`: `experiments/E0-1/e0_1_runner.py`를 그대로 불러 쓰고, 프로필 적용·호출 기록·지연/스키마 표만 더한다. E0-1 러너가 바뀌면 E1에도 반영되므로, E0-1 업데이트를 `main`에서 받은 뒤 `--mock`으로 다시 점검한다.

## 모델 분류
| 프로필 | 계열 | 파라미터 | 사고 끄기 | 서버 확인 |
|---|---|---|---|---|
| `qwen3-vl-4b` (기준선) | Qwen3-VL | 4.44B | 해당 없음 | E4-1에서 확인 |
| `qwen3.5-4b` | Qwen3.5 | 4.66B | 요청에 `enable_thinking=false` | 미확인 |
| `qwen2.5-vl-3b` | Qwen2.5-VL | 3.75B | 해당 없음 | 미확인. 연구용 라이선스(상업 이용 제한) |
| `gemma-4-e2b` | Gemma 4 | 5.12B | 요청에 `enable_thinking=false` | 미확인 |

비교 모델과 크기는 2026-12-22 결정. Qwen2.5-VL 7B와 Gemma 4 E4B는 5080 16GB에 원본 정밀도로 안 올라갈 것으로 추정해 뺐다(파일 크기로 계산, 서버에서 띄워 본 것은 아님).

## 실행
서버는 사람이 5080만 지정해 모델 하나씩 띄운다(`gpu=all` 금지, 추측 디코딩 끔). `--served-model-name`은 프로필의 `served` 값.

```
python experiments/E1/e1_runner.py --profile qwen3-vl-4b --run-id e1-run01 --mock --label-fps auto --window-sec 3 --datasets-root D:/vlmlab/datasets
```
`--label-fps`, `--window-sec`은 E0-1과 같이 미정 값이라 인자로 받는다(위 값은 예시이며 확정값이 아니다).
실서버는 `--mock`을 빼고 `--base`, `--gpu`, `--serving-note`, `--model-revision`, `--precision`, `--serving-image`를 함께 준다.
결과는 `experiments/E1/results/<시각>_<run-id>/`.

## E0-1 업데이트 때 반영할 것 (미정)
- 평가 데이터셋, 튜닝/평가 분리, 반복 횟수
- 비교에 쓸 프롬프트 버전(`--prompt-version`)
- `label_fps`, `window_sec`, 침입·이탈 판정 기준

## 정해야 할 것
- Qwen2.5-VL 3B 라이선스로 채택까지 가능한지
- bbox 좌표 표기: 지금은 모든 모델에 0~1000 상대 좌표를 같게 준다("같은 입력"). 계열마다 원래 쓰는 표기가 다를 수 있어 결과에 함께 적는다.
