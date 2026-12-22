import sys, json, argparse
from pathlib import Path
ROOT = Path.home() / "vlmlab"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "experiments" / "E4"))
import e4_1_latency as e
from vlm import core as m
a = argparse.Namespace(clip_frames=8, ir=False, max_side=640, fps=2.0)
scenes = e.load_scene_dirs(str(ROOT / "scenes"), a)
cfg = {"base": sys.argv[1], "key": None, "model": "qwen3-vl-4b", "json_mode": True}
out = []
for rep in range(2):
    for sc in scenes:
        for stage, msg, mt in (("quick", sc["qm"], 120), ("clip", sc["cm"], 900)):
            r = m.call_vlm(cfg, msg, mt, 180)
            out.append({"rep": rep, "scene": sc["name"], "stage": stage, "text": r["text"], "completion_tokens": r["completion_tokens"], "total_ms": round(r["total_ms"], 1)})
            print(rep, sc["name"], stage, r["completion_tokens"], round(r["total_ms"]), flush=True)
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
