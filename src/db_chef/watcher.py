import sqlite3
import time
from pathlib import Path

from rich.console import Console

console = Console()
SUPPORTED = {".pdf", ".docx", ".doc", ".txt", ".md", ".markdown"}


def start_watch(conn: sqlite3.Connection, watch_path: Path, tag: str = "") -> None:
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    from . import db as database

    class Handler(FileSystemEventHandler):
        def on_created(self, event):
            if not event.is_directory:
                _try_ingest(Path(event.src_path))

        def on_modified(self, event):
            if not event.is_directory:
                _try_ingest(Path(event.src_path))

    def _try_ingest(fp: Path) -> None:
        if fp.suffix.lower() not in SUPPORTED:
            return
        result = database.ingest_file(conn, fp, tag)
        if result == "added":
            console.print(f"[green]+[/green] {fp.name}")
        elif result.startswith("error"):
            console.print(f"[red]✗[/red] {fp.name}: {result}")

    observer = Observer()
    observer.schedule(Handler(), str(watch_path), recursive=True)
    observer.start()
    while True:
        time.sleep(1)
