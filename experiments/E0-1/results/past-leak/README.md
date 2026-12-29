# 정답 누출 결과 (clip 수치 사용 금지)

이 폴더의 run 22개(clip 호출 1000건, 2026-12-23~12-28)는 clip 프롬프트에 `event_id`(데이터셋 ID)가 들어갔다. ID 에 정답이 드러난다(`TEAM:normal_…`, `CAUCAFall:…:Fall backwards`, `MEVA:…:switch:…`).

- **clip 판정 수치와 거기서 나온 최종 판정(오탐 제거·미탐)은 쓰지 않는다.**
- 즉시 판정(quick) 프롬프트에는 ID 가 없었다.
- 내용은 고치지 않고 옮기기만 했다. 원래 자리는 `results/<같은 이름>` 이다.
- 판별: 각 `meta.json` 의 `git_rev` 시점 `vlm/core.py` 에 "대상 event_id" 줄이 있고 clip 호출이 있는 run. PR #91(mock-v0.3)에서 고쳤다.
- `results/2026-12-28_14*_e0-1-cmp-*` 4개는 clip 호출이 없어 옮기지 않았지만, 이 폴더의 결과를 비교한 것이라 같은 이유로 인용하지 않는다.
