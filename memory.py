"""
Persistent Memory Store for Yum.
Uses SQLite for local, file-based storage of conversations, facts, preferences, and summaries.
"""

import sqlite3
import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass
import numpy as np
import requests

from config import (
    MEMORY_DB_PATH,
    MAX_CONTEXT_FACTS,
    OLLAMA_EMBED_URL,
    OLLAMA_EMBED_MODEL,
    OLLAMA_URL,
    OLLAMA_FAST_MODEL,
    OLLAMA_KEEP_ALIVE,
    PROJECT_ROOT,
    LLM_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_BASE_URL,
)


# ============================================================
# DATA CLASSES
# ============================================================

@dataclass
class Conversation:
    id: int
    session_id: int
    timestamp: str
    user_text: str
    assistant_text: str


@dataclass
class Fact:
    id: int
    key: str
    value: str
    confidence: float
    source: str
    updated_at: str


@dataclass
class Preference:
    id: int
    key: str
    value: str
    category: str
    confidence: float
    updated_at: str


@dataclass
class Session:
    id: int
    started_at: str
    ended_at: Optional[str]
    summary: Optional[str]


@dataclass
class Summary:
    id: int
    period_start: str
    period_end: str
    summary_text: str


@dataclass
class SemanticMemory:
    id: int
    category: str
    text: str
    metadata: Dict[str, Any]
    similarity: float = 0.0
    created_at: str = ""


_EMBED_COOLDOWN_UNTIL = 0.0


GEMINI_EMBED_MODEL = "text-embedding-004"
GEMINI_EMBED_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_EMBED_MODEL}:embedContent"


def embed_backend() -> str:
    """Which embedding space is active. Vectors from different backends are not comparable."""
    if LLM_PROVIDER in ("gemini", "gemini_live") and GEMINI_API_KEY:
        return "gemini"
    return "ollama"


def get_embedding(text: str, timeout: float = 2.5) -> Optional[List[float]]:
    """Generate a 768-dim embedding: Gemini text-embedding-004 in Gemini modes, else Ollama nomic-embed-text on CPU.

    Never call while holding MemoryStore._lock (blocking network I/O).
    """
    global _EMBED_COOLDOWN_UNTIL
    if not text or not text.strip():
        return None
    if time.monotonic() < _EMBED_COOLDOWN_UNTIL:
        return None
    try:
        if embed_backend() == "gemini":
            resp = requests.post(
                GEMINI_EMBED_URL,
                headers={"x-goog-api-key": GEMINI_API_KEY},
                json={
                    "model": f"models/{GEMINI_EMBED_MODEL}",
                    "content": {"parts": [{"text": text.strip()[:2500]}]},
                },
                timeout=timeout,
            )
            if resp.status_code == 200:
                return (resp.json().get("embedding") or {}).get("values")
            return None
        resp = requests.post(
            OLLAMA_EMBED_URL,
            json={
                "model": OLLAMA_EMBED_MODEL,
                "prompt": text.strip()[:2500],
                "keep_alive": OLLAMA_KEEP_ALIVE,
                "options": {"num_gpu": 0},
            },
            proxies={"http": None, "https": None},
            timeout=timeout,
        )
        if resp.status_code == 200:
            return resp.json().get("embedding")
    except Exception as e:
        _EMBED_COOLDOWN_UNTIL = time.monotonic() + 60.0
        print(f"[MEMORY] Embedding generation skipped/timed out (pausing 60s): {e}")
    return None


def generate_summary_via_llm(conversation_text: str) -> Optional[str]:
    """
    Use the fast LLM to generate a brief summary of a conversation block.
    Returns a 1-3 sentence summary or None on failure.
    """
    if not conversation_text or not conversation_text.strip():
        return None
    try:
        prompt_messages = [
            {
                "role": "system",
                "content": (
                    "You are a memory summarizer. Given a conversation between a user and Yum (an AI companion), "
                    "write a brief 1-3 sentence summary capturing: the user's name if mentioned, main topics discussed, "
                    "any personal facts shared, and key actions taken. Be concise and factual. "
                    "Do NOT use emojis or markdown. Write plain text only."
                ),
            },
            {
                "role": "user",
                "content": f"Summarize this conversation:\n\n{sanitize_text(conversation_text)[:3000]}",
            },
        ]
        content = ""
        if LLM_PROVIDER in ("gemini", "gemini_live") and GEMINI_API_KEY:
            resp = requests.post(
                GEMINI_BASE_URL,
                headers={"Authorization": f"Bearer {GEMINI_API_KEY}"},
                json={
                    "model": GEMINI_MODEL,
                    "messages": prompt_messages,
                },
                timeout=25,
            )
            if resp.status_code == 200:
                choices = resp.json().get("choices") or []
                if choices:
                    content = ((choices[0].get("message") or {}).get("content") or "").strip()
        else:
            # Use the generate endpoint for a simple one-shot call
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model": OLLAMA_FAST_MODEL,
                    "messages": prompt_messages,
                    "stream": False,
                    "think": False,
                    "keep_alive": OLLAMA_KEEP_ALIVE,
                    "options": {"num_ctx": 4096},
                },
                proxies={"http": None, "https": None},
                timeout=30,
            )
            if resp.status_code == 200:
                data = resp.json()
                content = data.get("message", {}).get("content", "").strip()
        if content:
            # Strip any thinking tags from models that use them
            import re
            content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
            if content and len(content) > 10:
                return content[:500]  # Cap summary length
        return None
    except Exception as e:
        print(f"[MEMORY] Summary generation error: {e}")
        return None


