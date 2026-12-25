"""ask.py —— 检索 → 拼 prompt → 调 DeepSeek 生成答案

跑法：
    uv run python ask.py 无理由退货是几天
    uv run python ask.py 退货有几天 --dry-run     # 只检索不调模型
"""
import sys

from openai import OpenAI

from common import get_collection, DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL

TOP_K = 4
SYSTEM_PROMPT = """你是「星辰优选」的客服知识库助手。你的唯一职责是依据下面编号的资料回答问题。

硬性规则：
1. 只使用资料中的信息，不得引入资料之外的知识。
2. 资料不足以回答时，明确回答"资料中未找到相关规定"，不要猜测。
3. 每个论断后面用 [编号] 标注依据，编号对应资料的编号。
4. 用简洁中文回答，先给结论，再给依据。"""


def retrieve(question: str, k: int = TOP_K) -> list[dict]:
    """检索最相关的 k 个片段。Chroma 的 distance 是余弦距离：0 最像，2 最不像。"""
    col = get_collection()
    res = col.query(query_texts=[question], n_results=k)

    hits = []
    for text, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0],
    ):
        hits.append({
            "text": text, "doc": meta["doc"], "section": meta["section"],
            "distance": dist,
        })
    return hits


def build_prompt(question: str, hits: list[dict]) -> str:
    blocks = []
    for i, h in enumerate(hits, start=1):
        blocks.append(f"[{i}] 来源：{h['doc']} · {h['section']}\n{h['text']}")
    materials = "\n\n".join(blocks)
    return f"[资料] \n{materials}\n\n[问题]\n{question}\n\n[回答]"


def show_hits(hits: list[dict]) -> None:
    print(f"\n检索到 {len(hits)} 个字段")
    for i, h in enumerate(hits, start=1):
        flag = "命中" if h["distance"] < 0.85 else "存疑"
        print(f"  [{i}]距离  {h['distance']:.4f}  {flag} {h['doc']} · {h['section']}")
        print(f"  {h['text'][:70].replace(chr(10), ' ')}....")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry_run = "--dry-run" in sys.argv
    question = " ".join(args).strip()

    if not question:
        print("用法： uv run python ask.py 你的问题 [--dry-run]")
        sys.exit(1)

    hits = retrieve(question)
    show_hits(hits)

    if dry_run:
        print("\n (--dry-run: 跳过模型调用)")
        return
    if not DEEPSEEK_API_KEY:
        print("\n未配置 DEEPSEEK_API_KEY.请在 .env 里填上，或先用--dry-run 验证搜索")
        sys.exit(2)

    prompt = build_prompt(question, hits)
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
    resp = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
        max_tokens=800,
    )

    answer = resp.choices[0].message.content
    u = resp.usage
    print(f"\n【答案】\n{answer}")
    print(
        f"\n【用量】输入 {u.prompt_tokens} / 输出 {u.completion_tokens} / 合计 {u.total_tokens} tokens"
    )


if __name__ == "__main__":
    main()
