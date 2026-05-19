"""
longhaul-harness Memory Core v5.0 -- Knowledge Cards + Vector Index Engine

Self-contained memory system using flat markdown knowledge cards (source of truth)
with LanceDB serving as a vector navigation index.

Architecture:
  - Knowledge Cards: Flat markdown files under .longhaul/memory/knowledge/
  - Vector Index: LanceDB stores card summaries + file_name anchors
  - Three Primitives: Write (append/create), Fission (1->N), Reorganization (N->M)

Storage:
  Card files: {project_root}/.longhaul/memory/knowledge/*.md (Git-trackable)
  Vector index: {project_root}/.longhaul/memory/lancedb/card_index/ (rebuildable)

The vector index is fully rebuildable from card files via rebuild_index().
"""

import json
import os
import re
import sys
import time
import uuid
import math
import requests
import numpy as np
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

# ============================================================================
# Configuration
# ============================================================================

DEFAULT_GLOBAL_DIR = Path.home() / ".longhaul"
DEFAULT_CONFIG_FILE = DEFAULT_GLOBAL_DIR / "config.json"
DEFAULT_DIMENSIONS = 1024

# New v5 constants
CARD_INDEX_TABLE = "card_index"
KNOWLEDGE_DIR_NAME = "knowledge"


# ============================================================================
# Utility Functions
# ============================================================================

def _fix_json(content: str) -> str:
    """Fix common JSON syntax issues."""
    return re.sub(r',(\s*[}\]])', r'\1', content)


def load_global_config() -> dict:
    """Load global configuration from ~/.longhaul/config.json."""
    if DEFAULT_CONFIG_FILE.exists():
        try:
            content = _fix_json(DEFAULT_CONFIG_FILE.read_text(encoding="utf-8"))
            return json.loads(content)
        except Exception:
            pass
    return {}


