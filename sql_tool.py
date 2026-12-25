"""sql_tool.py ---自然语言 -> SQL -> 执行 -> 结果

跑法：
    uv run python sql_tool.py 上季度华东区销售额是多少
    uv run python sql_tool.py --sql "SELECT COUNT(*) FROM orders"   # 直接跑 SQL，跳过模型

设计要点：
1. schema 从库里动态读，不硬编码 —— 以后换库不用改代码
2. 只读连接（mode=ro）在物理层挡住写操作，正则挡不住的它也能挡
3. SELECT 之外一律拒绝，且强制加 LIMIT，防止一条 SQL 拖死服务
"""
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from common import BASE_DIR, DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL

DB_PATH = BASE_DIR / "shop.db"
MAX_ROWS = 200
KNOWN_TABLES = {
    "regions", "categories", "products", "users",
    "orders", "order_items", "refunds", "coupons",
}

SQL_SYSTEM_PROMPT = """你是 SQLite 查询专家。根据数据库结构，把用户问题翻译成一条 SQLite SELECT 语句。

【业务口径】
1. 所有 *_cents 字段单位是「分」。展示金额必须除以 100.0，ROUND 到 2 位小数。
2. created_at / requested_at / processed_at 是 ISO 文本，形如 '2026-11-08T14:23:11'。
   取年月用 substr(created_at,1,7)，取日期用 substr(created_at,1,10)。
3. orders.status 取值：completed(已完成) / shipped(已发货) / paid(已付款) / refunded(已退款) / cancelled(已取消)。
   统计销售额时必须排除 cancelled。
4. {time_hint}
5. 一个订单含多条 order_items。统计「销售额」用 orders.total_amount_cents（每单一行，不会重复）；
   统计「销量」用 SUM(order_items.quantity)。两者不要混在一张表里直接 SUM，会重复计算。
6. JOIN order_items 后，orders 的每一行会被复制成 N 行（N = 该单明细条数），平均放大 2 倍。
   此时任何对 orders 的 COUNT/SUM 都必须先按 order_id 去重，否则结果放大 N 倍。
   错误：SUM(CASE WHEN o.status='refunded' THEN 1 ELSE 0 END)          -- 放大 2 倍，且排名仍正确，极难发现
   正确：COUNT(DISTINCT CASE WHEN o.status='refunded' THEN o.order_id END)
   或：先在子查询里按 orders 聚合完，再 JOIN order_items。
   
【名称约束 —— 最容易出错，必须逐字遵守】
1. 只能使用上面 DDL 中出现过的表名和字段名。一个字都不能改、不能缩写、不能替换成同义词。
2. 本库没有 customers 表。客户信息 = users 表，客户ID = users.user_id。
3. 本库订单金额字段是 total_amount_cents。没有 total_cents / amount / total / price 这些写法。
4. 地区字段存的是编码（如 'R01'），中文名在 regions.region_name。
   要按「华东」筛选，必须 JOIN regions ON regions.region_code = orders.region_code。
5. 常见错误对照（左边是错的，右边才对）：
   customers            -> users
   customers.id         -> users.user_id
   orders.customer_id   -> orders.user_id
   orders.total_cents   -> orders.total_amount_cents
   users.region         -> users.region_code
   orders.region        -> orders.region_code
   
【输出要求】
只输出一条 SQL 语句本身：不要解释、不要 markdown 代码块、不要结尾分号。
列别名用中文，不加引号。"""

def time_hint(today: datetime) -> str:
    """动态算本季度/上季度。写死「2026 Q3」这种字符串，明年就全错。"""
    y, m = today.year, today.month
    q = (m - 1)  // 3 + 1
    start_m = (q - 1) * 3 + 1
    cur = f"{y} Q{q} ({start_m} - {start_m + 2} 月)"

    if q == 1:
        prev = f"{y - 1} Q4 (10-12 月)"
    else:
        prev = f"{y} Q{q - 1} ({start_m - 3}-{start_m - 1} 月)"

    return f"今天是 {today:%Y-%m-%d}。本季度是{cur}, 上季度是{prev}"

def get_schema(db_path: Path = DB_PATH) -> str:
    """从 sqlite_master 读出所有表的建表语句，并附上行数。

        行数是给模型的额外信号：看到 orders 只有 3000 行，它不会写「分页优化」；
        看到 users 800 行，它知道 JOIN 不会炸。
    """
    conn = sqlite3.connect(db_path)
    try:
        tables = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlit_%' ORDER BY name"
        ).fetchall()
        parts = []
        for name, ddl in tables:
            count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            parts.append(f"-- 表 {name} ({count} 行) \n {ddl.strip()};")
        parts = []
        return "\n\n".join(parts)
    finally:
        conn.close()

def generate_sql(question: str, schema: str, error: str | None = None) -> str:
    if not DEEPSEEK_API_KEY:
        raise SystemExit("未配置DEEPSEEK_API_KEY，无法生成SQL.可用--sql直接执行手写sql调试")
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
    user_content = f"【数据库结构】\n{schema}\n\n【问题】\n{question}"
    if error:
        user_content +=(
            f"\n\n【上一次生成的 SQL 执行失败】\n{error}\n\n"
            "请检查是不是用了不存在的表名或字段名。本库只有上面列出的表和字段，"
            "严格按 DDL 逐字书写。重新输出一条完整的 SQL。"
        )
    resp = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages = [
            { "role": "system", "content": SQL_SYSTEM_PROMPT.format(
                time_hint=time_hint(datetime.now()))},
            {"role": "user", "content": f" 【数据结构】 \n{schema}\n\n【问题】\n{question}"}
        ],
        temperature = 0,
        max_tokens=600
    )
    return resp.choices[0].message.content


