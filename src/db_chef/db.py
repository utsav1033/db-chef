import csv
import hashlib
import io
import json
import sqlite3
from pathlib import Path

DEFAULT_DB = Path.home() / ".db-chef" / "db.sqlite"


def get_db(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    _init_schema(conn)
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            path        TEXT NOT NULL UNIQUE,
            hash        TEXT NOT NULL,
            title       TEXT,
            author      TEXT,
            file_type   TEXT NOT NULL,
            file_size   INTEGER,
            tags        TEXT DEFAULT '',
            ingested_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            page_number INTEGER,
            content     TEXT NOT NULL,
            word_count  INTEGER NOT NULL DEFAULT 0
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            content,
            content='chunks',
            content_rowid='id'
        );

        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
        END;

        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
        END;

        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.id, old.content);
            INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
        END;
    """)
    conn.commit()


def _file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def ingest_file(conn: sqlite3.Connection, path: Path, tag: str = "") -> str:
    from .parsers import parse_file

    path = path.resolve()
    fhash = _file_hash(path)

    existing = conn.execute(
        "SELECT id, hash FROM documents WHERE path = ?", (str(path),)
    ).fetchone()

    if existing and existing["hash"] == fhash:
        return "skipped"

    try:
        doc = parse_file(path)
    except Exception as e:
        return f"error: {e}"

    with conn:
        if existing:
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (existing["id"],))
            conn.execute(
                "UPDATE documents SET hash=?, title=?, author=?, file_size=?, tags=?, ingested_at=datetime('now') WHERE id=?",
                (fhash, doc.title, doc.author, path.stat().st_size, tag, existing["id"]),
            )
            doc_id = existing["id"]
        else:
            cur = conn.execute(
                "INSERT INTO documents (path, hash, title, author, file_type, file_size, tags) VALUES (?,?,?,?,?,?,?)",
                (str(path), fhash, doc.title, doc.author, doc.file_type, path.stat().st_size, tag),
            )
            doc_id = cur.lastrowid

        for chunk in doc.chunks:
            conn.execute(
                "INSERT INTO chunks (document_id, chunk_index, page_number, content, word_count) VALUES (?,?,?,?,?)",
                (doc_id, chunk.chunk_index, chunk.page_number, chunk.content, chunk.word_count),
            )

    return "added"


def search(conn: sqlite3.Connection, query: str, limit: int = 10) -> list:
    return conn.execute(
        """
        SELECT d.title, d.path, d.file_type, c.page_number, c.content, rank
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        JOIN documents d ON d.id = c.document_id
        WHERE chunks_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (query, limit),
    ).fetchall()


def list_docs(conn: sqlite3.Connection, tag: str = "") -> list:
    if tag:
        return conn.execute(
            "SELECT id, title, file_type, file_size, tags, ingested_at FROM documents WHERE tags LIKE ? ORDER BY ingested_at DESC",
            (f"%{tag}%",),
        ).fetchall()
    return conn.execute(
        "SELECT id, title, file_type, file_size, tags, ingested_at FROM documents ORDER BY ingested_at DESC"
    ).fetchall()


def get_stats(conn: sqlite3.Connection) -> dict:
    return {
        "documents": conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
        "chunks": conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        "words": conn.execute("SELECT COALESCE(SUM(word_count), 0) FROM chunks").fetchone()[0],
    }


def export_data(conn: sqlite3.Connection, fmt: str, output_path: Path | None) -> str:
    rows = conn.execute(
        """
        SELECT d.title, d.path, d.file_type, d.tags, c.chunk_index, c.page_number, c.content
        FROM documents d
        JOIN chunks c ON c.document_id = d.id
        ORDER BY d.id, c.chunk_index
        """
    ).fetchall()
    data = [dict(r) for r in rows]

    if fmt == "json":
        text = json.dumps(data, indent=2, ensure_ascii=False)
    else:
        buf = io.StringIO()
        if data:
            writer = csv.DictWriter(buf, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        text = buf.getvalue()

    if output_path:
        output_path.write_text(text, encoding="utf-8")
        return str(output_path)
    return text


def remove_doc(conn: sqlite3.Connection, path_str: str) -> bool:
    row = conn.execute("SELECT id FROM documents WHERE path = ?", (path_str,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT id FROM documents WHERE path LIKE ?", (f"%{path_str}%",)
        ).fetchone()
    if not row:
        return False
    with conn:
        conn.execute("DELETE FROM chunks WHERE document_id = ?", (row["id"],))
        conn.execute("DELETE FROM documents WHERE id = ?", (row["id"],))
    return True
