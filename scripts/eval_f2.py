"""Đo tiêu chí nghiệm thu F2 với chính sách mặc định cho trẻ 6–11 tuổi.

    python scripts/eval_f2.py

- ≥ 95% trong 50 tên miền "phải chặn" bị chặn
- 0 chặn nhầm trong 20 tên miền giáo dục

Chạy trên chính bộ lọc DNS của agent (FilteringResolver.decide) — không
gửi truy vấn ra mạng.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.dns_proxy import BLOCK, NXDOMAIN, FilteringResolver  # noqa: E402
from shared.classification import default_blocked_categories  # noqa: E402

DATA = ROOT / "docs" / "testdata"


def load(name: str) -> list:
    return [
        ln.strip()
        for ln in (DATA / name).read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.startswith("#")
    ]


def default_resolver() -> FilteringResolver:
    r = FilteringResolver(event_queue=None)
    r.update_policy([], [], blocked_categories=default_blocked_categories(9), safesearch=True)
    return r


def evaluate() -> dict:
    r = default_resolver()
    should_block = load("f2_should_block.txt")
    education = load("f2_education.txt")
    missed = [d for d in should_block if r.decide(d)[0] not in (BLOCK, NXDOMAIN)]
    false_pos = [d for d in education if r.decide(d)[0] in (BLOCK, NXDOMAIN)]
    return {
        "block_total": len(should_block),
        "blocked": len(should_block) - len(missed),
        "block_rate": (len(should_block) - len(missed)) / len(should_block),
        "missed": missed,
        "edu_total": len(education),
        "false_positives": false_pos,
    }


def main() -> int:
    res = evaluate()
    print(f"Phải chặn : {res['blocked']}/{res['block_total']} = {res['block_rate']:.0%} (yêu cầu ≥ 95%)")
    if res["missed"]:
        print(f"  lọt     : {', '.join(res['missed'])}")
    print(f"Giáo dục  : {len(res['false_positives'])}/{res['edu_total']} bị chặn nhầm (yêu cầu 0)")
    ok = res["block_rate"] >= 0.95 and not res["false_positives"]
    print("ĐẠT" if ok else "CHƯA ĐẠT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
