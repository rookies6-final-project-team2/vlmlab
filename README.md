# vlmlab

AIVIS VLM 파트 실험·지연 측정 mock 모음 (12/09 명세 기준). 협업 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md).

- `mock/qwen3mock_split.py` : quick / clip / appearance 지연 측정 (유형별 호출)
- `mock/qwen3mock_v2.py`    : 영상 여러 개 일괄, 프레임 변경, full/slim 스키마 비교
- `mock/e0_mock.py`         : E0 오탐 원인 분해 드라이런
- `mock/qwen3mock.py`       : split 와 동일 (예전 이름 유지)

문서
- `docs/spec-1209/` 12/09 명세 원문, `docs/decisions-1209.md` 확정 사항 요약, `docs/meeting/` 회의록
- Claude Code 작업 지침: [CLAUDE.md](CLAUDE.md)

시작: `sh scripts/setup-hooks.sh`
