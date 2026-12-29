# E0-1 (VLM 자체 정확도)

E0-1 실험 전용 안내다. 결과·판단은 `LOG.md`가 기준이고, 이 문서는 진행 순서와 실행 방법만 적는다. 수치는 `LOG.md`에 있는 것만 인용한다. 목적·지표·합격선은 `docs/spec/vlm_design_experiment_plan_v0.9.md` 8장, 요청·응답은 `vlm_io_spec_v0.8.md`를 본다.

## 무엇을 재나
- 오탐 제거율, VLM 미탐률, quick 의 is_person 정확도. 유형·데이터셋별로 따로 내고 합치지 않는다.
- 추측 디코딩을 켰을 때의 정확도 비교(주 측정은 끈 상태).
- 합격선은 미정이라 합격·불합격을 판정하지 않는다. 오탐 제거율만 올리고 미탐이 느는 방향은 택하지 않는다(8장).
- VLM 은 학습시키지 않는다. 바꾸는 것은 프롬프트뿐이다.

## 파일
| 경로 | 내용 |
| --- | --- |
| `e0_1_runner.py` | 러너(quick·clip 호출, 집계). `--mock` 은 배관 점검용이며 결과로 쓰지 않는다 |
| `public_loader.py`, `cctv_loader.py` | 데이터 읽기(원본은 읽기만 한다) |
| `prompts.py` | 프롬프트 변형. 이름이 `meta.json` 의 `prompt_version` 에 남는다. 확정본은 총괄에 요청해 `vlm/core.py` 에 반영 |
| `LOG.md` | 날짜순 추가 전용 기록 |
| `results/<날짜_시각>_<run-id>/` | 실행 한 번당 폴더 하나(`calls.jsonl`, `summary.csv`, `summary.txt`, `meta.json`, `run_args.json`). 기존 폴더는 수정하지 않는다 |

## 데이터 구분
| 구분 | 데이터 | 튜닝/평가 분할 |
| --- | --- | --- |
| 본 결과(라벨 상자) | CAUCAFall | 튜닝 피험자 1·2·3·4·6 / 평가 5·7·8·9·10 |
| 본 결과 | CAVIAR, MEVA 배회 | **없음(미정)**. 프롬프트 수정 근거로 쓰기 전에 나눠야 한다(카메라·촬영 구간 단위) |
| 참고 | Charades | 데이터에 tune/eval 지정. 평가분 영상은 보지 않는다 |
| 참고 | GMNCSA24, CAVIARDATA2, MEVA 문 출입 | 없음 |
| 팀 평가셋(상자 자동 생성, 12/28 초본 대표값) | 팀장 제공 83클립(AI Hub·CAUCAFall) | 받은 분할: 조정 21 / 평가 62. 평가용은 12/28 에 1회 사용 |

**이미 열어 본 평가용:** CAUCAFall Subject.8 Fall forward, Subject.9 Fall forward, Subject.10 Fall backwards. 프롬프트 수정 근거로 쓰지 않고, 통과해도 개선으로 세지 않는다. 기준선(`cauca02`)은 평가용까지 돌렸으므로 평가용이 한 번도 안 쓰인 상태는 아니다.

## 진행 순서
| 단계 | 할 일 | 넘어가는 조건 | 상태 |
| --- | --- | --- | --- |
| 1 | 기준선 측정(프롬프트 `mock-v0.2`) | 판정 실패 0 또는 원인 기록 | 완료(`cauca02`, `caviar02`, `meva-loiter01`) |
| 2 | 틀린 건의 응답을 읽고 원인 분류(튜닝용만) | 고칠 것과 못 고칠 것 구분 | 쓰러짐 완료 |
| 3 | 프롬프트 변형을 튜닝용에만 측정(`--split tune`) | 미탐이 늘지 않고 오탐 제거가 늘거나 같음 | 완료: p1·p2 탈락, p3 보류(튜닝용 미탐 1→2) |
| 4 | p3 를 평가용에 **한 번만** 측정(`--split eval`) | 기준선의 같은 평가분과 비교 | 완료(`p3-eval01`), 판정 개선 없음 |
| 5 | 총괄에 `vlm/core.py` 반영 요청 | 사용자 승인 | 요청 안 함(채택안 없음) |
| 6 | 추측 디코딩 켜고 같은 입력 비교 | 판정 일치 여부 기록 | 전 |

- 변형을 고치면 이름을 새로 붙인다(`e0-1-p2`). 시도한 변형과 결과는 모두 `LOG.md` 에 남긴다.
- 같은 조건에서도 입력(프레임·시각)이 조금 바뀌면 몇 건이 뒤집힌다. 1~2건 차이는 개선으로 단정하지 않는다.

### 3단계 기준선(튜닝용 40건, `cauca02` 에서 추림)
오탐 제거 12/15, 미탐 1/25. 틀린 것: Subject.1·3 Kneel, Subject.4 Pick up object(제거 실패), Subject.2 Fall forward(미탐).

