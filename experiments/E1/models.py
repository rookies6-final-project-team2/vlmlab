"""experiments/E1/models.py - E1 에서 비교하는 모델 분류(프로필). 러너는 모델마다 다른 것만 여기서 읽는다.

비교 대상은 12/09 명세 v0.9 8.3 (Qwen3-VL 4B, Qwen3.5 4B(사고 끔), Qwen2.5-VL, Gemma 4 '등').
크기는 2026-12-22 사용자 결정: Qwen2.5-VL 은 3B, Gemma 4 는 E2B (원본 정밀도로 5080 한 장에 올라가는 것).
'같은 GPU, 같은 입력'이므로 프롬프트·bbox 좌표 표기(0~1000 상대 좌표)·프레임·토큰 상한은 모델별로 바꾸지 않는다.

params_b 는 Hugging Face 저장소 정보(2026-12-22 확인)의 파라미터 수(십억)다. served 는 vLLM --served-model-name 으로 쓸 이름이다.
extra_body 는 요청 본문에 더하는 값이다(사고 끄기). checked=False 인 프로필은 팀 서버에서 띄워 본 적이 없다.
"""
from __future__ import annotations

NO_THINK = {"chat_template_kwargs": {"enable_thinking": False}}

PROFILES = {
    "qwen3-vl-4b": {
        "family": "qwen3-vl", "hf_id": "Qwen/Qwen3-VL-4B-Instruct", "revision": "ebb281ec70b05090aa6165b016eac8ec08e71b17", "served": "qwen3-vl-4b", "params_b": 4.44,
        "extra_body": {}, "checked": True, "note": "기준선. E4-1 에서 서버 동작 확인",
    },
    "qwen3.5-4b": {
        "family": "qwen3.5", "hf_id": "Qwen/Qwen3.5-4B", "revision": "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a", "serve_args": "--max-num-seqs 128", "served": "qwen3.5-4b", "params_b": 4.66,
        "extra_body": NO_THINK, "checked": False, "note": "명세: 사고 끈 상태. vLLM 지원·bbox 좌표 해석 미확인",
    },
    "qwen2.5-vl-3b": {
        "family": "qwen2.5-vl", "hf_id": "Qwen/Qwen2.5-VL-3B-Instruct", "revision": "66285546d2b821cf421d4f5eb2576359d3770cd3", "served": "qwen2.5-vl-3b", "params_b": 3.75,
        "extra_body": {}, "checked": False,
        "note": "7B(가중치 약 15.4GiB)는 16GB 에 안 들어갈 것으로 추정해 3B. "
                "Qwen2.5-VL 은 원래 픽셀 좌표를 쓰므로 0~1000 표기에서 불리할 수 있음(추정). 라이선스가 Qwen Research(상업 이용 제한)라 채택 후보로는 따로 확인 필요",
    },
    "gemma-4-e2b": {
        "family": "gemma4", "hf_id": "google/gemma-4-E2B-it", "revision": "4adf15748de9e1a0097b6274cee9c15836c41c37", "served": "gemma-4-e2b", "params_b": 5.12,
        "extra_body": NO_THINK, "checked": False,
        "note": "가중치 약 9.5GiB. E4B(약 14.9GiB)는 5080 16GB 에 BF16 으로 안 올라갈 것으로 추정해 뺌",
    },
}
