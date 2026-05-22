from pathlib import Path
from . import Chunk, ParsedDoc

CHUNK_WORD_LIMIT = 500


def parse(path: Path) -> ParsedDoc:
    from docx import Document

    doc = Document(str(path))
    props = doc.core_properties
    title = props.title or path.stem
    author = props.author or None

    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    chunks = _group_into_chunks(paragraphs, separator="\n")

    return ParsedDoc(title=title, author=author, file_type="docx", chunks=chunks)


def _group_into_chunks(paragraphs: list[str], separator: str) -> list[Chunk]:
    chunks = []
    current: list[str] = []
    current_words = 0

    for para in paragraphs:
        words = len(para.split())
        if current_words + words > CHUNK_WORD_LIMIT and current:
            text = separator.join(current)
            chunks.append(Chunk(content=text, chunk_index=len(chunks), word_count=current_words))
            current, current_words = [], 0
        current.append(para)
        current_words += words

    if current:
        text = separator.join(current)
        chunks.append(Chunk(content=text, chunk_index=len(chunks), word_count=current_words))

    return chunks
