from pathlib import Path
from . import Chunk, ParsedDoc

CHUNK_WORD_LIMIT = 500


def parse(path: Path) -> ParsedDoc:
    text = path.read_text(encoding="utf-8", errors="replace")
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    chunks = []
    current: list[str] = []
    current_words = 0

    for para in paragraphs:
        words = len(para.split())
        if current_words + words > CHUNK_WORD_LIMIT and current:
            content = "\n\n".join(current)
            chunks.append(Chunk(content=content, chunk_index=len(chunks), word_count=current_words))
            current, current_words = [], 0
        current.append(para)
        current_words += words

    if current:
        content = "\n\n".join(current)
        chunks.append(Chunk(content=content, chunk_index=len(chunks), word_count=current_words))

    return ParsedDoc(
        title=path.stem,
        author=None,
        file_type=path.suffix.lstrip(".") or "txt",
        chunks=chunks,
    )
