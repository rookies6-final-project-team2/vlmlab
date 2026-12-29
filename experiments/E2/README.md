# E2: 입력 형태

상태: 설계와 러너 준비. **실측 없음**(mock 배관 점검만). 설계와 결정할 것은 [DESIGN.md](DESIGN.md).

## 파일
- `e2_runner.py`: [E0-1 러너](../E0-1/e0_1_runner.py)를 불러 조건(형태 x 뽑기)마다 run 폴더 하나. 비교(`--compare`)도 여기.
- `e2_inputs.py`: 형태별 이미지(그리기·자르기)와 프롬프트 문장.

데이터·판정 시각·집계·`--resume` 은 E0-1 러너의 것을 그대로 쓴다. 데이터 인자도 같다([E0-1 README](../E0-1/README.md)).

## 실행
아래 값(`--max-side`, `--crop-margin`, `--box-color` 등)은 **배관 점검용이며 정한 값이 아니다.** 기본값이 없어 매번 준다.

```powershell
python experiments/E2/e2_runner.py --mock --run-id e2-mock01 --dataset caucafall --split tune --cauca-root "D:/vlmlab_data/caucafall/extracted/Dataset CAUCAFall/CAUCAFall" --limit 1 --forms orig,overlay,crop,both --sampling count:4,interval:2 --fps 1 --window-sec 3 --max-side 640 --notation T1 --image-limit 16 --crop-margin 0.2 --crop-mode union --crop-text none --box-color 255,0,0 --box-width 3
```

```powershell
python experiments/E2/e2_runner.py --compare <기준 run 폴더> <run 폴더> --run-id e2-cmp01
```

실서버는 `--mock` 을 빼고 `--base`, `--model`, `--model-revision`, `--gpu`, `--precision`, `--serving-image`, `--serving-note` 를 준다. 서버 GPU 는 5080 만 지정하고 `--image-limit` 는 서버의 `--limit-mm-per-prompt` 이미지 값과 같게 둔다(`both` 는 시각 수의 2배).

## 결과 폴더
`results/<날짜_시각>_<run-id>-<형태>-<뽑기>/`: E0-1 의 `meta.json`(+`e2_condition`), `calls.jsonl`, `summary.csv`, `summary.txt`, `run_args.json` 과 `inputs.jsonl`(보낸 글, 이미지 크기, 크롭 크기, bbox 없는 프레임 수. 이미지는 저장하지 않는다). 기존 폴더는 수정하지 않는다.
