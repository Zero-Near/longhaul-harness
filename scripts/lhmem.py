#!/usr/bin/env python3
"""
lhmem v5.0 -- longhaul-harness Knowledge Card Memory CLI

Flat markdown card files with LanceDB vector navigation index.

Usage:
    lhmem.py write --text "content" --category tech_decision --tag auth
    lhmem.py recall --query "search" --limit 5
    lhmem.py read --file auth.md
    lhmem.py list --category tech_decision
    lhmem.py update --file auth.md --importance 0.9
    lhmem.py delete --file auth.md --confirm
    lhmem.py fission --source auth.md --targets '[...]'
    lhmem.py reorganize --sources "a.md,b.md" --targets '[...]'
    lhmem.py rebuild-index
    lhmem.py stats
    lhmem.py setup
    lhmem.py migrate-v4 --dry-run
    lhmem.py migrate-v3 --scope-filter "project:"
    lhmem.py compact --max-age-days 90 --dry-run
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from memory_core import (
    card_write, card_read, card_recall, card_update, card_delete,
    card_list, card_stats, card_fission, card_reorganize,
    rebuild_index, card_compact,
    migrate_v4_to_v5, migrate_v3_to_v5,
    get_embedding_config, resolve_db_path, resolve_knowledge_dir,
    get_db, CARD_INDEX_TABLE,
)

VALID_CATEGORIES = [
    "preference", "fact", "decision", "entity", "reflection", "other",
    "progress_summary", "tech_decision", "known_issue", "code_pattern",
    "working_memory",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _output_json(data):
    """Print data as formatted JSON."""
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _output_write(result):
    """Human-readable output for card_write."""
    status = result.get("status", "unknown")
    file_name = result.get("file_name", "?")
    cat = result.get("category", "?")
    imp = result.get("importance", 0.0)
    print(f"[{status}] {file_name}  category={cat}  importance={imp}")


def _output_recall(results):
    """Human-readable output for card_recall."""
    if not results:
        print("[no results]")
        return
    for i, r in enumerate(results, 1):
        content = r.get("content", "")
        snippet = content[:200] + "..." if len(content) > 200 else content
        print(f"[{i}] score={r['final_score']:.4f}  file={r['file_name']}  "
              f"title={r.get('title', '')}  cat={r['category']}")
        print(f"    {snippet}")
        print()


def _output_read(result):
    """Human-readable output for card_read."""
    if result.get("status") == "not_found":
        print(f"[not found] {result.get('file_name', '?')}")
        return
    print(f"--- Card: {result.get('file_name', '?')} ---")
    print(f"  card_id   : {result.get('card_id', '')}")
    print(f"  title     : {result.get('title', '')}")
    print(f"  category  : {result.get('category', '')}")
    print(f"  tags      : {', '.join(result.get('tags', []))}")
    print(f"  importance: {result.get('importance', 0.0)}")
    print(f"  created   : {result.get('created_at', '')}")
    print(f"  updated   : {result.get('updated_at', '')}")
    print()
    print(result.get("content", ""))


def _output_update(result):
    """Human-readable output for card_update."""
    if result.get("status") == "not_found":
        print(f"[not found] {result.get('file_name', '?')}")
        return
    print(f"[updated] {result.get('file_name', '?')}  card_id={result.get('card_id', '')}")


def _output_delete(result):
    """Human-readable output for card_delete."""
    deleted = result.get("deleted", 0)
    files = result.get("files", [])
    print(f"[deleted] {deleted} card(s)")
    for f in files:
        print(f"  - {f}")


def _output_list(results):
    """Human-readable output for card_list."""
    if not results:
        print("[no cards]")
        return
    print(f"Found {len(results)} card(s):\n")
    for i, r in enumerate(results, 1):
        tags = ", ".join(r.get("tags", []))
        print(f"  [{i}] {r.get('file_name', '?')}  "
              f"title=\"{r.get('title', '')}\"  "
              f"cat={r.get('category', '')}  "
              f"imp={r.get('importance', 0.0)}  "
              f"tags=[{tags}]  "
              f"updated={r.get('updated_at', '')}")


def _output_stats(result):
    """Human-readable output for card_stats."""
    print(f"Knowledge Cards Statistics")
    print(f"  total_cards  : {result.get('total_cards', 0)}")
    print(f"  index_entries: {result.get('index_entries', 0)}")
    print(f"  orphan_cards : {result.get('orphan_cards', 0)}  (files without index)")
    print(f"  orphan_index : {result.get('orphan_index', 0)}  (index without files)")
    print(f"  avg_importance: {result.get('avg_importance', 0.0)}")
    print(f"  knowledge_dir: {result.get('knowledge_dir', '')}")
    print(f"  index_dir    : {result.get('index_dir', '')}")
    by_cat = result.get("by_category", {})
    if by_cat:
        print(f"  by_category  :")
        for cat, count in sorted(by_cat.items()):
            print(f"    {cat}: {count}")


def _parse_targets(value):
    """Parse targets argument: @file.json or inline JSON string."""
    if value.startswith("@"):
        path = Path(value[1:])
        if not path.exists():
            raise FileNotFoundError(f"Targets file not found: {path}")
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(value)


# ---------------------------------------------------------------------------
# Command Handlers
# ---------------------------------------------------------------------------

def cmd_write(args):
    """Write a knowledge card."""
    content = args.text
    if args.stdin:
        content = sys.stdin.read().strip()
    if not content:
        print("Error: No content provided. Use --text or --stdin.", file=sys.stderr)
        return 1

    tags = args.tag or []

    try:
        result = card_write(
            content=content,
            file_name=args.file,
            title=args.title,
            category=args.category,
            tags=tags,
            importance=args.importance,
            project_root=args.project,
            append=args.append,
        )
        if args.json:
            _output_json(result)
        else:
            _output_write(result)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_recall(args):
    """Semantic search across knowledge cards."""
    try:
        results = card_recall(
            query=args.query,
            limit=args.limit,
            min_score=args.min_score,
            category=args.category,
            project_root=args.project,
        )
        if args.json:
            _output_json(results)
        else:
            _output_recall(results)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_read(args):
    """Read a specific knowledge card."""
    try:
        result = card_read(
            file_name=args.file,
            project_root=args.project,
        )
        if args.json:
            _output_json(result)
        else:
            _output_read(result)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_update(args):
    """Update card metadata and/or content."""
    try:
        result = card_update(
            file_name=args.file,
            content=args.text,
            title=args.title,
            category=args.category,
            tags=args.tag,
            importance=args.importance,
            project_root=args.project,
        )
        if args.json:
            _output_json(result)
        else:
            _output_update(result)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_delete(args):
    """Delete one or more knowledge cards."""
    file_names = args.file or []
    if not file_names:
        print("Error: No files specified. Use --file to specify card(s).", file=sys.stderr)
        return 1

    if not args.confirm:
        print("WARNING: This will permanently delete the following card(s):", file=sys.stderr)
        for f in file_names:
            print(f"  - {f}", file=sys.stderr)
        try:
            answer = input("Continue? (y/N): ").strip().lower()
            if answer != "y":
                print("Cancelled.")
                return 0
        except EOFError:
            print("\nUse --confirm to skip this prompt.", file=sys.stderr)
            return 1

    try:
        result = card_delete(
            file_names=file_names,
            project_root=args.project,
        )
        if args.json:
            _output_json(result)
        else:
            _output_delete(result)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_list(args):
    """List knowledge cards."""
    tags = args.tag or []

    try:
        results = card_list(
            category=args.category,
            tags_any=tags if tags else None,
            limit=args.limit,
            project_root=args.project,
        )
        if args.json:
            _output_json(results)
        else:
            _output_list(results)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_stats(args):
    """Show knowledge card system statistics."""
    try:
        result = card_stats(project_root=args.project)
        if args.json:
            _output_json(result)
        else:
            _output_stats(result)
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_setup(args):
    """Verify setup and dependencies."""
    try:
        # Check core dependencies
        try:
            import lancedb
            print(f"  lancedb : {lancedb.__version__}")
        except ImportError:
            print("  lancedb : NOT INSTALLED", file=sys.stderr)
            return 1

        try:
            import pyarrow
            print(f"  pyarrow : {pyarrow.__version__}")
        except ImportError:
            print("  pyarrow : NOT INSTALLED", file=sys.stderr)
            return 1

        try:
            import requests
            print(f"  requests: ok")
        except ImportError:
            print("  requests: NOT INSTALLED", file=sys.stderr)
            return 1

        # Check embedding configuration
        emb = get_embedding_config()
        if emb.get("api_key"):
            key = emb["api_key"][:8] + "..." if len(emb["api_key"]) > 8 else "***"
            print(f"  embedding: {emb.get('model', 'unknown')} (key={key})")
        else:
            print("  embedding: NOT CONFIGURED")
            print("    Set LONGHAUL_MEMORY_API_KEY or configure ~/.longhaul/config.json")
            return 1

        # Check database path
        db_path = resolve_db_path(args.project)
        print(f"  db_path : {db_path}")

        # Check knowledge directory
        knowledge_dir = resolve_knowledge_dir(args.project)
        knowledge_dir.mkdir(parents=True, exist_ok=True)
        card_count = len(list(knowledge_dir.glob("*.md")))
        print(f"  knowledge_dir : {knowledge_dir} ({card_count} card(s))")

        # Check index table
        try:
            db = get_db(args.project)
            tables = db.table_names()
            if CARD_INDEX_TABLE in tables:
                table = db.open_table(CARD_INDEX_TABLE)
                idx_count = len(table.to_pandas())
                print(f"  index   : {CARD_INDEX_TABLE} ({idx_count} entries)")
            else:
                print(f"  index   : {CARD_INDEX_TABLE} (not created yet)")
        except Exception:
            print(f"  index   : could not read")

        print("\nReady!")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_fission(args):
    """Split one knowledge card into multiple cards."""
    try:
        targets = _parse_targets(args.targets)
    except (json.JSONDecodeError, FileNotFoundError) as e:
        print(f"Error parsing --targets: {e}", file=sys.stderr)
        return 1

    try:
        result = card_fission(
            source_file_name=args.source,
            target_cards=targets,
            project_root=args.project,
        )
        if args.json:
            _output_json(result)
        else:
            print(f"[fission] source={result.get('source', '?')}  "
                  f"created={result.get('created', 0)}")
            for f in result.get("new_files", []):
                print(f"  + {f}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_reorganize(args):
    """Regroup knowledge cards."""
    source_names = [s.strip() for s in args.sources.split(",") if s.strip()]
    if not source_names:
        print("Error: --sources is empty.", file=sys.stderr)
        return 1

    try:
        targets = _parse_targets(args.targets)
    except (json.JSONDecodeError, FileNotFoundError) as e:
        print(f"Error parsing --targets: {e}", file=sys.stderr)
        return 1

    try:
        result = card_reorganize(
            source_file_names=source_names,
            target_cards=targets,
            project_root=args.project,
        )
        if args.json:
            _output_json(result)
        else:
            print(f"[reorganize] sources={len(source_names)}  "
                  f"created={result.get('created', 0)}")
            for s in result.get("sources", []):
                print(f"  - {s}")
            for f in result.get("new_files", []):
                print(f"  + {f}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_rebuild_index(args):
    """Rebuild the vector index from all card files."""
    try:
        result = rebuild_index(project_root=args.project)
        if args.json:
            _output_json(result)
        else:
            print(f"[rebuild-index] total={result.get('total_cards', 0)}  "
                  f"indexed={result.get('indexed', 0)}  "
                  f"errors={result.get('errors', 0)}")
            for ef in result.get("error_files", []):
                print(f"  ! {ef}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_migrate_v4(args):
    """Migrate from v4 LanceDB memories to v5 knowledge cards."""
    try:
        result = migrate_v4_to_v5(
            project_root=args.project,
            dry_run=args.dry_run,
        )
        if args.json:
            _output_json(result)
        else:
            status = result.get("status", "unknown")
            total = result.get("total_memories", 0)
            created = result.get("cards_created", 0)
            label = "would create" if status == "dry_run" else "created"
            print(f"[migrate-v4] {status}  total_memories={total}  "
                  f"{label}={created}")
            for f in result.get("card_files", []):
                print(f"  + {f}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_migrate_v3(args):
    """Migrate from memory-lancedb-pro (v3) to v5 knowledge cards."""
    try:
        result = migrate_v3_to_v5(
            scope_filter=args.scope_filter,
            project_root=args.project,
            dry_run=args.dry_run,
        )
        if args.json:
            _output_json(result)
        else:
            status = result.get("status", "unknown")
            total = result.get("total_memories", 0)
            created = result.get("cards_created", 0)
            label = "would create" if status == "dry_run" else "created"
            print(f"[migrate-v3] {status}  total_memories={total}  "
                  f"{label}={created}")
            for f in result.get("card_files", []):
                print(f"  + {f}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_compact(args):
    """Remove old or low-importance knowledge cards."""
    try:
        result = card_compact(
            max_age_days=args.max_age_days,
            min_importance=args.min_importance,
            project_root=args.project,
            dry_run=args.dry_run,
        )
        if args.json:
            _output_json(result)
        else:
            status = result.get("status", "unknown")
            if status == "dry_run":
                count = result.get("would_delete", 0)
                print(f"[compact] dry_run  would_delete={count}")
            else:
                count = result.get("deleted", 0)
                print(f"[compact] done  deleted={count}")
            for f in result.get("files", []):
                print(f"  - {f}")
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def build_parser():
    """Build the argparse parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="lhmem",
        description="lhmem v5.0 -- longhaul-harness Knowledge Card Memory CLI",
    )
    parser.add_argument(
        "--project", "-p", default=None,
        help="Project root path (default: auto-detect from cwd)",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output in JSON format",
    )

    sub = parser.add_subparsers(dest="command")

    # -- write --
    s = sub.add_parser("write", help="Write a knowledge card")
    s.add_argument("--text", "-t", default=None, help="Card content (or use --stdin)")
    s.add_argument("--stdin", action="store_true", help="Read content from stdin")
    s.add_argument("--file", "-f", default=None, help="Target file name (auto-generated if omitted)")
    s.add_argument("--title", default=None, help="Card title (auto-generated if omitted)")
    s.add_argument(
        "--category", "-c", default="other",
        choices=VALID_CATEGORIES,
        help="Card category (default: other)",
    )
    s.add_argument("--tag", action="append", default=None,
                   help="Tag (repeatable: --tag auth --tag jwt)")
    s.add_argument("--importance", "-i", type=float, default=0.7,
                   help="Importance 0.0-1.0 (default: 0.7)")
    s.add_argument("--append", action="store_true",
                   help="Append to existing card instead of overwriting")

    # -- recall --
    s = sub.add_parser("recall", help="Semantic search for knowledge cards")
    s.add_argument("--query", "-q", required=True, help="Search query")
    s.add_argument("--limit", "-n", type=int, default=5, help="Max results (default: 5)")
    s.add_argument("--min-score", type=float, default=0.1,
                   help="Minimum relevance score (default: 0.1)")
    s.add_argument("--category", "-c", default=None, help="Filter by category")

    # -- read --
    s = sub.add_parser("read", help="Read a specific knowledge card")
    s.add_argument("--file", "-f", required=True, help="Card file name")

    # -- update --
    s = sub.add_parser("update", help="Update card metadata")
    s.add_argument("--file", "-f", required=True, help="Card file name")
    s.add_argument("--text", "-t", default=None, help="New content")
    s.add_argument("--title", default=None, help="New title")
    s.add_argument("--category", "-c", default=None, help="New category")
    s.add_argument("--tag", action="append", default=None,
                   help="New tags (repeatable, replaces existing)")
    s.add_argument("--importance", "-i", type=float, default=None, help="New importance")

    # -- delete --
    s = sub.add_parser("delete", help="Delete knowledge card(s)")
    s.add_argument("--file", "-f", action="append", default=None,
                   help="Card file name(s) (repeatable: -f a.md -f b.md)")
    s.add_argument("--confirm", action="store_true", help="Skip confirmation prompt")

    # -- list --
    s = sub.add_parser("list", help="List knowledge cards")
    s.add_argument("--category", "-c", default=None, help="Filter by category")
    s.add_argument("--tag", action="append", default=None,
                   help="Filter by tag (repeatable, OR logic)")
    s.add_argument("--limit", "-n", type=int, default=50, help="Max results (default: 50)")

    # -- stats --
    sub.add_parser("stats", help="Knowledge card system statistics")

    # -- setup --
    sub.add_parser("setup", help="Verify setup and dependencies")

    # -- fission --
    s = sub.add_parser("fission", help="Split one card into multiple cards")
    s.add_argument("--source", "-s", required=True, help="Source card file name")
    s.add_argument("--targets", required=True,
                   help="JSON array of target cards, or @file.json to read from file")

    # -- reorganize --
    s = sub.add_parser("reorganize", help="Regroup cards (N -> M)")
    s.add_argument("--sources", required=True,
                   help="Comma-separated source file names")
    s.add_argument("--targets", required=True,
                   help="JSON array of target cards, or @file.json to read from file")

    # -- rebuild-index --
    sub.add_parser("rebuild-index", help="Rebuild vector index from card files")

    # -- migrate-v4 --
    s = sub.add_parser("migrate-v4", help="Migrate from v4 LanceDB memories")
    s.add_argument("--dry-run", action="store_true", help="Preview only, no changes")

    # -- migrate-v3 --
    s = sub.add_parser("migrate-v3", help="Migrate from memory-lancedb-pro (v3)")
    s.add_argument("--scope-filter", default=None,
                   help="Only migrate memories matching this scope pattern")
    s.add_argument("--dry-run", action="store_true", help="Preview only, no changes")

    # -- compact --
    s = sub.add_parser("compact", help="Remove old or low-importance cards")
    s.add_argument("--max-age-days", type=int, default=90,
                   help="Max age in days (default: 90)")
    s.add_argument("--min-importance", type=float, default=0.3,
                   help="Minimum importance threshold (default: 0.3)")
    s.add_argument("--dry-run", action="store_true", help="Preview only, no changes")

    return parser


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    dispatch = {
        "write": cmd_write,
        "recall": cmd_recall,
        "read": cmd_read,
        "update": cmd_update,
        "delete": cmd_delete,
        "list": cmd_list,
        "stats": cmd_stats,
        "setup": cmd_setup,
        "fission": cmd_fission,
        "reorganize": cmd_reorganize,
        "rebuild-index": cmd_rebuild_index,
        "migrate-v4": cmd_migrate_v4,
        "migrate-v3": cmd_migrate_v3,
        "compact": cmd_compact,
    }

    handler = dispatch.get(args.command)
    if handler is None:
        parser.print_help()
        return 1

    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
