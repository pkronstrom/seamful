"""What a SQL statement in the code writes, the same in every language."""

import re

CHANGES = re.compile(r"\s*(INSERT|UPDATE|DELETE|REPLACE|CREATE|ALTER)\b", re.I)
# the table each statement of a text writes: `INSERT OR IGNORE INTO main."t"` names t
_TABLE = re.compile(
    r"(?:^|;)\s*(?:(?:INSERT(?:\s+OR\s+\w+)?|REPLACE)\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM"
    r"|(?:CREATE|ALTER)\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?)\s+([\w.\"`'\[\]]+)(?![\w{])",
    re.I,
)


def writes(text: str) -> bool:
    """Whether a statement changes what is stored."""
    return bool(CHANGES.match(text))


def tables(text: str) -> list[str]:
    """The table each statement of the text writes, without quotes or a schema before a dot."""
    return [re.sub(r"[\"`'\[\]]", "", table).rpartition(".")[2] for table in _TABLE.findall(text)]


def written(line: int, text: str) -> list[tuple[int, str]]:
    """(line, table) for each table a statement on that line writes; one with "" for a
    statement that writes and names none; none for one that does not write."""
    return [(line, table) for table in dict.fromkeys(tables(text) or [""])] if writes(text) else []
