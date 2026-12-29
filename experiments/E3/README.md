# E3 시간 정확도: 시간 표기 T0~T3 비교

상태(2026-12-29): 설계([`DESIGN.md`](DESIGN.md)) 승인. 튜닝용(`e3-tune03`)과 **평가용**(`e3-eval02`. `e3-eval01` 은 다른 실험과 겹친 조건) T0~T3 실행 완료(프롬프트 e3-v0.4). 채점은 **AI 초안, 사람 확인 전**이라 확정이 아니다. `e3-tune01`·`t3smoke01`·`tune02` 는 프롬프트에 데이터셋 ID(정답 단서)가 들어가 있어 결과로 쓰지 않는다([`results/past-leak/`](results/past-leak/README.md)). 수치는 [`LOG.md`](LOG.md).

## 비교하는 것
같은 낙상 이벤트, 같은 프레임(최대 8장)에 시간 표기만 바꿔 clip(구간 판정)을 부른다.

| 표기 | 모델에 주는 것 |
|---|---|
| T0 | 시간 없음. 프레임 번호와 순서만 |
| T1 | 프레임 앞 `[t=+N.Ns]` 클립 상대 초 (명세 기본안) |
| T2 | 프레임 앞 `[HH:MM:SS]`. 공개 데이터는 촬영 시각이 없어 이벤트별 임의 시각(`--t2-seed`) |
| T3 | 같은 프레임을 mp4(fps 메타데이터)로 만들어 `video_url` 로 전달 |

T3 은 2026-12-29 스모크(2건)에서 vLLM 0.35.0 이 받는 것을 확인했다(`video:1` 필요). 타임스탬프가 맞게 반영되는지는 2건으로 판단하지 못했다.

## 입력
| 데이터 | 낙상 시작·끝 | bbox | 분할 |
|---|---|---|---|
| CAUCAFall 낙상 | class 1 라벨 | 라벨 | E0-1 지정(피험자 1·2·3·4·6 튜닝) |
| GMNCSA24-FO 낙상 영상 | `Fall*` 구간 | 자동 생성(yolo11n) | 촬영 번호(파일 이름 앞 숫자) 1~13 튜닝, 14~25 평가 |

- 판정 시각: entered = 낙상 시작, started = entered + 2초(`hold_ms`, 미확정).
- 구간(**E3 전용, 명세의 N=3 구간이 아니다**): entered − P ~ started + N′, P·N′ 은 각각 균등 1~8초(`--pre-range`·`--post-range`, `--jitter-seed` 0). 영상 길이를 넘지 않는다. 네 표기에 같은 구간. 1fps 로 읽어 균등 샘플링.
- 규칙 충족 시각·`hold_ms`·P·N′ 은 프롬프트에 넣지 않는다(낙상 시작이 계산된다).
- 본 비교는 T0·T1·T2. T3 은 스모크가 통과할 때만 참고 비교(bbox 를 프레임마다 끼울 수 없어 조건이 다르다).
- mock 점검에서 센 수(2026-12-23): 125건 = CAUCAFall 50(튜닝 25·평가 25), GMNCSA24 75(튜닝 50·평가 25). 순서 평가 대상(라벨 2단계 이상) 68건(튜닝 43·평가 25). 영상이 짧아 제외 2건.

