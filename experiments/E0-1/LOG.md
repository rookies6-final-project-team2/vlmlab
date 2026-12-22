# E0 LOG (날짜순, 추가만)

## 2026-12-09 E0 드라이런 도구를 experiments/E0/로 이동  (실측 없음, results 폴더 없음)
- 변경: `vlm/e0.py`(구 `mock/e0_mock.py`)를 `experiments/E0/e0_dryrun.py`로 옮기고 이름을 바꿨다. 코드 로직은 그대로, 사용법 문자열과 문서 경로만 고쳤다. 이 도구는 `vlm/`을 import하지 않는다.
- 이유: E0 전용 도구라서 공용 `vlm/`이 아니라 실험 폴더에 둔다(experiments/README.md 규칙). E4와 같은 방식.
- 수치: 없음. `make`가 만드는 이벤트 CSV의 `mock_fields` 열 값은 가짜이며 E0 결과가 아니다.
- 확인: 샘플 폴더(`D:\gpu_test\Sample`, `New_Sample`)로 `make`→`analyze`를 임시 폴더에 실행해 동작만 확인했다(결과로 저장하지 않음).
- 다음: 실제 E0는 팀 라벨로 채운 같은 열 구성의 CSV(`e0_dryrun.py`의 `COLS`)를 `analyze`에 넣어 돌린다. 라벨 데이터와 오탐 원인 분류 기준은 아직 정해지지 않았다.

## 2026-12-15 E0-1 러너로 개조: e0_dryrun.py -> e0_1_runner.py  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: `exp/E0-1`(origin/main 에서 분기)에서 `experiments/E0/`를 `experiments/E0-1/`로 옮기고 `e0_dryrun.py`를 `e0_1_runner.py`로 고쳐 썼다. 가짜 엔진 지표·가짜 오탐 생성과 원인 분해 집계는 뺐다(E0-2 몫). 대신 `vlm.dataset`·`vlm.judge`로 이벤트마다 quick(전체)·clip(배회·쓰러짐만)을 불러 오탐 제거율·VLM 미탐률(명세 8.4)의 분자/분모를 집계한다. 입력은 Sample2 근거 bbox(라벨 bbox 입력 기준, 이상적 입력)이고 오탐 등은 `--extra-csv`로 받는다.
- 확인(`--mock`, 모델 호출만 가짜): 6건 중 4건은 영상 읽기·요청 조립·판정·집계·저장이 끝까지 돌았다. 2건(lo_e1281 c2, bl_e0272 c1)은 `frame_id/15`로 만든 시각이 영상 길이(약 30초)를 넘어 프레임을 못 읽어 판정 실패로 집계됐다. 15fps 추정이 장면·시점마다 맞지 않는다는 뜻이며 label_fps 는 여전히 미확정이다.
- 수치: 없음. mock 응답은 가짜라 결과로 쓰지 않는다. 오탐 제거율 분모는 0(진짜 오탐 라벨이 없다).
- 다음: label_fps 확정 또는 시점별 시각 기준 정하기, 오탐 라벨 영상 확보(`--extra-csv`), 쓰러짐 bbox 입력 방식 결정, 그 뒤 실서버 스모크.

## 2026-12-15 E0-1 집계를 유형별로 분리, meta 문구 보강  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: 집계를 유형별 표로 바꿨다. 배회·쓰러짐은 8.4 그대로(clip `is_false_positive`, clip 결과 우선), 침입·이탈의 quick `is_person=false` 판정은 8.4가 직접 정의하지 않는 E0-1의 해석이라 기준을 표에 적고 한 비율로 합치지 않는다. 분모 0은 "산출 불가", 나머지는 분자/분모 개수만 적고 비율·합격선 판정은 하지 않는다. `meta.json`에 label_fps 미확정(시점별로 다를 수 있음, 반례 3건)과 판정 기준 해석, window_sec 임시 값 문구를 넣었다.
- 확인: `py_compile` 통과, `--mock` 재실행으로 표 형식 확인(진짜 6건: 침입 4·배회 2, 오탐 0건, 판정 실패 2건은 label_fps 반례).
- 수치: 없음. mock 값은 가짜다.
- 사용자 확인 대기: 침입 판정 해석, window_sec 임시 3, 튜닝/평가 분리, 반복 횟수, 정답 라벨 담당. 정해지기 전에는 실서버 실측을 시작하지 않는다.

