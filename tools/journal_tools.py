"""
Voice Journal and Daily Reflection Companion Tool for Yum.
Appends reflections, thoughts, and mood logs to a structured notes/journal.md file.
"""

from datetime import datetime, timedelta
import re
from typing import Optional

from config import PROJECT_ROOT

JOURNAL_FILE = PROJECT_ROOT / "notes" / "journal.md"

_ENTRY_HEADER_RE = re.compile(
    r"^###\s+(\d{4}-\d{2}-\d{2})(?:\s+at\s+(\d{1,2}:\d{2}\s*(?:AM|PM)))?",
    re.IGNORECASE,
)


def add_journal_entry(content: str, mood: str = "good") -> str:
    """
    Record a personal thought, reflection, or daily recap in the journal.

    Args:
        content: The journal entry text (e.g. 'Finished the AI model training today, felt great!').
        mood: Current mood ('great', 'good', 'neutral', 'tired', 'frustrated').
    """
    clean_content = (content or "").strip().strip("\"'")
    if not clean_content:
        return "Please specify what you would like to write in your journal."

    clean_mood = mood.lower().strip() if mood else "good"
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%I:%M %p")

    JOURNAL_FILE.parent.mkdir(parents=True, exist_ok=True)

    header = f"\n### {date_str} at {time_str} (Mood: {clean_mood.capitalize()})\n"
    body = f"{clean_content}\n"

    try:
        if not JOURNAL_FILE.exists():
            with JOURNAL_FILE.open("w", encoding="utf-8") as f:
                f.write("# Yum Personal Journal\n")

        with JOURNAL_FILE.open("a", encoding="utf-8") as f:
            f.write(header + body)

        return f"Journal entry recorded for {time_str}. Mood logged as {clean_mood}."
    except Exception as e:
        return f"Error writing to journal: {e}"


def _entry_within_days(entry_block: str, now: datetime, days_count: int) -> bool:
    """Return True if a journal entry's timestamp falls within the last `days_count` days."""
    first_line = entry_block.splitlines()[0].strip() if entry_block else ""
    match = _ENTRY_HEADER_RE.match(first_line)
    if not match:
        return False

    date_part = match.group(1)
    time_part = match.group(2)
    try:
        if time_part:
            entry_dt = datetime.strptime(f"{date_part} {time_part.upper()}", "%Y-%m-%d %I:%M %p")
            return entry_dt >= (now - timedelta(days=days_count))
        entry_date = datetime.strptime(date_part, "%Y-%m-%d").date()
        cutoff_date = now.date() - timedelta(days=days_count - 1)
        return entry_date >= cutoff_date
    except ValueError:
        return False


def read_recent_journal(days: int = 3) -> str:
    """
    Read journal entries recorded within the last `days` days.

    Args:
        days: Number of recent days to inspect (clamped to 1..365).
    """
    if not JOURNAL_FILE.exists():
        return "No journal entries recorded yet."

    try:
        days_count = max(1, min(365, int(days)))
    except (TypeError, ValueError):
        days_count = 3

    try:
        with JOURNAL_FILE.open("r", encoding="utf-8") as f:
            lines = f.readlines()

        # Collect only real ### entry blocks (skip top-level '# Yum Personal Journal' preamble)
        entries = []
        current_entry: Optional[list[str]] = None
        for line in lines:
            if line.startswith("### "):
                if current_entry:
                    entries.append("".join(current_entry).strip())
                current_entry = [line]
            elif current_entry is not None:
                current_entry.append(line)
        if current_entry:
            entries.append("".join(current_entry).strip())

        if not entries:
            return "No journal entries recorded yet."

        now = datetime.now()
        recent = [e for e in entries if _entry_within_days(e, now, days_count)]
        if not recent:
            return f"No journal entries found in the last {days_count} day{'s' if days_count != 1 else ''}."

        return "Here are your recent journal entries:\n\n" + "\n\n---\n\n".join(recent)
    except Exception as e:
        return f"Error reading journal: {e}"
