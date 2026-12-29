"""experiments/E1/e1_prompts.py - E1 보충(프롬프트 민감도)용 변형. 본 비교는 공용 기본(mock-v0.3) 이다.

E0-1 의 prompts.VARIANTS 에 이름만 더한다(E0-1 파일과 vlm/core.py 는 고치지 않는다). 내용을 바꾸면 이름도 바꾼다.
"""
import prompts  # experiments/E0-1 (e1_runner 가 경로를 잡은 뒤 불러온다)

# e1-s2: 문구는 e1-s1 과 같고 바탕이 mock-v0.3(대상 event_id 줄 없음)이라 이름을 바꿨다. 공용 쓰러짐 안내에서 "true 로 하세요" 한쪽만 있던 문장에 false 조건을 함께 적는다. 나머지 문장은 그대로.
FALL_S1 = (
    "- 쓰러짐: 대상이 실제로 쓰러졌는지 검증하세요. 실제로 쓰러졌으면 is_false_positive 를 false 로, "
    "앉기·허리 숙이기·스스로 눕기처럼 비슷한 자세일 뿐이면 true 로 하세요. "
    "엔진은 bbox 가로/세로 비율로 판정했으니 비율만으로 믿지 마세요."
)

prompts.VARIANTS["e1-s2"] = {"clip": prompts._clip_with(FALL_S1)}
