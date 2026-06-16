"""文件 hash 计算 (xxhash)."""

import xxhash


def file_hash(path: str, algo: str = "xxh3_64") -> str:
    """计算文件内容 hash."""
    h = xxhash.xxh3_64() if algo == "xxh3_64" else xxhash.xxh64()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def content_hash(content: str | bytes) -> str:
    """计算字符串/字节内容的 hash."""
    h = xxhash.xxh3_64()
    if isinstance(content, str):
        content = content.encode("utf-8")
    h.update(content)
    return h.hexdigest()