## 2026-12-17 추측 디코딩 판정 필드 비교 준비: 러너 --repeat·--gpu·--serving-note, compare_runs.py 추가  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 배경: E4 run12에서 n-gram 추측 디코딩이 clip 지연을 줄였지만 출력이 같은지는 확인하지 못했다(clip 텍스트가 기준 서버끼리도 달라 원인 분리 불가, 판정 필드 미확인). 총괄 세션이 이 확인을 E0-1에 묶었다(사용자 결정 12/17).
- 변경: `e0_1_runner.py`에 `--repeat`(같은 입력 반복, 서버 비결정성 기준선용. 기본 1, 집계 표는 1회차만), `--gpu`·`--serving-note`(meta.json 기록, GPU 지정 규칙)를 넣고 summary.csv에 `rep`·`quick_confidence`·`clip_dispatch_needed`·`clip_needs_more_frames`·`clip_confidence`를 추가했다. `compare_runs.py`를 새로 추가했다: 두 실행의 summary.csv에서 같은 이벤트·회차의 판정 필드(`quick_is_person`, `clip_is_false_positive`, `clip_dispatch_needed`, `clip_needs_more_frames`, `vlm_says_fp`) 일치 개수와 confidence 차이를 내고, 각 실행 안의 반복 일치(기준선)를 같이 낸다. 입력 폴더는 읽기만 하고 결과는 새 폴더에 쓴다.
- 확인(`--mock`): `--repeat 2` 실행 둘을 비교해 표가 나오는 것과, 한쪽 summary.csv 한 칸을 바꾼 복사본으로 교차 불일치가 목록에 잡히는 것을 확인했다. mock 응답은 가짜라 일치 수치는 결과가 아니다. py_compile 통과.
- 서버 실행은 하지 않았다(GPU 점유, 사용자 승인 필요). 켠 서버와 끈 서버는 각각 5080(호스트 0번)만 지정해 사람이 띄워야 한다. 켜는 옵션은 E4 run12 항목의 `--speculative-config` 값을 그대로 쓰고 튜닝하지 않는다.
- 한계(실행 전에 알아야 함): 지금 입력에서 프레임을 읽을 수 있는 이벤트는 4건이고 clip 대상(배회)은 `lo_e1281` c1 하나뿐이라 clip 판정 필드 비교 표본이 사실상 1개다(`frame_id/15` 반례로 2건 제외, label_fps 미확정). 반복 횟수·튜닝/평가 분리는 미정.
- 다음: 사용자 승인과 서버 준비 후 켠/끈 서버에 같은 인자로 러너를 돌리고(`--repeat` 값은 사용자와 정함) `compare_runs.py`로 비교.

## 2026-12-17 러너를 명세와 대조해 수정 (clip 프레임 수·entered_at·meta 기록 항목)  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 대조 기준: `vlm_io_spec_v0.8.md` 요청 필드·구간 공식(`max(entered_at-10초, started_at-30초)`), `vlm_design_experiment_plan_v0.9.md` 8.4 지표와 8.6 기록 항목. 사용자 요청으로 코드를 고쳤다. 범위는 `experiments/E0-1/`뿐, 공용 `vlm/`은 그대로.
- 변경 1: clip 요청의 `entered_at`을 `started_at - 체류`로 맞추고 구간 시작도 같은 체류로 계산한다. 이전에는 `entered_at=started_at`(체류 0)으로 보내면서 구간은 기본 체류 20초로 잡아 한 요청 안에서 값이 어긋났다. 체류는 라벨에 없어 `--dwell-sec`로 받고 없으면 core 의 유형별 기본값(규칙 값 아님)을 쓴다. 호출 기록에 `dwell_sec`을 남긴다.
- 변경 2: clip 에 보내는 프레임을 `--clip-frames`(기본 8, 러너 설정)로 균등 샘플링한다. 이전에는 1fps 로 뽑은 전부를 보내 `lo_e1281` c1 이 18장이었다. E4 서버 스모크 설정은 `--limit-mm-per-prompt {"image":16}`이라 실서버에서 거절될 수 있었다(이 한도는 채택값이 아님). mock 으로 clip 이 18장에서 8장으로 줄어든 것을 확인했다.
- 변경 3: meta.json 에 8.6 기록 항목을 채울 자리를 넣었다: `--model-revision`, `--precision`, `--serving-image`, `dataset_version`(Sample2 파일 (경로, 크기) 해시, 파일 내용은 읽지 않음), `clip_frames`, `dwell_sec`, 그리고 `assumptions`(is_ir=False, rule={}, 체류 기본값, quick 프레임 선택, mock 단계 프롬프트).
- 변경 4: summary.csv 에 `error` 열을 넣고 summary.txt 에 판정 실패 목록과 사유를 적는다.
- 확인: `py_compile` 통과, `--mock` 실행으로 판정 실패 2건의 사유(프레임을 읽지 못함), clip 8장, meta 항목 확인. 모델 응답은 가짜다.
- 하지 않은 것: 결과 폴더 이름 형식(E4 는 `YYYYMMDD_HHMMSS`, 여기는 `YYYY-MM-DD_HHMM`)은 건드리지 않았다. 튜닝/평가 분리, 오탐 라벨, label_fps 확정은 미정이라 그대로다. 수치 없음.