## 지표와 해석 (명세 8.4. 정의가 없는 부분은 아래처럼 정함)
- **낙상 시작 오차**: 채점자가 낙상 단계에 연결한 `timeline` 항목의 시각 − 라벨 시작. 중앙값·최대.
- **끝 오차**: 그다음 항목의 시각 − 라벨 끝. 라벨 끝이 구간 안이고 영상 끝에서 잘리지 않은 이벤트만.
- **순서 정답률**: 라벨 단계가 모두 서로 다른 항목에 순서대로 연결된 이벤트 비율(2단계 이상).
- 흔들어도 모델 없는 기준선이 세므로 **순서 정답률(GMNCSA24)을 더 무게 있게 보고, 두 지표를 모두 보고**한다(2026-12-28 확정).
- 프롬프트는 "각 항목의 t_sec 는 그 단계가 시작된 시점"을 요청한다. 12/22 의 "첫 항목 = 시작, 마지막 항목 = 끝"은 여러 단계가 있는 영상에서 첫 항목이 낙상이 아니라 걷기 등이 되어 바꿨다.
- **기준선**(함께 읽는다): ① 클립 첫 프레임 ② 마지막 프레임 − c ③ 첫 프레임 + c (c 는 튜닝용 라벨의 중앙값). mock 점검에서 평가용 50건의 오차 중앙값은 ② 0.69초, ③ 0.72초(라벨·영상 길이로 계산).
- 프레임 간격은 중앙값 1.0초, 최대 약 1.7초다. 그보다 작은 표기 간 시각 오차 차이는 해석에 주의한다.

## 한계
- 결론은 쓰러짐 장면에 한정된다. 모두 연기 영상이다.
- GMNCSA24 의 bbox 는 자동 생성이고 눈으로 확인하지 않았다(E3 낙상분). 라이선스도 확인하지 못했다.
- CAUCAFall 은 낙상 라벨이 영상 끝까지 이어져 끝 오차를 거의 낼 수 없다.
- CAUCAFall 평가분은 E0-1 이 이미 돌렸다(E3 의 시각 지표를 본 것은 아니다).

## 실행
```powershell
python experiments/E3/e3_runner.py --run-id e3-mock01 --mock --split all --notation T0,T1,T2,T3 --cauca-root D:/vlmlab_data/caucafall/extracted --gmncsa-root D:/vlmlab_data/hf/GMNCSA24-FO --yolo-model D:/vlmlab_data/models/yolo11n.pt
```
```powershell
python experiments/E3/e3_runner.py --run-id e3-tune01 --split tune --model qwen3-vl-4b --base http://127.0.0.1:8000/v1 --notation T0,T1,T2 --gpu 0 --cauca-root D:/vlmlab_data/caucafall/extracted --gmncsa-root D:/vlmlab_data/hf/GMNCSA24-FO --yolo-model D:/vlmlab_data/models/yolo11n.pt
```
- T3 스모크는 `--notation T3 --limit 1` 로 먼저 한다.
- 채점은 AI 초안 후 사람 확인(DESIGN 11.7). 확인 전 수치는 "AI 초안 채점"으로 적는다.
- 서버는 영상 입력을 켜서 띄운다(5080 UUID 만, `all` 금지. 나머지는 [E1 SERVER.md](../E1/SERVER.md) 와 같음):

```
~/bin/docker run -d --name vlm-e3-qwen3-vl-4b --device nvidia.com/gpu=<5080 UUID> --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8000:8000 \
  -v ~/vlm_e4/models/Qwen3-VL-4B-Instruct:/models/Qwen3-VL-4B-Instruct:ro \
  vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56 \
  /models/Qwen3-VL-4B-Instruct --served-model-name qwen3-vl-4b --dtype bfloat16 \
  --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt '{"image":16,"video":1}'
```
- 평가용은 `--split eval` 로 **한 번만**. `--split all` 은 `--mock` 에서만 된다.
- 실서버 실행은 사용자 승인 뒤에만, GPU 는 5080 하나만(`experiments/README.md`).

채점: run 폴더의 `order_review.csv` 를 복사해 `match_index`(라벨 단계에 해당하는 timeline 항목 번호, 없으면 0)를 채운다. 표기는 가려져 있으니 **`order_key.csv` 는 열지 않는다.**
```powershell
python experiments/E3/e3_runner.py --score <run 폴더> --mapping <채운 CSV> --run-id e3-score01
```

## 결과 폴더
`results/<날짜_시각>_<run-id>/`: `meta.json`, `calls.jsonl`, `events.json`, `summary.csv`, `summary.txt`, `order_review.csv`, `order_key.csv`. 기존 폴더는 수정하지 않는다. 채점 결과는 새 폴더에 쓴다.
