"""build_db.py —— 生成电商演示库 shop.db

跑法：
    uv run python build_db.py

关键设计：
1. random.seed(42) 固定随机种子 → 每次跑出来的数据完全一样
   这是评测能成立的前提：问题答案必须稳定，否则改一次数据，基线分数全废
2. 金额全部用「分」存整数 → 避免浮点误差（真实系统的标准做法）
3. 数据里埋了 4 条业务规律 → 后面造评测题时，答案才是有意义的
   规律A：华东区销售额占比最高（约 38%）
   规律B：11 月 / 6 月是大促月，订单量明显高于其他月
   规律C：服饰品类退货率最高
   规律D：退款实际处理时长 1-7 天，政策承诺 3-5 天
"""
import random
import sqlite3
from datetime import datetime,timedelta
from pathlib import Path

random.seed(42)

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shop.db"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE regions(
    region_code TEXT PRIMARY_KEY,
    region_name TEXT NOT NULL,
    cities      TEXT NOT NULL
)
"""