"""experiments/E1/models.py - E1 에서 비교하는 모델 분류(프로필). 러너는 모델마다 다른 것만 여기서 읽는다.

비교 대상은 12/09 명세 v0.9 8.3 (Qwen3-VL 4B, Qwen3.5 4B(사고 끔), Qwen2.5-VL, Gemma 4 '등'). 목록과 크기는 아직 확정이 아니다.
'같은 GPU, 같은 입력'이므로 프롬프트·bbox 좌표 표기(0~1000 상대 좌표)·프레임·토큰 상한은 모델별로 바꾸지 않는다.

params_b 는 Hugging Face 저장소 정보(2026-12-22 확인)의 파라미터 수(십억)다. served 는 vLLM --served-model-name 으로 쓸 이름이다.
extra_body 는 요청 본문에 더하는 값이다(사고 끄기). checked=False 인 프로필은 팀 서버에서 띄워 본 적이 없다.
"""
from __future__ import annotations

NO_THINK = {"chat_template_kwargs": {"enable_thinking": False}}

PROFILES = {
    "qwen3-vl-4b": {
        "family": "qwen3-vl", "hf_id": "Qwen/Qwen3-VL-4B-Instruct", "served": "qwen3-vl-4b", "params_b": 4.44,
        "extra_body": {}, "checked": True, "note": "기준선. E4-1 에서 서버 동작 확인",
    },
    "qwen3.5-4b": {
        "family": "qwen3.5", "hf_id": "Qwen/Qwen3.5-4B", "served": "qwen3.5-4b", "params_b": 4.66,
        "extra_body": NO_THINK, "checked": False, "note": "명세: 사고 끈 상태. vLLM 지원·bbox 좌표 해석 미확인",
    },
    "qwen2.5-vl-3b": {
        "family": "qwen2.5-vl", "hf_id": "Qwen/Qwen2.5-VL-3B-Instruct", "served": "qwen2.5-vl-3b", "params_b": 3.75,
        "extra_body": {}, "checked": False,
        "note": "명세는 크기를 정하지 않음. 7B(8.29B)는 BF16 으로 16GB 에 안 들어갈 것으로 추정. "
                "Qwen2.5-VL 은 원래 픽셀 좌표를 쓰므로 0~1000 표기에서 불리할 수 있음(추정). 라이선스 확인 필요",
    },
    "gemma-4-e4b": {
        "family": "gemma4", "hf_id": "google/gemma-4-E4B-it", "served": "gemma-4-e4b", "params_b": 8.00,
        "extra_body": NO_THINK, "checked": False,
        "note": "파라미터 약 8.0B: BF16 가중치만 약 16GB 라 5080 16GB 에 안 들어갈 것으로 추정. 크기·정밀도를 팀과 정해야 함",
    },
}