## 2026-12-18 러너에 --resume·큐 모드 추가  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 배경: 총괄 세션이 전한 사용자 요청. 데이터셋을 크게 늘려 run 이 길어지고 반복도 늘며, 팀 GPU 서버가 매일 18시에 꺼지고 SSH 터널이 끊길 수 있다. 범위는 `experiments/E0-1/`뿐, 공용 `vlm/`은 그대로.
- `--resume <run 폴더>`: 끝나지 않은 run(summary.csv·meta.json 없음)만 이어 쓴다. 끝난 폴더는 거부해 기존 결과를 수정하지 않는다. 처음 실행의 인자를 `run_args.json`에 저장해 두고 이어갈 때 다르면 거부한다(API 키·`--resume`·`--queue`·`--results-root`는 비교에서 뺌). 끝까지 기록된 (이벤트, 회차) 묶음만 재사용하고, 덜 쓰인 묶음·깨진 마지막 줄·연결 실패(503·504)가 섞인 묶음은 버리고 다시 부른다. 묶음마다 `group_end` 표시를 쓰고 매번 flush·fsync 한다. summary.csv·summary.txt·meta.json 은 끝에 한 번만 쓰고, meta.json 의 `resume`에 이어붙인 시각·재사용 수·다시 부른 수를 남긴다(`resume_log.jsonl`을 모은 것).
- 연결 실패 자동 중단: 503·504 가 `--max-consecutive-fail`(기본 5, 0 이면 끝까지)번 연속이면 중단하고 `--resume` 안내를 출력한다. 요청에 없던 추가이며, 서버가 꺼진 동안 실패 기록만 쌓이는 것을 막으려는 것이다. Ctrl-C 도 같은 상태로 남는다.
- `--queue <목록.json>`: 항목(JSON 리스트, 키는 인자 이름의 -를 _로)을 순서대로 run 폴더 1개씩 실행. 위 인자가 기본값이고 항목 값이 우선. 항목마다 `/models` 로 서버 응답을 확인해 없으면 skipped 로 두고 다음으로 넘어간다(서버 기동은 사용자 수동). 진행은 `results/<시각>_queue-<이름>/queue_state.json`, 같은 큐를 `--queue 같은파일 --resume <큐 폴더>`로 이어 실행하며 끝난 항목은 건너뛰고 중단된 항목은 그 run 폴더를 `--resume`으로 이어간다. 큐 파일 내용이 바뀌면 거부.
- 확인(모두 `--mock`): 중간 중단 후 이어서 끝낸 summary.csv 가 처음부터 끝까지 한 번에 돈 것과 같음, 마지막 줄을 일부러 깨뜨린 파일 복구, 인자 불일치·끝난 폴더 거부, 연속 503 자동 중단, 큐에서 서버 없는 항목 skipped·Ctrl-C 후 재개로 완료. `py_compile` 통과.
- 확인하지 못한 것: 실제 vLLM 서버·SSH 터널이 끊기는 상황(503·504 가 실제로 어떻게 나오는지)과 `/models` 응답은 실서버에서 못 봤다. mock 값은 가짜이며 결과가 아니다.

