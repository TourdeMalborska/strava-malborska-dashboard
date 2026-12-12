"""
Family setup: validation and code generation (no database access here).

After a parent authorizes a provider the app offers to create a family: a family
name plus 1..MAX_MEMBERS members, each with first name, last name and class
(e.g. "5K" = fifth grade, class K "Kaktusy"). Database writes live in
providers.create_family().
"""

import secrets
from typing import Any, Dict, List, Optional, Tuple

MAX_MEMBERS = 8
MAX_FAMILY_NAME_LEN = 50
MAX_NAME_LEN = 50
MAX_CLASS_LEN = 28

# PLACEHOLDER for the future class drop-down. While this is None the class is
# free text (max MAX_CLASS_LEN). To switch to a drop-down later, set it to the
# list of allowed classes, e.g. ["4K", "5K", "5L", ...]; family_page renders a
# <select> and clean_family_input() then only accepts values from the list.
CLASS_OPTIONS: Optional[List[str]] = None

# Unambiguous alphabet (no 0/O, 1/I/L) for the shareable family code.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LEN = 10


def new_family_code() -> str:
    """Random code stored in families.family_code (unique, not null)."""
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LEN))


def _text(value: Optional[str], max_len: int) -> Optional[str]:
    """Trim, collapse whitespace; None if empty, too long or has control/markup chars."""
    value = " ".join((value or "").split())
    if not value or len(value) > max_len:
        return None
    if any(ch in value for ch in "<>") or any(ord(ch) < 32 for ch in value):
        return None
    return value


def parse_family_form(form: Any, rows: int) -> Tuple[str, List[Dict[str, str]]]:
    """
    Read raw (untrimmed, unvalidated) values from the submitted form.
    Fields: family_name, and first_name_<i> / last_name_<i> / class_name_<i>
    for i = 1..rows. Returns (family_name, [{"first_name", "last_name",
    "class_name"}, ...]) with every row kept, including empty ones.
    """
    rows = max(1, min(int(rows), MAX_MEMBERS))
    members = []
    for i in range(1, rows + 1):
        members.append({
            "first_name": str(form.get(f"first_name_{i}") or ""),
            "last_name": str(form.get(f"last_name_{i}") or ""),
            "class_name": str(form.get(f"class_name_{i}") or ""),
        })
    return str(form.get("family_name") or ""), members


def clean_family_input(family_name: str, members: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
    """
    Validate a family submission. Completely empty member rows are ignored; a
    partly filled row makes the whole submission invalid. Returns
    {"family_name": str, "members": [...]} or None if invalid (no family name,
    no member, more than MAX_MEMBERS, or any field bad).
    """
    name = _text(family_name, MAX_FAMILY_NAME_LEN)
    if name is None:
        return None

    cleaned = []
    for m in members:
        raw = (m.get("first_name"), m.get("last_name"), m.get("class_name"))
        if not any((v or "").strip() for v in raw):
            continue  # untouched row
        first = _text(m.get("first_name"), MAX_NAME_LEN)
        last = _text(m.get("last_name"), MAX_NAME_LEN)
        klass = _text(m.get("class_name"), MAX_CLASS_LEN)
        if first is None or last is None or klass is None:
            return None
        if CLASS_OPTIONS is not None and klass not in CLASS_OPTIONS:
            return None
        cleaned.append({"first_name": first, "last_name": last, "class_name": klass})

    if not 1 <= len(cleaned) <= MAX_MEMBERS:
        return None
    return {"family_name": name, "members": cleaned}
