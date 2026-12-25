"""ingest.py —— 把 docs/policies/*.md 切片、向量化、写进 Chroma

跑法：
    uv run python ingest.py
"""
import re

from common import POLICY_DIR, get_client, COLLECTION_NAME, get_collection, CHROMA_DIR

CHUNK_SIZE = 350
OVERLAP = 60


def split_by_heading(text: str) -> list[tuple[str, str]]:
    """按 Markdown 的 ## 二级标题切成 (标题, 该节全文) 对。

        制度文档天然按条款分节，按标题切能保证「一个 chunk 讲一件事」，
        比按固定字数硬切质量高得多。
    """
    parts = re.split(r"\n(?=## )", text)
    out: list[tuple[str, str]] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        first_line = part.split("\n", 1)[0]
        if first_line.startswith("## "):
            title = first_line[3:].strip()
        elif first_line.startswith("# "):
            title = first_line[2:].strip()
        else:
            title = "文档开头"
        out.append((title, part))
    return out


def split_long(text: str, size: int, overlap: int) -> list[str]:
    """把一节长文按句子边界切成不超过 size 字的小块，相邻块重叠 overlap 字。

        先按句号/感叹号/问号/换行切句，再往 buffer 里拼，
        拼不下就发一块，并保留上一块的尾巴 overlap 字，避免语义被切断。
    """
    sentences = re.split(r"(?<=[。！？\n])", text)
    chunks: list[str] = []
    buf = ""
    for s in sentences:
        if not s:
            continue
        if len(buf) + len(s) <= size:
            buf += s
        else:
            if buf.strip():
                chunks.append(buf.strip())
            tail = buf[-overlap:] if overlap and len(buf) > overlap else ""
            buf = tail + s
    if buf.strip():
        chunks.append(buf.strip())
    return chunks


def build_chunks() -> list[dict]:
    docs = sorted(POLICY_DIR.glob("*.md"))
    if not docs:
        raise SystemExit(f"{POLICY_DIR}下没有.md 文件，先确认D1的文档在不在")
    records: list[dict] = []
    for path in docs:
        text = path.read_text(encoding="utf-8")
        for title, body in split_by_heading(text):
            for piece in split_long(body, CHUNK_SIZE, OVERLAP):
                records.append({"doc": path.name, "section": title, "text": piece})
    return records


def main() -> None:
    records = build_chunks()

    print(f"切片完成： {len(records)}块（chunk_size={CHUNK_SIZE}, overlap={OVERLAP}）")
    for i, r in enumerate(records):
        preview = r["text"][:56].replace("\n", " ")
        print(
            f"[{i:02d}] {r["doc"]:<20} · {r["section"][:18]:<20} "
            f"{len(r["text"]):>3}字 {preview}",
        )
    client = get_client()
    try:
        client.delete_collection(COLLECTION_NAME)
        print(f"\n已删除旧集合 「{COLLECTION_NAME}」")
    except Exception:
        pass

    col = get_collection()
    col.add(
        ids=[f"chunk-{i:03d}" for i in range(len(records))],
        documents=[r["text"] for r in records],
        metadatas=[{"doc": r["doc"], "section": r["section"]} for r in records],
    )
    print(f"已写入 Chroma：{col.count()} 条 → {CHROMA_DIR}")


if __name__ == "__main__":
    main()
