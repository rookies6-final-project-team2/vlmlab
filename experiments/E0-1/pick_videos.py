"""experiments/E0-1/pick_videos.py - 다각도 CCTV 데이터에서 E0-1 에 쓸 영상만 골라 새 폴더에 모은다.

영상을 받은 컴퓨터에서 실행한다(표준 라이브러리만 씀, 레포를 클론해 두면 됨).
  python experiments/E0-1/pick_videos.py --src "<...>/2.데이터(NIA)" --out D:/e01_pick --tuning-per-type 30 --dry-run
  python experiments/E0-1/pick_videos.py --src "<...>/2.데이터(NIA)" --out D:/e01_pick --tuning-per-type 30
--out 폴더를 그대로 옮긴 뒤 러너에 --cctv-root 로 준다. 원본(--src)은 읽기만 한다.

고르는 방법:
  평가용(Validation): 받은 영상이 있는 장면 전부.
  튜닝용(Training): 평가용과 가까운 촬영을 뺀 뒤(cctv_loader 와 같은 규칙) 유형별로 N 장면.
                    장면 ID 의 sha1 순서로 뽑아 다시 돌려도 같은 장면이 나온다.
  장면은 두 시점(c1, c2) 영상이 모두 있어야 고른다. 영상은 다시 인코딩하지 않고 그대로 복사한다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cctv_loader  # noqa: E402

SPLITS = ("Validation", "Training")


def inside(path, folder) -> bool:
    p, f = (os.path.normcase(os.path.realpath(x)) for x in (path, folder))
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


def size_of(videos, name) -> int:
    if name in videos.loose:
        return videos.loose[name].stat().st_size
    zp, member = videos.zipped[name]
    with zipfile.ZipFile(zp) as z:
        return z.getinfo(member).file_size


def choose(src, split, per_type):
    """(고른 [(유형, 장면 ID, [파일 이름])], 유형별 (고를 수 있는 수, 고른 수), Videos)."""
    labels = cctv_loader.read_labels(src, split)
    if not labels:
        raise SystemExit(f"라벨 zip 이 없습니다: {Path(src) / split / '02.라벨링데이터'}")
    near = (cctv_loader.near_evaluation(labels, cctv_loader.read_labels(src, "Validation"))
            if split == "Training" else set())
    videos = cctv_loader.Videos(src, split, None)
    avail = defaultdict(list)
    for etype, sid, label in labels:
        names = [v["filename"] for v in label["videos"]]
        if sid not in near and names and all(videos.has(n) for n in names):
            avail[etype].append((etype, sid, names))
    picked, counts = [], {}
    for etype in sorted({x[0] for x in labels}):
        rows = sorted(avail[etype], key=lambda x: hashlib.sha1(x[1].encode()).hexdigest())
        take = rows if per_type is None else rows[:per_type]
        picked += take
        counts[etype] = (len(rows), len(take))
    return picked, counts, videos


def copy_one(videos, name, dst: Path):
    size = size_of(videos, name)
    if dst.exists() and dst.stat().st_size == size:
        return
    tmp = dst.with_suffix(".part")
    if name in videos.loose:
        shutil.copyfile(videos.loose[name], tmp)
    else:
        zp, member = videos.zipped[name]
        with zipfile.ZipFile(zp) as z, z.open(member) as f, open(tmp, "wb") as out:
            shutil.copyfileobj(f, out, 1 << 20)
    tmp.replace(dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="'2.데이터(NIA)' 폴더(읽기만 함)")
    ap.add_argument("--out", required=True, help="고른 영상을 모을 새 폴더(--src 밖)")
    ap.add_argument("--tuning-per-type", type=int, required=True, help="튜닝용: 유형별 장면 수(명세에 없는 값, 직접 정함)")
    ap.add_argument("--eval-per-type", type=int, default=None, help="평가용: 유형별 장면 수(기본 전부)")
    ap.add_argument("--dry-run", action="store_true", help="복사하지 않고 장면 수와 용량만 본다")
    a = ap.parse_args()
    if a.tuning_per_type < 1 or (a.eval_per_type is not None and a.eval_per_type < 1):
        raise SystemExit("장면 수는 1 이상이어야 합니다")
    src, out = Path(a.src), Path(a.out)
    if inside(out, src) or inside(out, ROOT / "datasets"):
        raise SystemExit(f"--out 은 원본 데이터 폴더 안에 둘 수 없습니다: {out}")

    plan, total, record = [], 0, {"tuning_per_type": a.tuning_per_type, "eval_per_type": a.eval_per_type}
    for split in SPLITS:
        picked, counts, videos = choose(src, split, a.eval_per_type if split == "Validation" else a.tuning_per_type)
        names = [n for _, _, ns in picked for n in ns]
        size = sum(size_of(videos, n) for n in names)
        total += size
        print(f"{split}: 영상 {len(names)}개, {size / 1e9:.1f} GB")
        for etype, (have, took) in counts.items():
            print(f"  {etype}: 고를 수 있는 장면 {have} 중 {took}" + ("  <- 받은 영상이 없음" if not have else ""))
        record[split] = [{"type": t, "scene": s, "files": ns} for t, s, ns in picked]
        plan.append((split, names, videos))
    print(f"합계 {total / 1e9:.1f} GB")
    if a.dry_run:
        return
    out.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(out).free
    if free < total:
        raise SystemExit(f"--out 드라이브 여유 {free / 1e9:.1f} GB 가 필요한 {total / 1e9:.1f} GB 보다 적습니다")
    for split, names, videos in plan:
        labels = out / split / "02.라벨링데이터"
        labels.mkdir(parents=True, exist_ok=True)
        for zp in cctv_loader.label_zips(src, split):
            shutil.copyfile(zp, labels / zp.name)
        dst = out / split / "01.원천데이터"
        dst.mkdir(parents=True, exist_ok=True)
        for i, name in enumerate(names, 1):
            copy_one(videos, name, dst / Path(name).name)
            print(f"\r{split} {i}/{len(names)}", end="", flush=True)
        print()
    (out / "picked.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"끝: {out}")


if __name__ == "__main__":
    main()