## 정해야 할 것
- `dispatch_needed` 를 true 로 하는 기준(명세는 "출동 권고"라고만 한다). `e0-1-p1` 은 "실제 쓰러짐이면 true" 초안.
- 배회의 오탐 기준. 명세는 ROI 안 행동 묘사만 정한다. 대기안: "체류 시간은 규칙이 이미 쟀으므로 앉아 있거나 거의 안 움직여도 오탐이 아니다. 대상이 사람이 아닐 때만 true. 확인이 필요한 행동(문·창·물건을 살피거나 만짐)이면 dispatch_needed true". **MEVA 실패 응답을 보고 쓴 것이라 분할을 정하기 전에는 적용하지 않는다.**
- CAVIAR·MEVA 의 튜닝/평가 분할.

## 실행
서버 기동과 GPU 지정은 `experiments/E4-1/README.md` 의 "서버" 절과 같다(5080 만, `--name vlm-e0`, 이 PC 에서는 SSH 터널). 측정 전 `nvidia-smi` 로 비어 있는지 확인하고, 끝나면 내가 띄운 컨테이너만 내린다. 서버는 18:00 에 꺼진다.

```
python experiments/E0-1/e0_1_runner.py --run-id e0-1-p1-tune01 --dataset caucafall --split tune --prompt-version e0-1-p1 \
  --cauca-root <CAUCAFall 폴더> --window-sec 3 --base http://127.0.0.1:8000/v1 --model qwen3-vl-4b \
  --gpu <5080 UUID> --precision BF16 --model-revision <리비전> --serving-image <이미지 다이제스트> --serving-note "<서버 조건>"
```
- `--window-sec 3` 과 판정 시각의 2초·1초·30초는 임시값이다(`meta.json` 에 남는다).
- 측정 전에 코드를 커밋해 `meta.json` 의 `git_rev` 가 실제 코드를 가리키게 한다.

## 기록
`summary.csv` 를 확인한 뒤 `LOG.md` 에 날짜순으로 추가한다. 커밋은 `[exp(e0-1)] 요약`, 본문에 `변경 전:`/`변경 후:` 수치.

## 알려진 한계
- 12/28 팀 평가셋 평가용: 오탐 제거 25/32, 미탐 5/30, is_person 58/62 (조정용 8/8, 1/13 보다 낮음). 합격선 미정, 모델 4B 는 잠정. 평가용을 보고 프롬프트를 고치지 않는다.
- 라벨 상자를 넣은 이상적 입력이다(엔진 출력이 아니다). ROI 가 없다.
- 오탐은 구성한 것이며 엔진이 실제로 틀린 사례가 아니다.
- CAUCAFall 은 연기한 낙상이고 피험자가 10명이다.

## 팀 쓰러짐 평가셋 (`--dataset team-fall`, 2026-12-28)

E0-1·E1 공통 입력이다. 읽기 규칙은 `LOG.md` 2026-12-28 "팀 쓰러짐 평가셋 읽기 규칙".

```powershell
python experiments/E0-1/e0_1_runner.py --dataset team-fall --team-root "D:\vlmlab_data\team_eval\VLM 평가셋\구간판정_쓰러짐" --team-boxes D:\vlmlab_data\team_fall_boxes_v3.json --split tune --window-sec 3 --label-fps auto --run-id <run-id> --base http://127.0.0.1:8000/v1 --model qwen3-vl-4b
```

- `--team-boxes` 파일이 있으면 그대로 쓴다. 없을 때만 `--yolo-model <yolo26s-person-v3.pt>` 로 만든다(평가셋 폴더 밖에).
- E1 처럼 다른 러너는 `public_loader.team_fall_events(<평가셋>, <상자 JSON>)` 의 이벤트 목록을 쓰면 입력이 같아진다.
- `--label-fps` 는 이 데이터에 쓰이지 않지만 러너가 요구한다.

탐지가 놓친 클립은 사람이 상자를 그린다(`draw_boxes.py`, 원본·V3 상자 파일은 읽기만). 측정 때 `--team-human-boxes <JSON>` 을 더한다.

```powershell
python experiments/E0-1/draw_boxes.py --team-root "D:\vlmlab_data\team_eval\VLM 평가셋\구간판정_쓰러짐" --team-boxes D:\vlmlab_data\team_fall_boxes_v3.json --out D:\vlmlab_data\team_fall_boxes_human.json
```

## 배회 구성 오탐 눈 검수

`review_loiter.py --meva-root <meva> --yolo-model <yolo11n.pt> --cache <목록.json> --out <판정.json>` 은 튜닝 카메라의 구성 오탐을 하나씩 보여 주고(1 오탐, 2 아님, 3 구분 불가) 판정을 저장한다. 목록·판정 파일은 MEVA 폴더 밖에 둔다. 측정할 때 러너에 `--loiter-review <판정.json>` 을 주면 1로 확인한 것만 쓴다. `meva-loiter-fp` 의 사람 바꿔치기는 두 상자가 겹치는 순간(IoU 0.1 이상, 러너 설정)에 한 번만 갈아탄다(2026-12-28).