def save_global_config(config: dict):
    """Save global configuration to ~/.longhaul/config.json."""
    DEFAULT_GLOBAL_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_CONFIG_FILE.write_text(
        json.dumps(config, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_embedding_config() -> dict:
    """
    Load embedding configuration from multiple sources (by priority):
    1. Environment variables
    2. ~/.longhaul/config.json
    3. ~/.openclaw/openclaw.json (memory-lancedb-pro config for compatibility)
    """
    config = {
        "base_url": "https://api.siliconflow.cn/v1/embeddings",
        "model": "BAAI/bge-large-zh-v1.5",
        "api_key": "",
        "dimensions": DEFAULT_DIMENSIONS,
    }

    # 1. Environment variables
    if os.environ.get("LONGHAUL_MEMORY_API_KEY"):
        config["api_key"] = os.environ["LONGHAUL_MEMORY_API_KEY"]
    if os.environ.get("LONGHAUL_MEMORY_BASE_URL"):
        config["base_url"] = os.environ["LONGHAUL_MEMORY_BASE_URL"]
    if os.environ.get("LONGHAUL_MEMORY_MODEL"):
        config["model"] = os.environ["LONGHAUL_MEMORY_MODEL"]

    # 2. Global config file
    global_cfg = load_global_config()
    emb = global_cfg.get("embedding", {})
    if emb.get("api_key") and not config["api_key"]:
        config["api_key"] = emb["api_key"]
    if emb.get("base_url") and config["base_url"] == "https://api.siliconflow.cn/v1/embeddings":
        config["base_url"] = emb["base_url"]
    if emb.get("model") and config["model"] == "BAAI/bge-large-zh-v1.5":
        config["model"] = emb["model"]
    if emb.get("dimensions"):
        config["dimensions"] = emb["dimensions"]

    # 3. OpenClaw memory-lancedb-pro config (compatibility)
    if not config["api_key"]:
        oc_config = Path.home() / ".openclaw" / "openclaw.json"
        if oc_config.exists():
            try:
                content = _fix_json(oc_config.read_text(encoding="utf-8"))
                data = json.loads(content)
                mlp = data.get("plugins", {}).get("entries", {}).get("memory-lancedb-pro", {})
                mlp_emb = mlp.get("config", {}).get("embedding", {})
                if mlp_emb.get("apiKey"):
                    config["api_key"] = mlp_emb["apiKey"]
                if mlp_emb.get("baseURL"):
                    config["base_url"] = mlp_emb["baseURL"].rstrip("/") + "/embeddings"
                if mlp_emb.get("model"):
                    config["model"] = mlp_emb["model"]
                if mlp_emb.get("dimensions"):
                    config["dimensions"] = mlp_emb["dimensions"]
            except Exception:
                pass

    return config


# ============================================================================
# Embedding
# ============================================================================

_embedding_config = None


def get_embedding_config() -> dict:
    """Get cached embedding configuration."""
    global _embedding_config
    if _embedding_config is None:
        _embedding_config = load_embedding_config()
    return _embedding_config


def get_embedding(text: str) -> list[float]:
    """Get text embedding vector from configured API."""
    config = get_embedding_config()
    if not config["api_key"]:
        raise ValueError(
            "Embedding API key not configured.\n"
            "Options:\n"
            "  1. Set in ~/.longhaul/config.json: {\"embedding\": {\"api_key\": \"sk-xxx\"}}\n"
            "  2. Set env var: LONGHAUL_MEMORY_API_KEY=sk-xxx\n"
            "  3. Configure in ~/.openclaw/openclaw.json (memory-lancedb-pro section)"
        )

    resp = requests.post(
        config["base_url"],
        headers={"Authorization": f"Bearer {config['api_key']}"},
        json={"model": config["model"], "input": text, "encoding_format": "float"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["data"][0]["embedding"]


# ============================================================================
# Database
# ============================================================================

def resolve_db_path(project_root=None) -> Path:
    """
    Resolve the database path for LanceDB.

    Priority:
      1. Environment variable LONGHAUL_MEMORY_DB_PATH
      2. Project-level .longhaul/memory/lancedb/
      3. Global-level ~/.longhaul/memory/lancedb/
    """
    env_path = os.environ.get("LONGHAUL_MEMORY_DB_PATH")
    if env_path:
        return Path(env_path)

    if project_root:
        project_db = Path(project_root) / ".longhaul" / "memory" / "lancedb"
        if project_db.exists():
            return project_db
        return project_db

    return DEFAULT_GLOBAL_DIR / "memory" / "lancedb"


def get_db(project_root=None):
    """Get LanceDB connection."""
    import lancedb
    db_path = resolve_db_path(project_root)
    db_path.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(db_path))


# ============================================================================
# Knowledge Card Directory
# ============================================================================

def resolve_knowledge_dir(project_root=None) -> Path:
    """Resolve the knowledge card directory path.
    Priority:
      1. {project_root}/.longhaul/memory/knowledge/
      2. ~/.longhaul/memory/knowledge/
    """
    if project_root:
        path = Path(project_root) / ".longhaul" / "memory" / KNOWLEDGE_DIR_NAME
        return path
    return DEFAULT_GLOBAL_DIR / "memory" / KNOWLEDGE_DIR_NAME


# ============================================================================
# Internal Helper Functions
# ============================================================================

def _slugify(text: str) -> str:
    """Convert text to URL-safe filename slug."""
    import unicodedata
    # Normalize unicode, convert to lowercase
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    text = text.lower().strip()
    # Replace non-alphanumeric with hyphens
    text = re.sub(r'[^a-z0-9]+', '-', text)
    text = re.sub(r'-+', '-', text)
    text = text.strip('-')
    # Truncate to 80 chars
    return text[:80] or 'card'


def _generate_file_name(content: str, category: str) -> str:
    """Generate a file name from content."""
    # Try to extract first markdown heading
    heading_match = re.search(r'^#\s+(.+)', content, re.MULTILINE)
    if heading_match:
        return _slugify(heading_match.group(1)) + '.md'
    # Try first line
    first_line = content.strip().split('\n')[0][:80]
    if first_line:
        return _slugify(first_line) + '.md'
    return f"{category}-{uuid.uuid4().hex[:8]}.md"


def _parse_frontmatter(file_path: Path) -> Optional[dict]:
    """Parse YAML frontmatter from a markdown file using regex."""
    if not file_path.exists():
        return None
    content = file_path.read_text(encoding='utf-8')
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', content, re.DOTALL)
    if not match:
        return None
    fm_text = match.group(1)
    result = {}
    # Simple regex parsing for the known fields
    for line in fm_text.split('\n'):
        line = line.strip()
        if ':' not in line:
            continue
        key, _, value = line.partition(':')
        key = key.strip()
        value = value.strip()
        if key == 'tags':
            # Parse ["tag1", "tag2"] format
            tags_match = re.findall(r'"([^"]*)"', value)
            result[key] = tags_match
        elif key == 'importance':
            try:
                result[key] = float(value)
            except ValueError:
                result[key] = 0.7
        elif key in ('card_id', 'title', 'category', 'created_at', 'updated_at'):
            result[key] = value.strip('"\'')
    return result if result else None


def _write_card_file(path: Path, card_id: str, title: str, category: str,
                     tags: list, importance: float, content: str,
                     created_at: Optional[str] = None) -> None:
    """Write a complete card file with frontmatter."""
    now = datetime.now(timezone.utc)
    if not created_at:
        created_at = now.isoformat()
    updated_at = now.isoformat()

    tags_str = ', '.join(f'"{t}"' for t in tags)
    frontmatter = f"""---
card_id: "{card_id}"
title: "{title}"
category: "{category}"
tags: [{tags_str}]
importance: {importance}
created_at: "{created_at}"
updated_at: "{updated_at}"
---"""

    full_content = frontmatter + '\n\n' + content.strip() + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(full_content, encoding='utf-8')


def _get_card_body(path: Path) -> str:
    """Extract the body content (below frontmatter) from a card file."""
    content = path.read_text(encoding='utf-8')
    match = re.match(r'^---\s*\n.*?\n---\s*\n', content, re.DOTALL)
    if match:
        return content[match.end():].strip()
    return content.strip()


def _get_or_create_card_index_table(project_root=None):
    """Get or create the card_index LanceDB table."""
    import lancedb
    import pyarrow as pa

    db = get_db(project_root)

    if CARD_INDEX_TABLE in db.table_names():
        return db.open_table(CARD_INDEX_TABLE)

    schema = pa.schema([
        pa.field("card_id", pa.string()),
        pa.field("summary", pa.string()),
        pa.field("vector", pa.list_(pa.float32(), get_embedding_config().get("dimensions", DEFAULT_DIMENSIONS))),
        pa.field("file_name", pa.string()),
        pa.field("category", pa.string()),
        pa.field("tags", pa.list_(pa.string())),
        pa.field("importance", pa.float32()),
        pa.field("created_at", pa.string()),
        pa.field("updated_at", pa.string()),
    ])
    return db.create_table(CARD_INDEX_TABLE, schema=schema)


def _add_to_index(card_id, summary, file_name, category, tags, importance, project_root=None):
    """Add a single entry to the card_index table."""
    import pyarrow as pa
    table = _get_or_create_card_index_table(project_root)
    vector = get_embedding(summary)
    now = datetime.now(timezone.utc).isoformat()

    data = pa.table({
        "card_id": [card_id],
        "summary": [summary],
        "vector": [vector],
        "file_name": [file_name],
        "category": [category],
        "tags": [tags],
        "importance": [importance],
        "created_at": [now],
        "updated_at": [now],
    })
    table.add(data)


def _remove_from_index(card_ids, project_root=None):
    """Remove entries from card_index by card_id list."""
    if not card_ids:
        return
    table = _get_or_create_card_index_table(project_root)
    for cid in card_ids:
        table.delete(f"card_id = '{cid}'")


def generate_summary(content: str, title: str = "") -> str:
    """Generate a summary from card content for vectorization.
    Uses extracted text (heading + first ~200 chars). No LLM call needed.
    """
    parts = []
    if title:
        parts.append(title)

    # Extract first heading
    heading_match = re.search(r'^#+\s+(.+)', content, re.MULTILINE)
    if heading_match:
        parts.append(heading_match.group(1))

    # First ~200 chars of content (without headings)
    text_only = re.sub(r'^#+\s+.*$', '', content, flags=re.MULTILINE).strip()
    if text_only:
        parts.append(text_only[:200])

    summary = ' '.join(parts)
    return summary[:500] if summary else 'untitled card'


# ============================================================================
# Public API - Card Operations
# ============================================================================

def card_write(content, file_name=None, title=None, category="other",
               tags=None, importance=0.7, project_root=None, append=False):
    """Write (create or append to) a knowledge card + update vector index.

    Returns: {"card_id": str, "file_name": str, "status": "created"|"appended"|"updated", ...}
    """
    import pyarrow as pa

    if tags is None:
        tags = []

    knowledge_dir = resolve_knowledge_dir(project_root)
    knowledge_dir.mkdir(parents=True, exist_ok=True)

    # Auto-generate file_name if not provided
    if not file_name:
        file_name = _generate_file_name(content, category)
    if not file_name.endswith('.md'):
        file_name += '.md'

    card_path = knowledge_dir / file_name

    if card_path.exists() and append:
        # Append to existing card
        existing_fm = _parse_frontmatter(card_path)
        existing_body = _get_card_body(card_path)

        card_id = existing_fm.get('card_id', str(uuid.uuid4()))
        card_title = title or existing_fm.get('title', file_name)
        card_category = existing_fm.get('category', category)
        card_tags = list(set(existing_fm.get('tags', []) + tags))
        card_importance = max(existing_fm.get('importance', 0.7), importance)
        created_at = existing_fm.get('created_at')

        new_body = existing_body + '\n\n' + content.strip()
        _write_card_file(card_path, card_id, card_title, card_category,
                        card_tags, card_importance, new_body, created_at)

        # Update index: remove old, add new
        _remove_from_index([card_id], project_root)
        summary = generate_summary(new_body, card_title)
        _add_to_index(card_id, summary, file_name, card_category,
                      card_tags, card_importance, project_root)

        return {
            "card_id": card_id,
            "file_name": file_name,
            "status": "appended",
            "category": card_category,
            "importance": card_importance,
        }

    if card_path.exists() and not append:
        # Overwrite existing card
        existing_fm = _parse_frontmatter(card_path)
        created_at = existing_fm.get('created_at') if existing_fm else None
        card_id = existing_fm.get('card_id', str(uuid.uuid4())) if existing_fm else str(uuid.uuid4())
    else:
        # New card
        card_id = str(uuid.uuid4())
        created_at = None

    card_title = title or file_name.replace('.md', '').replace('-', ' ').title()

    _write_card_file(card_path, card_id, card_title, category,
                    tags, importance, content, created_at)

    # Update index
    _remove_from_index([card_id], project_root)
    summary = generate_summary(content, card_title)
    _add_to_index(card_id, summary, file_name, category,
                  tags, importance, project_root)

    return {
        "card_id": card_id,
        "file_name": file_name,
        "status": "created" if not created_at else "updated",
        "category": category,
        "importance": importance,
    }


def card_read(file_name, project_root=None):
    """Read a card file and return parsed frontmatter + content.

    Returns: dict with card_id, title, category, tags, importance,
             created_at, updated_at, content, file_name
    """
    knowledge_dir = resolve_knowledge_dir(project_root)
    card_path = knowledge_dir / file_name

    if not card_path.exists():
        return {"status": "not_found", "file_name": file_name}

    fm = _parse_frontmatter(card_path) or {}
    body = _get_card_body(card_path)

    return {
        "card_id": fm.get("card_id", ""),
        "title": fm.get("title", ""),
        "category": fm.get("category", "other"),
        "tags": fm.get("tags", []),
        "importance": fm.get("importance", 0.7),
        "created_at": fm.get("created_at", ""),
        "updated_at": fm.get("updated_at", ""),
        "content": body,
        "file_name": file_name,
    }


def card_recall(query, limit=5, min_score=0.1, category=None, project_root=None):
    """Semantic search via vector index, then read full card content.

    Flow: embed query -> vector search on card_index -> get file_names
          -> read card files -> return full content with scores.

    Returns: list of dicts with card_id, file_name, title, category, tags,
             importance, content, relevance_score, final_score
    """
    table = _get_or_create_card_index_table(project_root)
    vector = get_embedding(query)

    try:
        search = table.search(vector).limit(limit * 2)  # Over-fetch for filtering
    except Exception:
        return []

    if category:
        search = search.where(f"category = '{category}'")

    df = search.to_pandas()

    results = []
    for _, row in df.iterrows():
        distance = row.get("_distance", 1.0)
        score = max(0.0, 1.0 - distance)

        if score < min_score:
            continue

        # Time decay
        updated = row.get("updated_at", "")
        decay = 1.0
        if updated:
            try:
                dt = datetime.fromisoformat(updated)
                age_days = (datetime.now(timezone.utc) - dt).days
                decay = math.pow(0.5, age_days / 60)
            except (ValueError, TypeError):
                pass

        imp = float(row.get("importance", 0.7))
        final_score = 0.7 * score + 0.1 * decay + 0.2 * imp

        file_name = row["file_name"]
        card_data = card_read(file_name, project_root)

        if card_data.get("status") == "not_found":
            continue  # Skip orphan index entries

        results.append({
            "card_id": row["card_id"],
            "file_name": file_name,
            "title": card_data.get("title", ""),
            "category": row["category"],
            "tags": row.get("tags", []),
            "importance": imp,
            "content": card_data["content"],
            "relevance_score": round(score, 4),
            "final_score": round(final_score, 4),
        })

    results.sort(key=lambda x: x["final_score"], reverse=True)
    return results[:limit]


def card_update(file_name, content=None, title=None, category=None,
                tags=None, importance=None, project_root=None):
    """Update a card's content and/or metadata, then re-index."""
    knowledge_dir = resolve_knowledge_dir(project_root)
    card_path = knowledge_dir / file_name

    if not card_path.exists():
        return {"status": "not_found", "file_name": file_name}

    fm = _parse_frontmatter(card_path) or {}
    old_body = _get_card_body(card_path)

    card_id = fm.get("card_id", str(uuid.uuid4()))
    new_title = title if title is not None else fm.get("title", "")
    new_category = category if category is not None else fm.get("category", "other")
    new_tags = tags if tags is not None else fm.get("tags", [])
    new_importance = importance if importance is not None else fm.get("importance", 0.7)
    new_body = content if content is not None else old_body
    created_at = fm.get("created_at")

    _write_card_file(card_path, card_id, new_title, new_category,
                    new_tags, new_importance, new_body, created_at)

    # Re-index
    _remove_from_index([card_id], project_root)
    summary = generate_summary(new_body, new_title)
    _add_to_index(card_id, summary, file_name, new_category,
                  new_tags, new_importance, project_root)

    return {"status": "updated", "file_name": file_name, "card_id": card_id}


def card_delete(file_names, project_root=None):
    """Delete card file(s) and remove from vector index."""
    if isinstance(file_names, str):
        file_names = [file_names]

    knowledge_dir = resolve_knowledge_dir(project_root)
    deleted = []
    card_ids = []

    for fn in file_names:
        card_path = knowledge_dir / fn
        if card_path.exists():
            fm = _parse_frontmatter(card_path)
            if fm and fm.get("card_id"):
                card_ids.append(fm["card_id"])
            card_path.unlink()
            deleted.append(fn)

    _remove_from_index(card_ids, project_root)

    return {"deleted": len(deleted), "files": deleted}


def card_list(category=None, tags_all=None, tags_any=None,
              limit=50, project_root=None):
    """List card summaries (from index, not reading full files).

    Returns: list of dicts with card_id, file_name, title, category,
             tags, importance, updated_at
    """
    knowledge_dir = resolve_knowledge_dir(project_root)

    if not knowledge_dir.exists():
        return []

    results = []
    for card_path in sorted(knowledge_dir.glob("*.md")):
        fm = _parse_frontmatter(card_path)
        if not fm:
            continue

        # Filter by category
        if category and fm.get("category") != category:
            continue

        # Filter by tags
        card_tags = set(fm.get("tags", []))
        if tags_all and not all(t in card_tags for t in tags_all):
            continue
        if tags_any and not any(t in card_tags for t in tags_any):
            continue

        results.append({
            "card_id": fm.get("card_id", ""),
            "file_name": card_path.name,
            "title": fm.get("title", ""),
            "category": fm.get("category", "other"),
            "tags": fm.get("tags", []),
            "importance": fm.get("importance", 0.7),
            "updated_at": fm.get("updated_at", ""),
        })

    # Sort by updated_at descending
    results.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return results[:limit]


# ============================================================================
# Fission and Reorganization
# ============================================================================

def card_fission(source_file_name, target_cards, project_root=None):
    """Fission: split one card into N cards.

    The LLM decides WHAT to split and HOW. This function executes the file/index ops.
    target_cards format: [{"file_name": str, "content": str, "title": str,
                            "category": str, "tags": list, "importance": float}]

    Atomicity: create all new cards first, then delete old.
    """
    knowledge_dir = resolve_knowledge_dir(project_root)
    knowledge_dir.mkdir(parents=True, exist_ok=True)

    # Read source card info
    source_path = knowledge_dir / source_file_name
    if not source_path.exists():
        return {"status": "error", "message": f"Source card not found: {source_file_name}"}

    source_fm = _parse_frontmatter(source_path) or {}
    source_card_id = source_fm.get("card_id", "")

    # Create all new cards first (atomicity)
    new_files = []
    new_card_ids = []

    for tc in target_cards:
        fn = tc.get("file_name", _generate_file_name(tc["content"], tc.get("category", "other")))
        if not fn.endswith('.md'):
            fn += '.md'

        # Handle filename collision with source
        if fn == source_file_name:
            fn = fn.replace('.md', '-2.md')

        new_card_id = str(uuid.uuid4())
        new_card_ids.append(new_card_id)

        card_path = knowledge_dir / fn
        _write_card_file(card_path, new_card_id,
                        tc.get("title", fn.replace('.md', '').replace('-', ' ').title()),
                        tc.get("category", source_fm.get("category", "other")),
                        tc.get("tags", source_fm.get("tags", [])),
                        tc.get("importance", source_fm.get("importance", 0.7)),
                        tc["content"])

        # Add to index
        summary = generate_summary(tc["content"], tc.get("title", ""))
        _add_to_index(new_card_id, summary, fn,
                      tc.get("category", source_fm.get("category", "other")),
                      tc.get("tags", source_fm.get("tags", [])),
                      tc.get("importance", source_fm.get("importance", 0.7)),
                      project_root)

        new_files.append(fn)

    # Delete source card and remove from index
    source_path.unlink()
    if source_card_id:
        _remove_from_index([source_card_id], project_root)

    return {
        "source": source_file_name,
        "created": len(new_files),
        "new_files": new_files,
    }


def card_reorganize(source_file_names, target_cards, project_root=None):
    """Reorganization: regroup N cards into M cards.

    The LLM decides which cards to regroup and how many targets.
    target_cards format: same as card_fission

    Atomicity: create all new cards first, then delete old ones.
    """
    knowledge_dir = resolve_knowledge_dir(project_root)
    knowledge_dir.mkdir(parents=True, exist_ok=True)

    # Collect source card info
    source_card_ids = []
    for fn in source_file_names:
        source_path = knowledge_dir / fn
        if source_path.exists():
            fm = _parse_frontmatter(source_path)
            if fm and fm.get("card_id"):
                source_card_ids.append(fm["card_id"])

    # Create all new cards first (atomicity)
    new_files = []

    for tc in target_cards:
        fn = tc.get("file_name", _generate_file_name(tc["content"], tc.get("category", "other")))
        if not fn.endswith('.md'):
            fn += '.md'

        new_card_id = str(uuid.uuid4())

        card_path = knowledge_dir / fn
        _write_card_file(card_path, new_card_id,
                        tc.get("title", fn.replace('.md', '').replace('-', ' ').title()),
                        tc.get("category", "other"),
                        tc.get("tags", []),
                        tc.get("importance", 0.7),
                        tc["content"])

        # Add to index
        summary = generate_summary(tc["content"], tc.get("title", ""))
        _add_to_index(new_card_id, summary, fn,
                      tc.get("category", "other"),
                      tc.get("tags", []),
                      tc.get("importance", 0.7),
                      project_root)

        new_files.append(fn)

    # Delete all source cards and remove from index
    for fn in source_file_names:
        source_path = knowledge_dir / fn
        if source_path.exists():
            source_path.unlink()

    _remove_from_index(source_card_ids, project_root)

    return {
        "sources": source_file_names,
        "created": len(new_files),
        "new_files": new_files,
    }


# ============================================================================
# Index Management
# ============================================================================

def rebuild_index(project_root=None):
    """Rebuild the entire vector index from card files."""
    import pyarrow as pa

    knowledge_dir = resolve_knowledge_dir(project_root)
    db = get_db(project_root)

    # Drop existing card_index table
    if CARD_INDEX_TABLE in db.table_names():
        db.drop_table(CARD_INDEX_TABLE)

    if not knowledge_dir.exists():
        return {"total_cards": 0, "indexed": 0, "errors": 0, "error_files": []}

    card_files = sorted(knowledge_dir.glob("*.md"))
    total = len(card_files)
    indexed = 0
    errors = 0
    error_files = []

    if total == 0:
        return {"total_cards": 0, "indexed": 0, "errors": 0, "error_files": []}

    # Create table fresh and batch insert
    table = _get_or_create_card_index_table(project_root)

    for card_path in card_files:
        try:
            fm = _parse_frontmatter(card_path)
            if not fm:
                errors += 1
                error_files.append(card_path.name)
                continue

            body = _get_card_body(card_path)
            card_id = fm.get("card_id", str(uuid.uuid4()))
            title = fm.get("title", card_path.stem)
            category = fm.get("category", "other")
            tags = fm.get("tags", [])
            importance = fm.get("importance", 0.7)
            created_at = fm.get("created_at", "")
            updated_at = fm.get("updated_at", "")

            summary = generate_summary(body, title)
            vector = get_embedding(summary)

            data = pa.table({
                "card_id": [card_id],
                "summary": [summary],
                "vector": [vector],
                "file_name": [card_path.name],
                "category": [category],
                "tags": [tags],
                "importance": [importance],
                "created_at": [created_at],
                "updated_at": [updated_at],
            })
            table.add(data)
            indexed += 1
        except Exception as e:
            errors += 1
            error_files.append(f"{card_path.name}: {str(e)}")

    return {
        "total_cards": total,
        "indexed": indexed,
        "errors": errors,
        "error_files": error_files[:20],
    }


# ============================================================================
# Statistics and Maintenance
# ============================================================================

def card_stats(project_root=None):
    """Card system statistics including orphan detection."""
    knowledge_dir = resolve_knowledge_dir(project_root)

    # Count card files
    card_files = list(knowledge_dir.glob("*.md")) if knowledge_dir.exists() else []
    card_file_names = {cf.name for cf in card_files}
    total_cards = len(card_files)

    # Count index entries
    try:
        table = _get_or_create_card_index_table(project_root)
        df = table.to_pandas()
        index_entries = len(df)
        indexed_file_names = set(df["file_name"].tolist()) if index_entries > 0 else set()

        # Category breakdown
        by_category = df["category"].value_counts().to_dict() if index_entries > 0 else {}
        avg_importance = float(df["importance"].mean()) if index_entries > 0 else 0.0
    except Exception:
        index_entries = 0
        indexed_file_names = set()
        by_category = {}
        avg_importance = 0.0

    # Orphan detection
    orphan_cards = len(card_file_names - indexed_file_names)  # Files without index
    orphan_index = len(indexed_file_names - card_file_names)  # Index without files

    return {
        "total_cards": total_cards,
        "index_entries": index_entries,
        "orphan_cards": orphan_cards,
        "orphan_index": orphan_index,
        "by_category": {str(k): int(v) for k, v in by_category.items()},
        "avg_importance": round(avg_importance, 3),
        "knowledge_dir": str(knowledge_dir),
        "index_dir": str(resolve_db_path(project_root)),
    }


def card_compact(max_age_days=90, min_importance=0.3, project_root=None, dry_run=False):
    """Remove old/low-importance cards (and their index entries)."""
    knowledge_dir = resolve_knowledge_dir(project_root)

    if not knowledge_dir.exists():
        return {"status": "done", "deleted": 0, "files": []}

    cutoff = datetime.now(timezone.utc) - __import__('datetime').timedelta(days=max_age_days)

    to_delete = []
    for card_path in sorted(knowledge_dir.glob("*.md")):
        fm = _parse_frontmatter(card_path)
        if not fm:
            continue

        importance = fm.get("importance", 0.7)
        updated_at = fm.get("updated_at", "")

        if importance >= min_importance:
            continue

        if updated_at:
            try:
                dt = datetime.fromisoformat(updated_at)
                if dt >= cutoff:
                    continue
            except (ValueError, TypeError):
                pass

        to_delete.append(card_path.name)

    if dry_run:
        return {"status": "dry_run", "would_delete": len(to_delete), "files": to_delete[:20]}

    if to_delete:
        result = card_delete(to_delete, project_root)
        return {"status": "done", "deleted": result["deleted"], "files": result["files"]}

    return {"status": "done", "deleted": 0, "files": []}


# ============================================================================
# Migration
# ============================================================================

def migrate_v4_to_v5(project_root=None, dry_run=False, group_threshold=3):
    """Migrate v4 LanceDB memories to v5 knowledge cards.

    Strategy:
      1. Read all rows from 'memories' table
      2. Group by category
      3. For each group: create one card file
      4. Build vector index for new cards
      5. Keep old 'memories' table intact
    """
    import lancedb as lancedb_mod

    db_path = resolve_db_path(project_root)
    if not db_path.exists():
        return {"status": "error", "message": "Database not found"}

    try:
        db = lancedb_mod.connect(str(db_path))
        if "memories" not in db.table_names():
            return {"status": "error", "message": "No 'memories' table found (already v5?)"}

        source_table = db.open_table("memories")
        df = source_table.to_pandas()

        if df.empty:
            return {"status": "done", "total_memories": 0, "cards_created": 0}

        total = len(df)

        # Group by category
        groups = df.groupby("category")
        cards_created = 0
        card_files = []

        for cat, group in groups:
            if len(group) == 0:
                continue

            # Build card content from grouped memories
            sections = []
            for i, (_, row) in enumerate(group.iterrows(), 1):
                text = str(row.get("text", ""))
                imp = row.get("importance", 0.5)
                sections.append(f"## Entry {i} (importance: {imp:.1f})\n\n{text}")

            content = "\n\n".join(sections)

            # Generate file name from category
            file_name = _slugify(cat) + ".md"
            title = cat.replace("_", " ").replace("-", " ").title()
            max_importance = float(group["importance"].max())

            if not dry_run:
                result = card_write(
                    content=content,
                    file_name=file_name,
                    title=title,
                    category=cat,
                    tags=[cat],
                    importance=max_importance,
                    project_root=project_root,
                )
                card_files.append(result["file_name"])

            cards_created += 1

        return {
            "status": "dry_run" if dry_run else "done",
            "total_memories": total,
            "cards_created": cards_created,
            "card_files": card_files,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def migrate_v3_to_v5(scope_filter=None, project_root=None, dry_run=False):
    """Migrate from memory-lancedb-pro (v3) directly to v5 cards."""
    import lancedb as lancedb_mod

    source_path = Path.home() / ".openclaw" / "memory" / "lancedb-pro"
    if not source_path.exists():
        return {"status": "error", "message": f"Source DB not found: {source_path}"}

    try:
        source_db = lancedb_mod.connect(str(source_path))
        source_tables = [t["name"] for t in source_db.list_tables()]
        if "memories" not in source_tables:
            return {"status": "error", "message": "No 'memories' table in source DB"}

        source_table = source_db.open_table("memories")
        df = source_table.to_pandas()

        if scope_filter:
            df = df[df["scope"].str.contains(scope_filter, na=False)]

        total = len(df)
        cards_created = 0
        card_files = []

        # Group by category
        groups = df.groupby("category")

        for cat, group in groups:
            if len(group) == 0:
                continue

            sections = []
            for i, (_, row) in enumerate(group.iterrows(), 1):
                text = str(row.get("text", ""))
                imp = row.get("importance", 0.5)
                sections.append(f"## Entry {i} (importance: {imp:.1f})\n\n{text}")

            content = "\n\n".join(sections)
            file_name = _slugify(cat) + ".md"
            title = cat.replace("_", " ").replace("-", " ").title()
            max_importance = float(group["importance"].max())

            if not dry_run:
                result = card_write(
                    content=content,
                    file_name=file_name,
                    title=title,
                    category=cat,
                    tags=[cat],
                    importance=max_importance,
                    project_root=project_root,
                )
                card_files.append(result["file_name"])

            cards_created += 1

        return {
            "status": "dry_run" if dry_run else "done",
            "total_memories": total,
            "cards_created": cards_created,
            "card_files": card_files,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}
