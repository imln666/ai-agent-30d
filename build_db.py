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
from datetime import datetime, timedelta
from pathlib import Path

random.seed(42)

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shop.db"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE regions (
    region_code TEXT PRIMARY KEY,
    region_name TEXT NOT NULL,
    cities      TEXT NOT NULL
);

CREATE TABLE categories (
    category_code TEXT PRIMARY KEY,
    category_name TEXT NOT NULL
);

CREATE TABLE products (
    product_code  TEXT PRIMARY KEY,
    product_name  TEXT NOT NULL,
    category_code TEXT NOT NULL REFERENCES categories(category_code),
    price_cents   INTEGER NOT NULL
);

CREATE TABLE users (
    user_id        INTEGER PRIMARY KEY,
    user_name      TEXT NOT NULL,
    region_code    TEXT NOT NULL REFERENCES regions(region_code),
    member_level   TEXT NOT NULL,
    registered_at  TEXT NOT NULL
);

CREATE TABLE orders (
    order_id           INTEGER PRIMARY KEY,
    user_id            INTEGER NOT NULL REFERENCES users(user_id),
    region_code        TEXT NOT NULL REFERENCES regions(region_code),
    status             TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    total_amount_cents INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE order_items (
    item_id          INTEGER PRIMARY KEY,
    order_id         INTEGER NOT NULL REFERENCES orders(order_id),
    product_code     TEXT NOT NULL REFERENCES products(product_code),
    quantity         INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL
);

CREATE TABLE refunds (
    refund_id      INTEGER PRIMARY KEY,
    order_id       INTEGER NOT NULL REFERENCES orders(order_id),
    reason         TEXT NOT NULL,
    amount_cents   INTEGER NOT NULL,
    requested_at   TEXT NOT NULL,
    processed_at   TEXT NOT NULL,
    processed_days INTEGER NOT NULL
);

CREATE TABLE coupons (
    coupon_id       INTEGER PRIMARY KEY,
    coupon_type     TEXT NOT NULL,
    discount_cents  INTEGER NOT NULL,
    min_amount_cents INTEGER NOT NULL,
    issued_at       TEXT NOT NULL,
    used            INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_orders_created  ON orders(created_at);
CREATE INDEX idx_orders_region   ON orders(region_code);
CREATE INDEX idx_items_order     ON order_items(order_id);
CREATE INDEX idx_refunds_order   ON refunds(order_id);
"""

REGIONS = [
    ("R01", "华东", "上海,杭州,南京,苏州", 0.38),
    ("R02", "华北", "北京,天津,石家庄", 0.27),
    ("R03", "华南", "广州,深圳,东莞", 0.23),
    ("R04", "西南", "成都,重庆,昆明", 0.12),
]

CATEGORIES = [
    ("C01", "数码", 800, 6000, 0.30),
    ("C02", "家电", 500, 5000, 0.25),
    ("C03", "服饰", 80, 800, 0.35),
    ("C04", "食品", 20, 300, 0.10),
]

PRODUCT_NAMES = {
    "数码": ["蓝牙耳机", "机械键盘", "移动电源", "智能手表", "平板电脑", "无线鼠标", "摄像头", "音箱"],
    "家电": ["空气炸锅", "扫地机器人", "电饭煲", "加湿器", "电风扇", "净水器", "微波炉", "挂烫机"],
    "服饰": ["纯棉T恤", "牛仔裤", "冲锋衣", "运动鞋", "针织衫", "羽绒服", "休闲裤", "棒球帽"],
    "食品": ["坚果礼盒", "咖啡豆", "蜂蜜", "饼干", "茶叶", "牛肉干", "巧克力", "果干"],
}

MEMBER_LEVELS = [("普通", 0.50), ("银卡", 0.30), ("金卡", 0.15), ("钻石", 0.05)]

REFUND_REASONS = ["质量问题", "尺码不符", "七天无理由", "物流破损", "发错货"]

REASON_POOL = {
    "C01": (["质量问题", "七天无理由", "物流破损", "发错货"], [25, 50, 15, 10]),
    "C02": (["质量问题", "七天无理由", "物流破损", "发错货"], [30, 45, 15, 10]),
    "C03": (["尺码不符", "七天无理由", "质量问题", "物流破损", "发错货"], [40, 35, 10, 8, 7]),
    "C04": (["质量问题", "物流破损", "发错货"], [50, 35, 15]),
}

MONTH_WEIGHT = {
    "2025-11": 2.4, "2026-06": 2.0, "2026-11": 2.4,
    "2025-12": 1.4, "2026-01": 1.2,
}

START = datetime(2025, 10, 1)
END = datetime(2026, 12, 20)


def weighted_choice(items):
    names = [i[0] for i in items]
    weights = [i[-1] for i in items]
    return random.choices(names, weights=weights, k=1)[0]


def random_datetime() -> datetime:
    months = []
    cur = START.replace(day=1)
    while cur <= END:
        key = cur.strftime("%Y-%m")
        months.extend([cur] * int(MONTH_WEIGHT.get(key, 1.0) * 10))
        cur = (cur + timedelta(days=32)).replace(day=1)
    while True:
        base = random.choice(months)
        day = random.randint(1, 28)
        candidate = base.replace(day=day) + timedelta(
            hours=random.randint(9, 22), minutes=random.randint(0, 59)
        )
        if START <= candidate <= END:
            return candidate


def build() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)

    conn.executemany(
        "INSERT INTO regions(region_code, region_name, cities) VALUES (?,?,?)",
        [(r[0], r[1], r[2]) for r in REGIONS],
    )
    conn.executemany(
        "INSERT INTO categories(category_code, category_name) VALUES (?,?)",
        [(c[0], c[1]) for c in CATEGORIES],
    )

    products = []
    idx = 1
    for code, name, lo, hi, _ in CATEGORIES:
        for pname in PRODUCT_NAMES[name]:
            for suffix in ("", " Pro", " Lite"):
                products.append(
                    (f"P{idx:04d}", f"{pname}{suffix}", code, random.randint(lo, hi) * 100)
                )
                idx += 1
    conn.executemany(
        "INSERT INTO products(product_code, product_name, category_code, price_cents) VALUES (?,?,?,?)",
        products,
    )

    users = []
    for uid in range(1, 801):
        region = weighted_choice([(r[0], r[3]) for r in REGIONS])
        level = weighted_choice(MEMBER_LEVELS)
        reg = START - timedelta(days=random.randint(0, 400))
        users.append((uid, f"用户{uid:03d}", region, level, reg.isoformat(timespec="seconds")))
    conn.executemany(
        "INSERT INTO users(user_id, user_name, region_code, member_level, registered_at) VALUES (?,?,?,?,?)",
        users,
    )

    by_category = {}
    for p in products:
        by_category.setdefault(p[2], []).append(p)

    orders, items = [], []
    item_id = 1
    for oid in range(1, 3001):
        uid = random.randint(1, 800)
        region = users[uid - 1][2]
        created = random_datetime()
        status = random.choices(
            ["completed", "shipped", "paid", "refunded", "cancelled"],
            weights=[75, 10, 8, 5, 2], k=1,
        )[0]

        total = 0
        cat = weighted_choice([(c[0], c[4]) for c in CATEGORIES])
        for _ in range(random.randint(1, 3)):
            prod = random.choice(by_category[cat])
            qty = random.randint(1, 2)
            price = prod[3]
            items.append((item_id, oid, prod[0], qty, price))
            total += price * qty
            item_id += 1

        orders.append((oid, uid, region, status, created.isoformat(timespec="seconds"), total))

    conn.executemany(
        "INSERT INTO orders(order_id, user_id, region_code, status, created_at, total_amount_cents) VALUES (?,?,?,?,?,?)",
        orders,
    )
    conn.executemany(
        "INSERT INTO order_items(item_id, order_id, product_code, quantity, unit_price_cents) VALUES (?,?,?,?,?)",
        items,
    )

    refundable = [o for o in orders if o[3] in ("completed", "refunded")]

    order_to_product = {}
    for it in items:
        order_to_product.setdefault(it[1], it[2])
    product_category = {p[0]: p[2] for p in products}

    by_cat: dict[str, list] = {}
    for o in refundable:
        by_cat.setdefault(product_category[order_to_product[o[0]]], []).append(o)

    refund_target = {"C01": 45, "C02": 45, "C03": 130, "C04": 15}
    refund_orders = []
    for cat_code, n in refund_target.items():
        refund_orders.extend(random.sample(by_cat[cat_code], n))

    refund_rows = []
    for rid, order in enumerate(refund_orders, start=1):
        cat_code = product_category[order_to_product[order[0]]]
        pool, weights_ = REASON_POOL[cat_code]
        reason = random.choices(pool, weights=weights_, k=1)[0]

        created = datetime.fromisoformat(order[4])
        days = random.choices([1, 2, 3, 4, 5, 6, 7], weights=[8, 15, 25, 22, 15, 10, 5], k=1)[0]
        if random.random() < 0.06:
            days = random.randint(8, 14)
        refund_rows.append(
            (
                rid, order[0], reason,
                order[5] - random.randint(0, order[5] // 5),
                (created + timedelta(days=random.randint(0, 2))).isoformat(timespec="seconds"),
                (created + timedelta(days=days)).isoformat(timespec="seconds"),
                days,
            )
        )
    conn.executemany(
        "INSERT INTO refunds(refund_id, order_id, reason, amount_cents, requested_at, processed_at, processed_days) VALUES (?,?,?,?,?,?,?)",
        refund_rows,
    )

    conn.executemany(
        "UPDATE orders SET status = 'refunded' WHERE order_id = ?",
        [(r[1],) for r in refund_rows],
    )
    conn.execute(
        """
        UPDATE orders
        SET status = 'completed'
        WHERE status = 'refunded'
          AND order_id NOT IN (SELECT order_id FROM refunds)
        """
    )
    coupon_rows = []
    for cid in range(1, 201):
        ctype = random.choices(["满减", "折扣", "无门槛"], weights=[60, 25, 15], k=1)[0]
        if ctype == "满减":
            disc, minimum = 5000, random.choice([20000, 30000, 50000])
        elif ctype == "折扣":
            disc, minimum = random.randint(1000, 3000), 10000
        else:
            disc, minimum = random.randint(500, 2000), 0
        issued = START + timedelta(days=random.randint(0, 400))
        coupon_rows.append((cid, ctype, disc, minimum, issued.isoformat(timespec="seconds"), random.choice([0, 0, 1])))
    conn.executemany(
        "INSERT INTO coupons(coupon_id, coupon_type, discount_cents, min_amount_cents, issued_at, used) VALUES (?,?,?,?,?,?)",
        coupon_rows,
    )

    conn.commit()
    report(conn)
    conn.close()


def report(conn: sqlite3.Connection) -> None:
    print(f"✓ 生成 {DB_PATH}  ({DB_PATH.stat().st_size / 1024:.0f} KB)\n")

    print("表行数：")
    for t in ("regions", "categories", "products", "users", "orders", "order_items", "refunds", "coupons"):
        n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t:12s} {n:6d}")

    print("\n规律校验 1 · 各大区销售额占比（应 华东≈38% 最高）：")
    rows = conn.execute("""
        SELECT r.region_name,
               SUM(o.total_amount_cents)/100.0 AS amount,
               ROUND(100.0*SUM(o.total_amount_cents)/(SELECT SUM(total_amount_cents) FROM orders), 1) AS pct
        FROM orders o JOIN regions r ON r.region_code = o.region_code
        WHERE o.status != 'cancelled'
        GROUP BY r.region_name ORDER BY amount DESC
    """).fetchall()
    for name, amount, pct in rows:
        print(f"  {name}  {amount/10000:8.1f} 万元  {pct:5.1f}%")

    print("\n规律校验 2 · 每月订单量（11 月/6 月应明显凸起）：")
    rows = conn.execute("""
        SELECT substr(created_at,1,7) AS ym, COUNT(*) c
        FROM orders GROUP BY ym ORDER BY ym
    """).fetchall()
    for ym, c in rows:
        bar = "█" * (c // 8)
        print(f"  {ym}  {c:4d}  {bar}")

    print("\n规律校验 3 · 各品类退货率（服饰应最高）：")
    rows = conn.execute("""
        SELECT c.category_name,
               COUNT(DISTINCT f.order_id) AS refunded,
               COUNT(DISTINCT o.order_id) AS total
        FROM orders o
        JOIN order_items oi ON oi.order_id = o.order_id
        JOIN products p     ON p.product_code = oi.product_code
        JOIN categories c   ON c.category_code = p.category_code
        LEFT JOIN refunds f ON f.order_id = o.order_id
        WHERE o.status IN ('completed','refunded')
        GROUP BY c.category_name
    """).fetchall()
    for name, rf, tot in rows:
        print(f"  {name}  {rf}/{tot}  {100.0*rf/tot:5.1f}%")

    print("\n规律校验 4 · 退款处理时长 vs 政策承诺（3-5 个工作日）：")
    avg, mn, mx = conn.execute(
        "SELECT ROUND(AVG(processed_days),1), MIN(processed_days), MAX(processed_days) FROM refunds"
    ).fetchone()
    over = conn.execute("SELECT COUNT(*) FROM refunds WHERE processed_days > 5").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM refunds").fetchone()[0]
    print(f"  平均 {avg} 天，范围 {mn}-{mx} 天")
    print(f"  超出 5 天的有 {over} 条，占 {100.0*over/total:.1f}%  ← 混合类问题的金矿")

    print("\n抽查 3 条订单（金额单位：分）：")
    for row in conn.execute("""
        SELECT o.order_id, r.region_name, o.status, o.created_at,
               o.total_amount_cents, ROUND(o.total_amount_cents/100.0, 2)
        FROM orders o JOIN regions r ON r.region_code = o.region_code
        ORDER BY o.order_id LIMIT 3
    """):
        print(f"  #{row[0]:4d} {row[1]} {row[2]:9s} {row[3][:10]}  {row[4]} 分 = {row[5]} 元")


if __name__ == "__main__":
    build()
