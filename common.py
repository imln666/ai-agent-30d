"""common.py —— 三个脚本共用的配置、embedding、Chroma 连接

为什么要单独一个文件：
1. embedding 模型加载一次要 8 秒，不能每个脚本各加载一次
2. Chroma 的 collection 必须用「同一个 embedding function」读写，
   否则入库和检索的向量空间不一致，检索结果全是噪声
"""
import os
from pathlib import Path

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings
from dotenv import load_dotenv
from fastembed import TextEmbedding

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

POLICY_DIR = BASE_DIR / "docs" / "policies"
CHROMA_DIR = BASE_DIR / "chroma_db"
COLLECTION_NAME = "policies"
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"


class FastEmbedEF(EmbeddingFunction):
    """把 fastembed 包装成 Chroma 认的 embedding function。

        Chroma 1.x 约定的协议是：实现 __call__(self, input: Documents) -> Embeddings
        参数名必须是 input，不能叫 texts / documents —— 它是按关键字调用的。
    """

    def __init__(self, model_name: str = EMBED_MODEL):
        self.model = TextEmbedding(model_name)

    def __call__(self, input: Documents) -> Embeddings:
        return [vec.tolist() for vec in self.model.embed(list(input))]


_ef: FastEmbedEF | None = None
_client: chromadb.ClientAPI | None = None


def get_embedding_function() -> FastEmbedEF | None:
    global _ef
    if _ef is None:
        _ef = FastEmbedEF()
    return _ef


def get_client() -> chromadb.ClientAPI | None:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return _client


def get_collection():
    return get_client().get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"}, #距离算法为余弦距离
    )