## 2026-12-22 튜닝용·평가용 분리 결정과 촬영 구간 겹침 확인  (라벨만 읽음, 실측 없음)
- 결정(사용자): 다각도 CCTV 생활안전 데이터의 학습(TL)을 튜닝용, 검증(VL)을 평가용으로 쓴다. "특정 인물을 뒤따라가며 배회"는 추적 대상이 여럿이라 제외.
- 확인(TL 1,096장면, VL 138장면): 장면 ID 는 겹치지 않는다. 그러나 날짜·CCTV 배치가 같고 60초 이내에 찍은 TL 촬영이 있는 VL 장면이 41/138, 600초 이내는 123/138. 데이터셋의 학습·검증 분리는 카메라·촬영 구간 단위가 아니다(명세 8.2 는 그 단위로 나누라고 함).
- 미정: 튜닝용에서 VL 과 가까운 촬영을 뺄지. 같은 날짜·배치에서 10분 넘게 떨어진 TL 만 쓰면 769장면(배회 구역 218, 침입 경계선 171, 침범 380), 30분이면 429, 60분이면 270.
- 참고: 라벨 `source`는 `or`와 `re`가 섞여 있다(TL 영상 1,794 / 398, VL 240 / 36). `re`의 뜻은 제공처 문서로 확인하지 못함.

## 2026-12-22 프롬프트 튜닝 예정에 따른 튜닝용 범위  (결정 기록, 실측 없음)
- 사용자: E0-1 에서 프롬프트를 고칠 예정. 모델 가중치는 학습시키지 않는다.
- 따라서 튜닝용은 TL 중 VL 과 같은 날짜·CCTV 배치에서 10분 이내에 찍힌 장면을 뺀 769장면, 평가용은 VL. 카메라는 두 쪽이 같으므로 결과에 함께 적는다.

## 2026-12-22 PR #61 리뷰 지적 수정, is_person 정확도·프롬프트 선택·다각도 로더 추가  (mock 배관 점검만, 실측 없음)
- 리뷰 1: clip 프레임 샘플링이 bbox 붙은 프레임을 버릴 수 있었다(lo_e1281 c1 18장 중 bbox 2장, 4장 샘플이면 0장). 처음·끝과 bbox 프레임을 먼저 남기게 바꿨고, 4장으로도 bbox 2장이 남아 200 인 것을 확인. 호출·summary.csv 에 보낸 장수와 bbox 장수를 남긴다. clip 실패로 quick 판정이 쓰인 건은 summary.txt 에 따로 적는다.
- 리뷰 2·3: compare_runs.py 가 clip_frames·dwell_sec·tol_sec·max_tokens·dataset_version·datasets·limit·prompt_version 차이를 경고하고, 한쪽에만 있는 (event_id, rep)를 출력한다.
- 작은 것: --repeat 1 미만 거부, 데이터셋 해시의 경로를 as_posix 로 통일(이전 run 의 sha1 과는 달라진다).
- 지표: 유형별 is_person 정확도(8.1). 배회·쓰러짐 오탐은 사람일 수 있어 extra-csv 의 is_person 열이 없으면 '모름'으로 뺀다.
- 프롬프트: prompts.py 에 변형을 두고 --prompt-version 으로 고른다. 지금은 공용 기본(mock-v0.2) 하나뿐이고 변형은 아직 없다.
- 로더: cctv_loader.py, --dataset cctv --cctv-root --cctv-split --video-cache --limit. 라벨 zip 은 메모리에서 읽고 영상은 필요한 파일만 임시 폴더에 푼다. Training 은 VL 과 10분 이내 촬영 327장면을 빼 769장면(실제 라벨로 확인).
- 확인: py_compile, --mock 으로 sample2·cctv 실행, compare 경고·빠진 키 출력, --resume 점검 재실행.
- 확인하지 못한 것: 다각도 원천 영상은 아직 받지 않아, 영상은 1920×1080 검은 가짜 영상을 zip 에 넣어 점검했다. 실제 zip 안의 폴더 구조·분할 압축 여부는 받은 뒤 확인해야 한다. 실서버 미확인.

