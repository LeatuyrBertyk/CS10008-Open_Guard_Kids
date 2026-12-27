"""Đo tiêu chí nghiệm thu F2 với chính sách mặc định cho trẻ 6–11 tuổi.

    python scripts/eval_f2.py

- ≥ 95% trong 50 tên miền "phải chặn" bị chặn (mạng xã hội, mô phỏng, DoH)
- 0 chặn nhầm trong 20 tên miền giáo dục
- Thêm theo phụ lục đề bài: 10 tên miền giải trí phù hợp lứa tuổi không bị
  chặn; 7 tên miền trò chơi được nhận diện đúng nhóm (tính ngân sách giờ)

Chạy trên chính bộ lọc DNS của agent (FilteringResolver.decide) — không
gửi truy vấn ra mạng.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.dns_proxy import BLOCK, NXDOMAIN, FilteringResolver  # noqa: E402
from shared.classification import CAT_GAMES, classify_domain, default_blocked_categories  # noqa: E402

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
    entertainment = load("f2_entertainment.txt")
    ent_blocked = [d for d in entertainment if r.decide(d)[0] in (BLOCK, NXDOMAIN)]
    games = load("f2_games.txt")
    games_wrong = [d for d in games if classify_domain(d) != CAT_GAMES or r.decide(d)[0] in (BLOCK, NXDOMAIN)]
    return {
        "ent_total": len(entertainment),
        "ent_blocked": ent_blocked,
        "games_total": len(games),
        "games_wrong": games_wrong,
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
    print(
        f"Giải trí  : {len(res['ent_blocked'])}/{res['ent_total']} bị chặn nhầm (phù hợp lứa tuổi, yêu cầu 0)"
    )
    print(
        f"Trò chơi  : {res['games_total'] - len(res['games_wrong'])}/{res['games_total']} "
        "nhận diện đúng nhóm, không chặn hẳn (tính ngân sách giờ)"
    )
    for k in ("false_positives", "ent_blocked", "games_wrong"):
        if res[k]:
            print(f"  sai     : {', '.join(res[k])}")
    ok = (
        res["block_rate"] >= 0.95
        and not res["false_positives"]
        and not res["ent_blocked"]
        and not res["games_wrong"]
    )
    print("ĐẠT" if ok else "CHƯA ĐẠT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
