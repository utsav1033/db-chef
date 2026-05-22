from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Chunk:
    content: str
    chunk_index: int
    word_count: int
    page_number: int | None = None


@dataclass
class ParsedDoc:
    title: str
    file_type: str
    chunks: list[Chunk]
    author: str | None = None


def parse_file(path: Path) -> ParsedDoc:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from .pdf import parse
    elif ext in (".docx", ".doc"):
        from .docx import parse
    elif ext in (".txt", ".md", ".markdown"):
        from .text import parse
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return parse(path)