# ============================================================
# SECRET FILTERING
# ============================================================

SECRET_PATTERNS = [
    r"\bAIza[0-9A-Za-z_\-]{30,}",  # Google API key
    r"\bsk-[A-Za-z0-9_\-]{20,}",  # OpenAI-style key
    r"\bgh[pousr]_[A-Za-z0-9]{30,}",  # GitHub token
    r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",  # Slack token
    r"\bAKIA[0-9A-Z]{16}\b",  # AWS access key id
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]+PRIVATE KEY-----|$)",
    r"password\s*[=:]\s*\S+",
    r"api[_\s]?key\s*[=:]\s*\S+",
    r"secret\s*[=:]\s*\S+",
    r"token\s*[=:]\s*\S+",
    r"auth[_\s]?token\s*[=:]\s*\S+",
    r"access[_\s]?token\s*[=:]\s*\S+",
    r"bearer\s+[a-zA-Z0-9\._\-]+",
    r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b",  # credit card
    r"\b\d{3}-\d{2}-\d{4}\b",  # SSN
    r"private[_\s]?key\s*[=:]\s*\S+",
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----",
]


def contains_secret(text: str) -> bool:
    """Check if text contains potential secrets."""
    import re
    text_lower = text.lower()
    for pattern in SECRET_PATTERNS:
        if re.search(pattern, text_lower, re.IGNORECASE):
            return True
    return False


def sanitize_text(text: str) -> str:
    """Remove or redact potential secrets from text."""
    import re
    result = text
    for pattern in SECRET_PATTERNS:
        result = re.sub(pattern, "[REDACTED]", result, flags=re.IGNORECASE)
    return result


# ============================================================
# MEMORY STORE
# ============================================================

