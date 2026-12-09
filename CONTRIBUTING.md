# 협업 규칙 (Final_Project 규칙을 개인 레포에 맞춰 적용)

팀 레포(Final_Project)의 협업 규칙 중 VLM 관련 부분을 이 레포에 그대로 적용한다.
기준 명세는 항상 12/09 명세이며, 문서와 코드가 다르면 12/09 명세가 맞다.

## 커밋 메시지

```
[type(scope)] 한 줄 요약
```

- `scope`는 이 레포 기본값이 `vlm`이다. 생략 가능(`[docs] ...`).
- `type`: `feat` `fix` `docs` `refactor` `test` `chore` `exp` `perf`
- 예: `[exp(vlm)] 사람 영역 크롭 판정 비교`, `[feat(vlm)] appearance 단계 추가`
- VLM 입출력(명세) 문서를 바꾸는 커밋은 구현 코드와 분리해 `[docs(interface)]`로 올린다.
- `exp`, `perf` 커밋은 본문에 **변경 전 / 변경 후 수치**가 필수다. 예:

  ```
  [exp(vlm)] clip 프레임 수 8 -> 6

  변경 전: clip 호출 p50 5041 ms, 출력 530 tok (n=10)
  변경 후: clip 호출 p50 4210 ms, 출력 498 tok (n=10)
  ```

  이 수치는 그대로 성능 테스트 결과서에 쓴다.
- `commit-msg` 훅이 위 형식과 `exp`/`perf`의 전후 수치를 검사한다 (아래 "훅 설치").

## 브랜치

- 실험 브랜치: `exp/<이슈번호>-<이름>` 예: `exp/31-vlm-person-crop`
- 실험은 **채택할 때만 main에 머지**한다.
- 채택하지 않은 실험은 결과(수치·결론)를 이슈에 남기고 브랜치를 정리한다.
- 그 밖: `feat/<이슈번호>-<이름>`, `fix/<이슈번호>-<이름>`, `docs/<이름>`

## PR

- `.github/pull_request_template.md`를 따른다.
- `exp`, `perf` PR에는 변경 전후 수치가 필수다.
- VLM 입출력을 바꾸는 PR은 사용하는 파트 담당자를 리뷰어로 넣고 팀장에게 공유한다.

## 릴리스

- v0.1.0 기능 동결 12/16, main 태그 12/19 점검 전 (팀 일정 기준).

## 훅 설치 (클론한 뒤 한 번)

```
sh scripts/setup-hooks.sh
```

`core.hooksPath`를 `.githooks`로 지정하고 `.gitmessage`를 커밋 템플릿으로 연결한다.
