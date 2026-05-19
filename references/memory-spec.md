# Knowledge Card Memory System Spec

> **Document Version**: v5.0
> **Scope**: Project-level knowledge card memory system for longhaul-harness Skill
> **Storage**: Flat markdown card files + LanceDB vector navigation index
> **Last Updated**: 2026-04-15

---

## 1. Design Principles

### 1.1 Core Changes (v4 -> v5)

| Dimension | v4 (Old) | v5 (New) |
|------|---------|---------|
| Storage Method | All content in LanceDB rows | Flat markdown card files (source of truth) |
| LanceDB Role | Primary storage + search | Navigation index only (summary + file_name) |
| Isolation Method | `scope` logical field | Directory-level (project's own .longhaul/memory/) |
| Git Tracking | Not trackable (binary LanceDB) | Card files are Git-trackable markdown |
| Organization | Fixed categories, no self-organization | Fission/Reorganization for organic grouping |
| Human Readability | Only via lhmem CLI | Direct file editing + lhmem CLI |

### 1.2 Why Cards + Index

1. **Git-trackable**: Card files are markdown, enabling version control and diffing
2. **Human-readable**: Developers can browse and edit cards directly
3. **Rebuildable index**: Vector index can be fully rebuilt from card files
4. **Self-organizing**: Fission and Reorganization primitives enable organic knowledge grouping
5. **Convergence**: Repeated fission-reorganization cycles converge to optimal grouping

### 1.3 Convergence Model

```
Initial state: Knowledge written freely as cards
    ↓
Fission: Semantically mixed cards split into focused cards
    ↓
Reorganization: Scattered cards on same topic regrouped
    ↓
Convergence: Through repeated cycles, grouping stabilizes
```

The system converges because:
- Fission reduces incoherence within individual cards
- Reorganization reduces scatter across related topics
- The LLM's semantic judgment drives both operations
- No mechanical rules (line count, header count) — pure semantic evaluation

---

## 2. Architecture

### 2.1 Storage Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Knowledge Card Memory System                  │
│                                                           │
│  ┌────────────────────────────────────────────────────┐  │
│  │  Knowledge Cards (Source of Truth)                  │  │
│  │  .longhaul/memory/knowledge/*.md                    │  │
│  │  - Flat directory, no subdirectories                │  │
│  │  - Each file = one coherent knowledge topic         │  │
│  │  - Git-trackable, human-readable                    │  │
│  └──────────────────────┬─────────────────────────────┘  │
│                         │ card_read / card_write           │
│  ┌──────────────────────▼─────────────────────────────┐  │
│  │  Vector Index (Navigation)                          │  │
│  │  .longhaul/memory/lancedb/card_index/               │  │
│  │  - card_id, summary, vector, file_name              │  │
│  │  - Used ONLY for semantic search                    │  │
│  │  - Fully rebuildable from card files                │  │
│  └────────────────────────────────────────────────────┘  │
│                                                           │
│  Operations: card_recall() → vector search → read card    │
└──────────────────────────────────────────────────────────┘
```

### 2.2 Card File Format

Each card is a markdown file with YAML frontmatter:

```markdown
---
card_id: "uuid-string"
title: "Authentication System"
category: "tech_decision"
tags: ["auth", "jwt", "session"]
importance: 0.85
created_at: "2026-04-15T10:30:00+00:00"
updated_at: "2026-04-15T14:20:00+00:00"
---

# Authentication System

## Decisions
- Using JWT tokens with RS256 signing
- Token expiry: 15min access, 7d refresh

## Known Issues
- Token revocation not yet implemented
```

**Frontmatter Fields:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `card_id` | string (UUID) | Yes | Unique ID linking to index |
| `title` | string | Yes | Human-readable title |
| `category` | string | Yes | One of: tech_decision, known_issue, code_pattern, progress_summary, working_memory, fact, preference, decision, other |
| `tags` | list[string] | Yes | Free-form tags (can be empty) |
| `importance` | float | Yes | 0.0 to 1.0 |
| `created_at` | string (ISO 8601) | Yes | Creation timestamp |
| `updated_at` | string (ISO 8601) | Yes | Last modification timestamp |

**File Naming Rules:**
- Lowercase alphanumeric + hyphens only
- Filename = core topic slug (e.g., `auth-system.md`)
- Max 80 characters (excluding `.md`)
- No subdirectories

### 2.3 Vector Index Schema

```python
card_index = pa.schema([
    pa.field("card_id",    pa.string()),               # UUID matching card file
    pa.field("summary",    pa.string()),               # Auto-generated for vectorization
    pa.field("vector",     pa.list_(pa.float32(), 1024)),  # Embedding of summary
    pa.field("file_name",  pa.string()),               # e.g. "auth.md" (no path)
    pa.field("category",   pa.string()),               # Same categories as cards
    pa.field("tags",       pa.list_(pa.string())),     # From frontmatter
    pa.field("importance", pa.float32()),              # 0.0-1.0
    pa.field("created_at", pa.string()),               # ISO 8601
    pa.field("updated_at", pa.string()),               # ISO 8601
])
```

### 2.4 Directory Structure

```
.longhaul/memory/
├── knowledge/              ← Flat card storage (Git-trackable)
│   ├── auth.md
│   ├── token.md
│   ├── login-flow.md
│   └── cache.md
└── lancedb/                ← Vector index (rebuildable, .gitignore)
    └── card_index/
```

---

## 3. Three Primitives

### 3.1 Write (Append/Create)

| Scenario | Action |
|----------|--------|
| New knowledge, no existing card | Create new card file + add index entry |
| Knowledge fits existing card | Append to card body + update index |
| Knowledge needs new card | Create new card file + add index entry |

```python
card_write(
    content="Finding content",
    file_name="auth.md",         # Optional, auto-generated if None
    title="Authentication",       # Optional, auto-generated if None
    category="tech_decision",
    tags=["auth", "jwt"],
    importance=0.85,
    append=False,                 # True = append to existing card
)
```

### 3.2 Fission (Split)

**Trigger**: A card's content is semantically mixed — the LLM judges that it covers multiple distinct topics that should be separate cards.

**Process**:
1. LLM analyzes card content and determines how to split
2. LLM calls `card_fission(source, targets)` with the split plan
3. Code executes: create N new cards → delete source → update index

```python
card_fission(
    source_file_name="auth.md",
    target_cards=[
        {"file_name": "auth-session.md", "content": "...", "category": "tech_decision", "tags": ["auth", "session"]},
        {"file_name": "auth-token.md", "content": "...", "category": "tech_decision", "tags": ["auth", "token"]},
    ]
)
```

**Atomicity**: New cards are created before the source is deleted, preventing data loss.

### 3.3 Reorganization (Regroup)

**Trigger**: Vector search returns many scattered high-score cards for a single query — the LLM judges they should be regrouped.

**Process**:
1. LLM identifies N scattered cards on related topics
2. LLM determines optimal M groups and their content
3. LLM calls `card_reorganize(sources, targets)`
4. Code executes: create M new cards → delete N sources → update index

```python
card_reorganize(
    source_file_names=["auth-session.md", "auth-token.md", "auth-bug-timeout.md", "login-flow.md"],
    target_cards=[
        {"file_name": "auth.md", "content": "...", "category": "tech_decision", "tags": ["auth"]},
        {"file_name": "login-flow.md", "content": "...", "category": "code_pattern", "tags": ["login", "flow"]},
        {"file_name": "token.md", "content": "...", "category": "tech_decision", "tags": ["token"]},
    ]
)
```

**Note**: M is NOT always 1. The LLM decides the optimal number of groups.

---

## 4. Recall Protocol

### 4.1 Standard Three-Pass Retrieval

```
Pass 1: Key Context
  card_recall(query="technical decisions and known issues", limit=3)

Pass 2: Recent Progress
  card_recall(query="recent progress and milestones", limit=3)

Pass 3: Current Task
  card_recall(query="{current_step_description}", limit=3)
```

### 4.2 Search Flow

```
Query text → Embed → Vector search on card_index → Get file_names → Read card files → Return with scores
```

Scoring: `0.7 * relevance + 0.1 * time_decay + 0.2 * importance`

---

## 5. Write Triggers

| Event | Category | Method |
|-------|----------|--------|
| Step completed | `progress_summary` | `card_write(append=True)` |
| Technical decision | `tech_decision` | `card_write()` |
| Bug encountered | `known_issue` | `card_write()` |
| Code convention | `code_pattern` | `card_write()` |
| Card too mixed | (same as source) | `card_fission()` |
| Search returns many scattered cards | (varies) | `card_reorganize()` |

---

## 6. CLI Reference

```bash
# Write a new card
lhmem.py write --text "Content" --category tech_decision --tag auth --importance 0.85

# Append to existing card
lhmem.py write --text "New finding" --file auth.md --append

# Recall (semantic search)
lhmem.py recall --query "authentication" --limit 5

# Read a specific card
lhmem.py read --file auth.md

# List cards
lhmem.py list --category tech_decision --tag auth

# Update card metadata
lhmem.py update --file auth.md --importance 0.9

# Delete cards
lhmem.py delete --file auth.md --confirm

# Fission (split)
lhmem.py fission --source auth.md --targets '[{"file_name":"auth-session.md","content":"...","category":"tech_decision","tags":["auth","session"],"importance":0.8}]'

# Reorganize (regroup)
lhmem.py reorganize --sources "a.md,b.md" --targets '[{"file_name":"combined.md","content":"...","category":"tech_decision","tags":["auth"],"importance":0.85}]'

# Rebuild vector index from card files
lhmem.py rebuild-index

# Statistics
lhmem.py stats

# Migrate from v4
lhmem.py migrate-v4 --dry-run
lhmem.py migrate-v4

# Migrate from v3 (memory-lancedb-pro)
lhmem.py migrate-v3 --scope-filter "project:" --dry-run

# Compact old/low-importance cards
lhmem.py compact --max-age-days 90 --min-importance 0.3 --dry-run
```

---

## 7. Migration

### 7.1 v4 -> v5

The `migrate_v4_to_v5()` function:
1. Reads all rows from the existing `memories` LanceDB table
2. Groups memories by category
3. Creates one card per category group (concatenating memory texts)
4. Builds vector index for new cards
5. Preserves original `memories` table for safety

After migration:
- Review created cards for coherence
- Run fission on cards with mixed topics
- Run reorganize on overlapping cards
- Delete old `memories` table manually when satisfied

### 7.2 v3 -> v5

Direct migration from memory-lancedb-pro:
1. Reads from `~/.openclaw/memory/lancedb-pro/`
2. Optional scope filter
3. Same grouping strategy as v4->v5
4. Preserves original data

### 7.3 Rollback

Since card files are new and old data is preserved:
1. Delete `knowledge/` directory
2. Drop `card_index` table
3. Original data remains intact

---

## 8. Configuration

Embedding API configuration (auto-detected by priority):

| Source | Configuration Method |
|--------|---------------------|
| Environment variable | `LONGHAUL_MEMORY_API_KEY=sk-xxx` |
| Global config | `~/.longhaul/config.json` → `embedding.api_key` |
| OpenClaw | `~/.openclaw/openclaw.json` → memory-lancedb-pro config |

---

## 9. Maintenance

### 9.1 Index Rebuild

If the vector index becomes stale (cards edited outside lhmem):
```bash
lhmem.py rebuild-index
```

This drops the existing index and rebuilds from all card files.

### 9.2 Compact

Remove old, low-importance cards:
```bash
lhmem.py compact --max-age-days 90 --min-importance 0.3 --dry-run
```

### 9.3 Integrity Check

`card_stats()` detects:
- `orphan_cards`: Card files without index entries
- `orphan_index`: Index entries without card files

Run `rebuild-index` to fix orphans.
