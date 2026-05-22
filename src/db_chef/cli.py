import click
from pathlib import Path
from rich.console import Console
from rich.table import Table

console = Console()
DEFAULT_DB = Path.home() / ".db-chef" / "db.sqlite"


@click.group()
@click.option("--db", envvar="DBCHEF_DB", default=None, help="SQLite database path (or set DBCHEF_DB)")
@click.pass_context
def cli(ctx, db):
    """db-chef — ingest documents into a searchable SQLite database."""
    ctx.ensure_object(dict)
    ctx.obj["db_path"] = Path(db) if db else DEFAULT_DB


@cli.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--tag", "-t", default="", help="Comma-separated tags")
@click.option("--recursive", "-r", is_flag=True, help="Recurse into directories")
@click.pass_context
def add(ctx, path, tag, recursive):
    """Ingest a file or directory."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    p = Path(path)
    exts = ("*.pdf", "*.docx", "*.doc", "*.txt", "*.md", "*.markdown")

    if p.is_dir():
        files = [f for ext in exts for f in (p.rglob(ext) if recursive else p.glob(ext))]
    else:
        files = [p]

    if not files:
        console.print("[yellow]No supported files found.[/yellow]")
        return

    added = skipped = errors = 0
    for fp in files:
        result = database.ingest_file(conn, fp, tag)
        if result == "added":
            console.print(f"[green]+[/green] {fp.name}")
            added += 1
        elif result == "skipped":
            console.print(f"[dim]~ {fp.name} (unchanged)[/dim]")
            skipped += 1
        else:
            console.print(f"[red]✗[/red] {fp.name}: {result}")
            errors += 1

    conn.close()
    console.print(f"\n[bold]{added} added, {skipped} skipped, {errors} errors[/bold]")


@cli.command()
@click.argument("query")
@click.option("--limit", "-n", default=10, show_default=True, help="Max results")
@click.pass_context
def search(ctx, query, limit):
    """Full-text search across all ingested documents."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    results = database.search(conn, query, limit)
    conn.close()

    if not results:
        console.print("[yellow]No results.[/yellow]")
        return

    for r in results:
        title = r["title"] or Path(r["path"]).name
        page = f"  [dim]p.{r['page_number']}[/dim]" if r["page_number"] else ""
        snippet = r["content"][:220].replace("\n", " ")
        ellipsis = "…" if len(r["content"]) > 220 else ""
        console.print(f"\n[bold cyan]{title}[/bold cyan]{page}")
        console.print(f"[dim]{Path(r['path']).name}[/dim]")
        console.print(snippet + ellipsis)


@cli.command("list")
@click.option("--tag", "-t", default="", help="Filter by tag")
@click.pass_context
def list_docs(ctx, tag):
    """List ingested documents."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    docs = database.list_docs(conn, tag)
    conn.close()

    if not docs:
        console.print("[yellow]No documents ingested yet. Run: db-chef add <file>[/yellow]")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("Title", style="cyan", max_width=40)
    table.add_column("Type")
    table.add_column("Tags")
    table.add_column("Size", justify="right")
    table.add_column("Ingested")

    for d in docs:
        size = f"{(d['file_size'] or 0) // 1024} KB"
        table.add_row(
            d["title"] or "—",
            d["file_type"],
            d["tags"] or "—",
            size,
            (d["ingested_at"] or "")[:10],
        )

    console.print(table)


@cli.command()
@click.argument("sql")
@click.pass_context
def query(ctx, sql):
    """Run a raw SQL query against the database."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    try:
        rows = conn.execute(sql).fetchall()
        if not rows:
            console.print("[dim]No rows returned.[/dim]")
            return
        table = Table(show_header=True)
        for col in rows[0].keys():
            table.add_column(col)
        for row in rows:
            table.add_row(*[str(v) if v is not None else "" for v in row])
        console.print(table)
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
    finally:
        conn.close()


@cli.command()
@click.option("--format", "-f", "fmt", default="json", type=click.Choice(["json", "csv"]), show_default=True)
@click.option("--output", "-o", default=None, help="Output file (default: stdout)")
@click.pass_context
def export(ctx, fmt, output):
    """Export all ingested data to JSON or CSV."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    output_path = Path(output) if output else None
    result = database.export_data(conn, fmt, output_path)
    conn.close()

    if output_path:
        console.print(f"[green]Exported to {result}[/green]")
    else:
        click.echo(result)


@cli.command()
@click.pass_context
def stats(ctx):
    """Show database statistics."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    s = database.get_stats(conn)
    db_path = ctx.obj["db_path"]
    db_size = db_path.stat().st_size if db_path.exists() else 0
    conn.close()

    console.print(f"[bold]Documents:[/bold] {s['documents']}")
    console.print(f"[bold]Chunks:[/bold]    {s['chunks']}")
    console.print(f"[bold]Words:[/bold]     {s['words']:,}")
    console.print(f"[bold]DB size:[/bold]   {db_size // 1024} KB")
    console.print(f"[bold]DB path:[/bold]   {db_path}")


@cli.command()
@click.argument("path", type=click.Path(exists=True))
@click.option("--tag", "-t", default="", help="Comma-separated tags")
@click.pass_context
def watch(ctx, path, tag):
    """Watch a directory and auto-ingest new/changed files."""
    from . import db as database
    from .watcher import start_watch

    conn = database.get_db(ctx.obj["db_path"])
    console.print(f"[bold]Watching[/bold] {path}  (Ctrl+C to stop)")
    try:
        start_watch(conn, Path(path), tag)
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped.[/dim]")
    finally:
        conn.close()


@cli.command()
@click.argument("path")
@click.pass_context
def rm(ctx, path):
    """Remove a document from the database."""
    from . import db as database

    conn = database.get_db(ctx.obj["db_path"])
    removed = database.remove_doc(conn, path)
    conn.close()

    if removed:
        console.print(f"[green]Removed[/green] {path}")
    else:
        console.print(f"[yellow]Not found:[/yellow] {path}")