class MemoryStore:
    """SQLite-based persistent memory store for Yum."""

    def __init__(self, db_path: Path):
        self._db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA journal_mode = WAL")

                # Sessions table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        started_at TEXT NOT NULL,
                        ended_at TEXT,
                        summary TEXT
                    )
                """)

                # Conversations table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS conversations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id INTEGER NOT NULL,
                        timestamp TEXT NOT NULL,
                        user_text TEXT NOT NULL,
                        assistant_text TEXT NOT NULL,
                        FOREIGN KEY (session_id) REFERENCES sessions (id) ON DELETE CASCADE
                    )
                """)

                # Facts table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS facts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        key TEXT NOT NULL,
                        value TEXT NOT NULL,
                        confidence REAL NOT NULL DEFAULT 0.5,
                        source TEXT NOT NULL DEFAULT 'conversation',
                        updated_at TEXT NOT NULL,
                        UNIQUE(key)
                    )
                """)

                # Preferences table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS preferences (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        key TEXT NOT NULL,
                        value TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'general',
                        confidence REAL NOT NULL DEFAULT 0.5,
                        updated_at TEXT NOT NULL,
                        UNIQUE(key)
                    )
                """)

                # Summaries table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS summaries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        period_start TEXT NOT NULL,
                        period_end TEXT NOT NULL,
                        summary_text TEXT NOT NULL
                    )
                """)

                # Semantic vector memories table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS semantic_memories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        category TEXT NOT NULL DEFAULT 'concept',
                        text TEXT NOT NULL,
                        metadata TEXT,
                        embedding TEXT,
                        created_at TEXT NOT NULL
                    )
                """)

                # Metadata table for self-study progress tracking
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS metadata (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                """)

                # Indexes for performance
                conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_session ON conversations(session_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_timestamp ON conversations(timestamp)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_facts_key ON facts(key)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_preferences_key ON preferences(key)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_summaries_period ON summaries(period_start, period_end)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_semantic_category ON semantic_memories(category)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_semantic_created ON semantic_memories(created_at)")

                # Embedding backend tag (vectors from different backends are not comparable)
                try:
                    conn.execute("ALTER TABLE semantic_memories ADD COLUMN embed_model TEXT")
                except sqlite3.OperationalError:
                    pass  # column already exists

                conn.commit()
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # METADATA (key-value store for internal state)
    # -------------------------------------------------------------------------

    def get_metadata(self, key: str) -> Optional[str]:
        """Get a metadata value."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                row = conn.execute(
                    "SELECT value FROM metadata WHERE key = ?", (key,)
                ).fetchone()
                return row[0] if row else None
            finally:
                conn.close()

    def set_metadata(self, key: str, value: str) -> None:
        """Set a metadata value (insert or replace)."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
                    (key, value)
                )
                conn.commit()
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # SESSIONS
    # -------------------------------------------------------------------------

    def create_session(self) -> int:
        """Create a new session and return its ID."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                cursor = conn.execute(
                    "INSERT INTO sessions (started_at) VALUES (?)",
                    (datetime.now().isoformat(),)
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

    def end_session(self, session_id: int, summary: Optional[str] = None) -> bool:
        """End a session with optional summary."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                if summary:
                    conn.execute(
                        "UPDATE sessions SET ended_at = ?, summary = ? WHERE id = ?",
                        (datetime.now().isoformat(), summary, session_id)
                    )
                else:
                    conn.execute(
                        "UPDATE sessions SET ended_at = ? WHERE id = ?",
                        (datetime.now().isoformat(), session_id)
                    )
                conn.commit()
                return conn.total_changes > 0
            finally:
                conn.close()

    def get_session(self, session_id: int) -> Optional[Session]:
        """Get session by ID."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT id, started_at, ended_at, summary FROM sessions WHERE id = ?",
                    (session_id,)
                ).fetchone()
                if row:
                    return Session(
                        id=row["id"],
                        started_at=row["started_at"],
                        ended_at=row["ended_at"],
                        summary=row["summary"],
                    )
                return None
            finally:
                conn.close()

    def get_latest_session(self) -> Optional[Session]:
        """Get the most recent session."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT id, started_at, ended_at, summary FROM sessions ORDER BY started_at DESC LIMIT 1"
                ).fetchone()
                if row:
                    return Session(
                        id=row["id"],
                        started_at=row["started_at"],
                        ended_at=row["ended_at"],
                        summary=row["summary"],
                    )
                return None
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # CONVERSATIONS
    # -------------------------------------------------------------------------

    def save_conversation(self, session_id: int, user_text: str, assistant_text: str) -> int:
        """Save a conversation exchange (secrets redacted)."""
        user_text = sanitize_text(user_text)
        assistant_text = sanitize_text(assistant_text)
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                cursor = conn.execute(
                    "INSERT INTO conversations (session_id, timestamp, user_text, assistant_text) VALUES (?, ?, ?, ?)",
                    (session_id, datetime.now().isoformat(), user_text, assistant_text)
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

    def get_recent_conversations(self, session_id: int, limit: int = 10) -> List[Conversation]:
        """Get recent conversations for a session."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, session_id, timestamp, user_text, assistant_text FROM conversations WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                    (session_id, limit)
                ).fetchall()
                return [
                    Conversation(
                        id=row["id"],
                        session_id=row["session_id"],
                        timestamp=row["timestamp"],
                        user_text=row["user_text"],
                        assistant_text=row["assistant_text"],
                    )
                    for row in reversed(rows)  # Return in chronological order
                ]
            finally:
                conn.close()

    def get_conversation_count(self, session_id: int) -> int:
        """Get total conversation count for a session."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM conversations WHERE session_id = ?",
                    (session_id,)
                ).fetchone()
                return row[0] if row else 0
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # FACTS
    # -------------------------------------------------------------------------

    _MULTI_VALUE_KEYS = {"user_likes", "user_dislikes", "user_interest"}

    def save_fact(self, key: str, value: str, confidence: float = 0.5, source: str = "conversation") -> bool:
        """Save or update a fact. Higher confidence overrides lower."""
        if contains_secret(value):
            return False

        value = sanitize_text(value)
        confidence = max(0.0, min(1.0, confidence))
        now = datetime.now().isoformat()

        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                # Check existing fact
                existing = conn.execute(
                    "SELECT confidence, value FROM facts WHERE key = ?", (key,)
                ).fetchone()

                if existing and key in self._MULTI_VALUE_KEYS:
                    # Accumulate list-like facts (likes/dislikes/interests) instead of overwriting
                    items = [v.strip() for v in existing[1].split(",") if v.strip()]
                    if value.lower() not in (i.lower() for i in items):
                        items.append(value)
                    value = ", ".join(items[-15:])
                    confidence = max(confidence, existing[0])

                if existing:
                    existing_confidence = existing[0]
                    if confidence >= existing_confidence:
                        conn.execute(
                            "UPDATE facts SET value = ?, confidence = ?, source = ?, updated_at = ? WHERE key = ?",
                            (value, confidence, source, now, key)
                        )
                        conn.commit()
                        return True
                    return False  # Don't override with lower confidence
                else:
                    conn.execute(
                        "INSERT INTO facts (key, value, confidence, source, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (key, value, confidence, source, now)
                    )
                    conn.commit()
                    return True
            except sqlite3.IntegrityError:
                return False
            finally:
                conn.close()

    def get_fact(self, key: str) -> Optional[Fact]:
        """Get a fact by key."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT id, key, value, confidence, source, updated_at FROM facts WHERE key = ?",
                    (key,)
                ).fetchone()
                if row:
                    return Fact(
                        id=row["id"],
                        key=row["key"],
                        value=row["value"],
                        confidence=row["confidence"],
                        source=row["source"],
                        updated_at=row["updated_at"],
                    )
                return None
            finally:
                conn.close()

    def get_all_facts(self, min_confidence: float = 0.0) -> List[Fact]:
        """Get all facts above minimum confidence."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, key, value, confidence, source, updated_at FROM facts WHERE confidence >= ? ORDER BY confidence DESC, updated_at DESC",
                    (min_confidence,)
                ).fetchall()
                return [
                    Fact(
                        id=row["id"],
                        key=row["key"],
                        value=row["value"],
                        confidence=row["confidence"],
                        source=row["source"],
                        updated_at=row["updated_at"],
                    )
                    for row in rows
                ]
            finally:
                conn.close()

    def delete_fact(self, key: str) -> bool:
        """Delete a fact."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                conn.execute("DELETE FROM facts WHERE key = ?", (key,))
                conn.commit()
                return conn.total_changes > 0
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # PREFERENCES
    # -------------------------------------------------------------------------

    def save_preference(self, key: str, value: str, category: str = "general", confidence: float = 0.5) -> bool:
        """Save or update a preference."""
        if contains_secret(value):
            return False

        value = sanitize_text(value)
        confidence = max(0.0, min(1.0, confidence))
        now = datetime.now().isoformat()

        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                existing = conn.execute(
                    "SELECT confidence FROM preferences WHERE key = ?", (key,)
                ).fetchone()

                if existing:
                    existing_confidence = existing[0]
                    if confidence >= existing_confidence:
                        conn.execute(
                            "UPDATE preferences SET value = ?, category = ?, confidence = ?, updated_at = ? WHERE key = ?",
                            (value, category, confidence, now, key)
                        )
                        conn.commit()
                        return True
                    return False
                else:
                    conn.execute(
                        "INSERT INTO preferences (key, value, category, confidence, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (key, value, category, confidence, now)
                    )
                    conn.commit()
                    return True
            except sqlite3.IntegrityError:
                return False
            finally:
                conn.close()

    def get_preference(self, key: str) -> Optional[Preference]:
        """Get a preference by key."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT id, key, value, category, confidence, updated_at FROM preferences WHERE key = ?",
                    (key,)
                ).fetchone()
                if row:
                    return Preference(
                        id=row["id"],
                        key=row["key"],
                        value=row["value"],
                        category=row["category"],
                        confidence=row["confidence"],
                        updated_at=row["updated_at"],
                    )
                return None
            finally:
                conn.close()

    def get_all_preferences(self, min_confidence: float = 0.0) -> List[Preference]:
        """Get all preferences above minimum confidence."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, key, value, category, confidence, updated_at FROM preferences WHERE confidence >= ? ORDER BY confidence DESC, updated_at DESC",
                    (min_confidence,)
                ).fetchall()
                return [
                    Preference(
                        id=row["id"],
                        key=row["key"],
                        value=row["value"],
                        category=row["category"],
                        confidence=row["confidence"],
                        updated_at=row["updated_at"],
                    )
                    for row in rows
                ]
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # SUMMARIES
    # -------------------------------------------------------------------------

    def save_summary(self, period_start: str, period_end: str, summary_text: str) -> int:
        """Save a conversation summary (secrets redacted)."""
        summary_text = sanitize_text(summary_text)
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                cursor = conn.execute(
                    "INSERT INTO summaries (period_start, period_end, summary_text) VALUES (?, ?, ?)",
                    (period_start, period_end, summary_text)
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

    def get_latest_summary(self) -> Optional[Summary]:
        """Get the most recent summary."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT id, period_start, period_end, summary_text FROM summaries ORDER BY period_end DESC LIMIT 1"
                ).fetchone()
                if row:
                    return Summary(
                        id=row["id"],
                        period_start=row["period_start"],
                        period_end=row["period_end"],
                        summary_text=row["summary_text"],
                    )
                return None
            finally:
                conn.close()

    def get_summaries_in_range(self, start: str, end: str) -> List[Summary]:
        """Get summaries within a time range."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, period_start, period_end, summary_text FROM summaries WHERE period_start >= ? AND period_end <= ? ORDER BY period_end DESC",
                    (start, end)
                ).fetchall()
                return [
                    Summary(
                        id=row["id"],
                        period_start=row["period_start"],
                        period_end=row["period_end"],
                        summary_text=row["summary_text"],
                    )
                    for row in rows
                ]
            finally:
                conn.close()

    # -------------------------------------------------------------------------
    # CONTEXT BUILDING
    # -------------------------------------------------------------------------

    def build_context(
        self,
        session_id: int,
        max_facts: int = 20,
        max_conversations: int = 5,
        query: Optional[str] = None,
    ) -> str:
        """
        Build a clean, minimal context string for LLM injection.
        Only includes high-confidence user facts, preferences, and high-similarity semantic notes.
        Does NOT duplicate recent conversation history (already passed in messages).
        """
        parts = []

        # Relevant facts (high confidence only)
        facts = self.get_all_facts(min_confidence=0.7)[:max_facts]
        if facts:
            fact_lines = [f"- {f.key}: {f.value}" for f in facts]
            parts.append("KNOWN FACTS ABOUT THE USER (silent background reference only):\n" + "\n".join(fact_lines))

        # Preferences
        prefs = self.get_all_preferences(min_confidence=0.5)
        if prefs:
            pref_lines = [f"- {p.key}: {p.value} ({p.category})" for p in prefs]
            parts.append("USER PREFERENCES:\n" + "\n".join(pref_lines))

        # Semantic memories (only query Ollama embeddings if semantic rows actually exist)
        if query and len(query.strip()) > 8:
            semantic_matches = self.search_semantic_memories(query, top_k=2, min_score=0.65, timeout=1.5)
            if semantic_matches:
                sem_lines = [f"- [{m['category'].upper()}] {m['text']}" for m in semantic_matches]
                parts.append("RELEVANT NOTES:\n" + "\n".join(sem_lines))

        return "\n\n".join(parts) if parts else "No relevant memory context."

    def get_session_id_for_context(self) -> int:
        """Get an active recent session ID, closing stale orphaned sessions automatically."""
        latest = self.get_latest_session()
        if latest and latest.ended_at is None:
            # Determine last known activity timestamp in this open session
            last_ts_str = latest.started_at
            recent = self.get_recent_conversations(latest.id, limit=1)
            if recent:
                last_ts_str = recent[-1].timestamp
            try:
                last_dt = datetime.fromisoformat(last_ts_str)
                age_hours = (datetime.now() - last_dt).total_seconds() / 3600.0
            except Exception:
                age_hours = 999.0

            if age_hours < 4.0:
                return latest.id

            # Close abandoned open session cleanly without blocking startup on an LLM call
            conv_count = self.get_conversation_count(latest.id)
            fallback_summary = (
                f"Session auto-closed after {conv_count} exchanges."
                if conv_count > 0
                else "Empty session closed automatically."
            )
            self.end_session(latest.id, fallback_summary)
        return self.create_session()

    # -------------------------------------------------------------------------
    # SEMANTIC VECTOR MEMORY & REFLECTION
    # -------------------------------------------------------------------------

    def save_semantic_memory(
        self,
        text: str,
        category: str = "concept",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[int]:
        """Generate vector embedding and save memory to SQLite."""
        if not text or not text.strip() or contains_secret(text):
            return None
        clean_text = sanitize_text(text.strip())
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                if conn.execute(
                    "SELECT id FROM semantic_memories WHERE text = ?", (clean_text,)
                ).fetchone():
                    return None
            finally:
                conn.close()

        # Network call outside the lock. A failed/timed-out embedding stays NULL and is
        # retried later by backfill_embeddings() instead of being poisoned forever.
        backend = embed_backend()
        emb = get_embedding(clean_text, timeout=10.0)
        emb_json = json.dumps(emb) if emb else None
        meta_json = json.dumps(metadata or {})
        now = datetime.now().isoformat()

        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                if conn.execute(
                    "SELECT id FROM semantic_memories WHERE text = ?", (clean_text,)
                ).fetchone():
                    return None
                cursor = conn.execute(
                    "INSERT INTO semantic_memories (category, text, metadata, embedding, created_at, embed_model) VALUES (?, ?, ?, ?, ?, ?)",
                    (category, clean_text, meta_json, emb_json, now, backend if emb_json else None)
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

    def backfill_embeddings(self, limit: int = 10) -> int:
        """Retry embeddings for rows saved while the embedder was unavailable (NULL embedding)."""
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            try:
                rows = conn.execute(
                    "SELECT id, text FROM semantic_memories WHERE embedding IS NULL ORDER BY id DESC LIMIT ?",
                    (limit,)
                ).fetchall()
            finally:
                conn.close()

        done = 0
        for row_id, row_text in rows:
            backend = embed_backend()
            emb = get_embedding(row_text, timeout=5.0)
            if not emb:
                break  # embedder still down/cooling off; try again next cycle
            with self._lock:
                conn = sqlite3.connect(self._db_path)
                try:
                    conn.execute(
                        "UPDATE semantic_memories SET embedding = ?, embed_model = ? WHERE id = ? AND embedding IS NULL",
                        (json.dumps(emb), backend, row_id)
                    )
                    conn.commit()
                    done += 1
                finally:
                    conn.close()
        return done

    def search_semantic_memories(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.40,
        category: Optional[str] = None,
        timeout: float = 2.0,
    ) -> List[Dict[str, Any]]:
        """Search memories semantically (Gemini or Ollama embeddings) using cosine similarity."""
        backend = embed_backend()
        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                # Legacy rows (NULL embed_model) were produced by Ollama
                sql = (
                    "SELECT id, category, text, metadata, embedding, created_at FROM semantic_memories "
                    "WHERE embedding IS NOT NULL AND COALESCE(embed_model, 'ollama') = ?"
                )
                params: list = [backend]
                if category:
                    sql += " AND category = ?"
                    params.append(category)
                rows = conn.execute(sql, params).fetchall()
            finally:
                conn.close()

        if not rows:
            return []

        query_emb = get_embedding(query, timeout=timeout)
        if not query_emb:
            return []

        q_vec = np.array(query_emb, dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm == 0.0:
            return []

        scored_results = []
        for row in rows:
            try:
                emb_list = json.loads(row["embedding"])
                r_vec = np.array(emb_list, dtype=np.float32)
                r_norm = float(np.linalg.norm(r_vec))
                if r_norm == 0.0:
                    continue
                score = float(np.dot(q_vec, r_vec) / (q_norm * r_norm))
                if score >= min_score:
                    meta = json.loads(row["metadata"]) if row["metadata"] else {}
                    scored_results.append({
                        "id": row["id"],
                        "category": row["category"],
                        "text": row["text"],
                        "metadata": meta,
                        "similarity": round(score, 4),
                        "created_at": row["created_at"],
                    })
            except Exception:
                continue

        scored_results.sort(key=lambda x: x["similarity"], reverse=True)
        return scored_results[:top_k]

    def reflect_and_grow(self) -> int:
        """
        Autonomous background study loop ('Dreaming' / Reflection):
        1. Indexes any notes in the project notes/ directory.
        2. Reviews NEW conversations since last study (tracked via metadata).
        3. Extracts facts and genuine ideas from user messages only.
        4. Generates conversation summaries for unprocessed sessions.
        Returns the number of new memories added.
        """
        new_count = 0

        # 0. Retry embeddings that failed earlier (network I/O happens outside the DB lock)
        try:
            self.backfill_embeddings()
        except Exception as e:
            print(f"[MEMORY] Embedding backfill error: {e}")

        # 1. Check notes directory
        notes_dir = PROJECT_ROOT / "notes"
        if notes_dir.is_dir():
            for note_file in notes_dir.glob("*.md"):
                try:
                    content = note_file.read_text(encoding="utf-8")
                    if content.strip():
                        sections = [s.strip() for s in content.split("###") if len(s.strip()) > 10]
                        for sec in sections:
                            mem_id = self.save_semantic_memory(
                                text=f"Note [{note_file.stem}]: {sec}",
                                category="note",
                                metadata={"file": note_file.name},
                            )
                            if mem_id:
                                new_count += 1
                except Exception as e:
                    print(f"[MEMORY] Note indexing error: {e}")

        # 2. Get only NEW conversations since last study cycle
        last_processed_id = int(self.get_metadata("last_study_conv_id") or "0")

        with self._lock:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, session_id, user_text, assistant_text FROM conversations WHERE id > ? ORDER BY id ASC LIMIT 50",
                    (last_processed_id,)
                ).fetchall()
            finally:
                conn.close()

        if not rows:
            return new_count  # Nothing new to process

        max_id_seen = last_processed_id
        summary_conversations = []  # Collect for summary generation

        for row in rows:
            conv_id = row["id"]
            u_text = row["user_text"].strip()
            a_text = row["assistant_text"].strip()

            if conv_id > max_id_seen:
                max_id_seen = conv_id

            # Extract facts from USER messages only
            facts = self.extract_facts_from_text(u_text)
            for f in facts:
                saved = self.save_fact(f["key"], f["value"], confidence=f["confidence"], source=f["source"])
                if saved:
                    mem_id = self.save_semantic_memory(
                        text=f"{f['key'].replace('_', ' ').title()}: {f['value']}",
                        category="fact",
                        metadata={"source": "conversation", "conv_id": conv_id},
                    )
                    if mem_id:
                        new_count += 1

            # Detect genuine ideas and opinions (NOT commands)
            u_lower = u_text.lower()
            is_command = any(cmd in u_lower for cmd in [
                "open ", "close ", "play ", "search ", "set ", "cancel ",
                "what time", "what date", "what day",
                "i want you to", "can you ", "could you ",
            ])

            if not is_command:
                idea_markers = ["i think", "what if", "i believe", "in my opinion", "my idea"]
                if any(marker in u_lower for marker in idea_markers):
                    mem_id = self.save_semantic_memory(
                        text=f"User opinion: {u_text}",
                        category="idea",
                        metadata={"conv_id": conv_id},
                    )
                    if mem_id:
                        new_count += 1

            summary_conversations.append(f"User: {u_text}\nYum: {a_text}")

        # 3. Generate a summary if we have enough new conversations
        if len(summary_conversations) >= 5:
            conv_block = "\n\n".join(summary_conversations[:20])
            summary = generate_summary_via_llm(conv_block)
            if summary:
                now = datetime.now().isoformat()
                self.save_summary(now, now, summary)
                print(f"[SELF-STUDY] Generated conversation summary: {summary[:80]}...")
                new_count += 1

        # 4. Track progress so we don't reprocess these conversations
        if max_id_seen > last_processed_id:
            self.set_metadata("last_study_conv_id", str(max_id_seen))

        return new_count

    # -------------------------------------------------------------------------
    # EXTRACTION HELPERS
    # -------------------------------------------------------------------------

    # Command verbs that indicate requests, NOT personal facts
    _COMMAND_STARTS = {
        "open", "close", "play", "search", "find", "show", "tell", "explain",
        "set", "cancel", "list", "read", "check", "look", "go", "run",
        "stop", "pause", "skip", "turn", "switch", "help", "research",
    }

    def extract_facts_from_text(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract personal facts from USER text. Accepts plain text or a "User: ... / Yum: ..."
        transcript (only the User lines are used; Yum lines are never mined for facts).
        Returns list of dicts with keys: key, value, confidence, source.
        """
        import re
        lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
        if not any(re.match(r"^(?:user|yum)\s*:", l, re.IGNORECASE) for l in lines):
            return self._extract_facts_from_line(text or "")
        facts: List[Dict[str, Any]] = []
        speaker_is_user = False
        for l in lines:
            m = re.match(r"^(user|yum)\s*:\s*(.*)$", l, re.IGNORECASE)
            if m:
                speaker_is_user = m.group(1).lower() == "user"
                l = m.group(2)
            if speaker_is_user and l:
                facts.extend(self._extract_facts_from_line(l))
        return facts

    def _extract_facts_from_line(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract personal facts from a single USER utterance using precise patterns.
        Only extracts genuine personal information, not questions or commands.
        """
        import re
        facts = []
        clean = text.strip()

        # Skip empty, questions, or very short text
        if not clean or clean.endswith("?") or len(clean) < 5:
            return facts

        # Skip if it starts with a command verb
        first_word = clean.split()[0].lower().rstrip(",.!")
        if first_word in self._COMMAND_STARTS:
            return facts

        # Skip lines starting with "I want you to" — those are commands
        if re.match(r'^i\s+want\s+you\s+to\b', clean, re.IGNORECASE):
            return facts

        if re.search(r'\b(?:i\s+want\s+you\s+to|can\s+you|could\s+you|open\s+\w+|and\s+write|and\s+type|in\s+it)\b', clean, re.IGNORECASE):
            return facts

        # Personal fact patterns — each tuple: (pattern, key_template, value_group, confidence)
        # key_template can use {1} for group 1, or be a static string
        personal_patterns = [
            # Name patterns
            (r"(?:my\s+name\s+is|i'?m\s+called|call\s+me)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", "user_name", 1, 0.9),
            (r"^i'?m\s+([A-Z][a-z]+)(?:[.!,]|\s*$)", "user_name", 1, 0.7),

            # Age
            (r"i(?:'m|\s+am)\s+(\d{1,2})\s*(?:years?\s*old)?", "user_age", 1, 0.8),

            # Location
            (r"i(?:'m|\s+am)\s+from\s+(.+?)(?:[.!,]|$)", "user_location", 1, 0.8),
            (r"i\s+live\s+in\s+(.+?)(?:[.!,]|$)", "user_location", 1, 0.8),

            # Work / Study
            (r"i\s+work\s+(?:at|for)\s+(.+?)(?:[.!,]|$)", "user_workplace", 1, 0.7),
            (r"i(?:'m|\s+am)\s+a\s+(\w+(?:\s+\w+){0,3})\b", "user_role", 1, 0.6),
            (r"i\s+(?:study|am\s+studying|am\s+learning)\s+(.+?)(?:[.!,]|$)", "user_studying", 1, 0.7),
            (r"my\s+(?:job|work|profession)\s+is\s+(.+?)(?:[.!,]|$)", "user_job", 1, 0.7),

            # Favorites
            (r"my\s+fav(?:ou?rite)?\s+(\w+(?:\s+\w+){0,2})\s+is\s+(.{2,60})(?:[.!,]|$)", "favorite_{1}", 2, 0.7),

            # Possessions / attributes with "my X is Y" (limited value length)
            (r"my\s+(name|age|birthday|email|phone|language|country|city|pet|dog|cat|car)\s+is\s+(.{2,60})(?:[.!,]|$)", "user_{1}", 2, 0.7),

            # Preferences
            (r"i\s+prefer\s+(.{2,80})(?:[.!,]|$)", "preference", 1, 0.6),
            (r"i\s+(?:usually|always|mostly)\s+use\s+(.{2,60})(?:[.!,]|$)", "tool_preference", 1, 0.6),

            # Likes / Dislikes
            (r"i\s+(?:really\s+)?(?:like|love|enjoy)\s+(.{2,60})(?:[.!,]|$)", "user_likes", 1, 0.5),
            (r"i\s+(?:hate|dislike|can'?t\s+stand)\s+(.{2,60})(?:[.!,]|$)", "user_dislikes", 1, 0.5),

            # Interests
            (r"i(?:'m|\s+am)\s+interested\s+in\s+(.{2,80})(?:[.!,]|$)", "user_interest", 1, 0.6),
        ]

        for pattern, key_tmpl, value_group, confidence in personal_patterns:
            match = re.search(pattern, clean, re.IGNORECASE)
            if match:
                value = match.group(value_group).strip().rstrip(".,!")

                # Skip overly long values (not a fact, probably a sentence)
                if len(value) > 100:
                    continue

                # Build key — replace {1} with captured group 1 if present
                key = key_tmpl
                if "{1}" in key_tmpl and match.lastindex >= 1:
                    key = key_tmpl.replace("{1}", match.group(1).strip().lower().replace(" ", "_"))

                facts.append({
                    "key": key.lower().replace(" ", "_"),
                    "value": value,
                    "confidence": confidence,
                    "source": "extraction",
                })
                break  # One fact per line to avoid duplicates

        return facts


# ============================================================
# GLOBAL INSTANCE
# ============================================================

_memory_store: Optional[MemoryStore] = None


def get_memory_store() -> MemoryStore:
    """Get the global memory store instance."""
    global _memory_store
    if _memory_store is None:
        _memory_store = MemoryStore(MEMORY_DB_PATH)
    return _memory_store


def initialize_memory() -> bool:
    """Initialize the memory store."""
    try:
        get_memory_store()
        return True
    except Exception as e:
        print(f"Memory initialization failed: {e}")
        return False


def shutdown_memory() -> None:
    """Shutdown the memory store (placeholder for future cleanup)."""
    global _memory_store
    _memory_store = None