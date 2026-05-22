from pathlib import Path
from . import Chunk, ParsedDoc


def parse(path: Path) -> ParsedDoc:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    meta = reader.metadata or {}
    title = meta.get("/Title") or path.stem
    author = meta.get("/Author") or None

    chunks = []
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        chunks.append(Chunk(
            content=text,
            chunk_index=len(chunks),
            word_count=len(text.split()),
            page_number=i + 1,
        ))

    return ParsedDoc(title=title, author=author, file_type="pdf", chunks=chunks)