def clean_sql(raw: str) -> str:
    """把模型输出洗干净，只留一条 SQL。

        模型再听话也会偶尔加 ```sql 包裹、加「这是查询语句：」、加分号，
        这三类脏输入必须在这里统一处理掉，否则 execute 直接报语法错。
    """
    s = raw.strip()
    fenced = re.search(r"```(?:sql)?\s*(.+?)```", s, re.S | re.I)
    if fenced:
        s = fenced.group(1)

    head = re.search(r"\b(SELECT|WITH)\b", s, re.I)
    if head:
        s = s[head.start():]
    s = s.split(";")[0]
    return s.strip()

def check_tables(sql: str) ->None:
    cte_names = {m.lower for m in re.findall(r"(\w+)\s+AS\s*\(", sql, re.I)}
    allowed = KNOWN_TABLES | cte_names

    referenced = {
        m.lower()
        for m in re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_]\w*)", sql, re.I)
    }
    unknown = sorted(referenced - allowed)
    if unknown:
        raise ValueError(
            f"SQL 引用了不存在的表：{unknown}。本库可用表：{', '.join(sorted(KNOWN_TABLES))}"
        )


def execute_sql(sql: str, db_path: Path = DB_PATH) -> tuple[list[str],
list[tuple]]:
    """执行只读查询。三道闸：首词校验、强制 LIMIT、只读连接。"""
    stripped = sql.strip()
    if not stripped:
        raise ValueError("SQL 为空")
    head = stripped.split(None, 1)[0].upper()
    if head not in ("SELECT", "WITH"):
        raise ValueError(f"只允许 SELECT / WITH, 收到「{head}」。写操作一律拒绝。")
    check_tables(stripped)
    if not re.search(r"\blimit\b", stripped, re.I):
        sql = f"{stripped} LIMIT {MAX_ROWS}"
    #`.as_posix()` 把 Windows 的反斜杠转成正斜杠。URI 里 `C:\a\b` 会被解析错，`C:/a/b` 才对。
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        cur = conn.execute(sql)
        columns = [d[0] for d in (cur.description or [])]
        rows = cur.fetchall()
        return columns, rows
    finally:
        conn.close()

def _width(text: str) -> int:
    """算显示宽度：中日韩全角字符占 2 列，其余占 1 列。不处理会让表格歪掉。"""
    #`east_asian_width` 返回 `W`（Wide，如中文）或 `F`（Fullwidth，如全角标点）时算 2 宽，其余算 1。
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))

def print_table(columns: list[str], rows:list[tuple], limit:int = 20) -> None:
    if not columns:
        print("(查询无返回列)")
        return
    shown = rows[:limit]
    widths = [_width(c) for c in columns]
    for row in shown:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], _width(cell))

    def fmt(cells):
        return " | ".join(
            str(c) + " " * (widths[i] - _width(c)) for i, c in enumerate(cells)
        )

    print(fmt(columns))
    print("-+-".join("-" * w for w in widths))
    for row in shown:
        print(fmt(row))
    if len(rows) > limit:
        print(f"...共{len(rows)}行， 只显示前{limit}行")

def ask(question: str, max_retries: int = 1) -> dict:
    """生成 → 执行 → 失败则把错误喂回去重写，最多重试 max_retries 次。"""
    schema = get_schema()
    last_error: str | None = None
    last_sql = ""
    for attempt in range(1, max_retries + 2):
        raw = generate_sql(question, schema, error=last_error)
        sql = clean_sql(raw)
        last_sql = sql
        try:
            columns, rows  = execute_sql(sql)
            return {"question": question, "sql": sql, "columns": columns, "rows":
                rows, "attempt": attempt}
        except (ValueError, sqlite3.Error) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt <= max_retries:
                print(f"⚠️  第 {attempt} 次生成的 SQL 执行失败：{last_error}")
                print("   正在把错误信息喂回模型重写…\n")
    raise RuntimeError(
        f"重试 {max_retries} 次仍失败。\n最后错误：{last_error}\n最后 SQL：{last_sql}"
    )

def main() -> None:
    argv = sys.argv[1:]
    if not argv:
        print('用法：uv run python sql_tool.py "上季度华东区销售额是多少"')
        print('     uv run python sql_tool.py --sql "SELECT COUNT(*) FROM orders"')
        sys.exit(1)
    if argv[0] == "--sql":
        sql = " ".join(argv[1:])
        print(f"【SQL】 \n{sql}\n")
        columns,rows = execute_sql(sql)
        print_table(columns, rows)
        return

    question = " ".join(argv)
    result = ask(question)
    print(f"【问题】{result['question']}")
    print(f"【生成的 SQL】（第 {result['attempt']} 次尝试）\n{result['sql']}\n")
    print_table(result["columns"], result["rows"])


if __name__ == "__main__":
    main()