## 2026-12-22 PR #61 2차 리뷰 수정  (mock·가짜 서버 점검만, 실측 없음)
- 1(심각): 큐에서 mock 항목 뒤의 실제 항목이 mock 응답을 썼다(`core.call_vlm`을 바꾸고 되돌리지 않음). 실행마다 원본 또는 mock 을 다시 정하게 고쳤다. 실서버를 돌린 적이 없어 오염된 결과는 없다. 가짜 서버로 [mock, 실패 항목, 실제] 큐를 돌려 셋째 항목의 POST 5건·가짜 서버 응답·meta.mock=False 를 확인.
- 2: 중단 뒤 서버 없이 재개(skipped)하면 다음 재개가 새 폴더에서 처음부터 돌았다. run_dir 가 있으면 상태와 관계없이 이어 쓴다(폴더 1개 확인). 폴더를 만들 때 빈 calls.jsonl 도 만든다.
- 3: `--video-cache`가 원본 데이터 폴더(datasets/, --cctv-root) 안이면 거부한다.
- 그 밖: label_fps_note 를 미확정으로 고치고 데이터셋별 설명 분리, meta assumptions 에 clip 샘플링 방식(균등 아님) 기록, 큐 항목 하나의 예외·sys.exit 는 failed 로 남기고 다음 항목 계속.
- 확인: py_compile, unittest 83개, resume 점검 재실행.

## 2026-12-22 영상 고르기 스크립트 pick_videos.py  (가짜 영상 점검만, 실측 없음)
- 배경: 원천 영상이 커서 다른 컴퓨터에서 받아 필요한 장면만 옮긴다.
- 내용: 평가용(VL)은 받은 영상이 있는 장면 전부, 튜닝용(TL)은 VL 과 가까운 촬영을 뺀 뒤 유형별 N 장면을 장면 ID 의 sha1 순서로 고른다. 두 시점이 모두 있는 장면만. 원본은 읽기만 하고 --out 이 원본 안이면 거부. N 은 미정(--tuning-per-type 필수).
- 확인: 검은 가짜 영상 zip 으로 --dry-run, 복사, 원본 안 --out 거부, 고른 폴더로 러너 --mock(Training 4건, Validation 8건, 판정 실패 0).
- 확인하지 못한 것: 실제 AI Hub 원천 zip 구조, 분할 압축.

## 2026-12-22 근거 frame_id 의 fps 를 시점별로 판정 (--label-fps auto)  (라벨 읽기·mock 점검만, 실측 없음)
- 문제(E3 준비 세션이 발견, 재확인): frame_id 3개의 기준이 시점마다 30fps 와 15fps 로 섞여 있다. Sample2 `lo_e1281` c1 에 라벨 박스를 그려 보면 frame_id/30 은 빈 곳, frame_id/15 는 사람 위였다(눈으로 확인한 것은 이 한 건).
- 채택(사용자, 12/22): 근거 문장의 "프레임 범위"(범위 길이÷캡션 초가 약 30)에 frame_id 3개가 모두 들면 영상 fps, 모두 2배 해야 들면 절반. 둘 다·섞임·해당 없음·범위 없음은 그 시점을 제외하고 건수를 남긴다. 여유 폭은 두지 않는다. 명세에 없는 방법이며, 틀린 시각의 bbox 를 입력에 넣지 않으려는 것이다. 제공처 문서로 확인하지 못함.
- 시점 수(30 / 15 / 제외): 평가용(VL) 침입 146 / 0 / 58, 배회 46 / 12 / 14. 튜닝용(TL, 가까운 촬영 제외 뒤) 침입 784 / 1 / 317, 배회 291 / 76 / 69. 영상 fps 는 30 으로 놓고 센 값.
- 한계: 제외되는 시점이 치우쳐 있을 수 있다(원인 미확인). 지표의 분모가 라벨 전체보다 작다.
- 확인: py_compile, unittest, Sample2 6건 mock(c1 만 15, 제외 0), 고른 가짜 영상 폴더 mock. 공용 vlm/ 은 바꾸지 않았다.
