"""Explicit no-answer markers shared by AI marking and teacher confirmation."""
import re


def unanswered(value):
    text = str(value if value is not None else "").strip()
    return not text or bool(re.fullmatch(r"(?:××|XX|空白|未作答)[。.!！]?", text))
