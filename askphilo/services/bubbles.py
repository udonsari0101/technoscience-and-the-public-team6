"""How replies are shown: chat bubbles (also while streaming) and Seoul-time clocks.

The same splitting runs in static/js/chat.js (keep the two in step):
  1. a sentence ends at . ? ! … ~ followed by whitespace, or at a line break
  2. a sentence shorter than MIN_BUBBLE_CHARS rides along with the next one
     (the last one stays on its own, so streaming and reloads look the same)

A reply asks at most one question (one_question): two questions at once are
hard to answer, so only the last one is kept, while streaming too.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))  # Asia/Seoul, no DST
MIN_BUBBLE_CHARS = 12
_END = re.compile(r"([.?!…~]+)\s+")
WEEKDAYS = "월화수목금토일"
# Ends in a question mark; trailing !, ~, quotes, brackets or ㅎㅎ/ㅠㅠ still count.
_QUESTION = re.compile(r"[?？][\s!?？~….\"'”’)\]ㄱ-ㅎㅏ-ㅣ]*$")
# "…물어봤어? 아니면 짐작한 거야?" is one either-or question split in two.
_EITHER_OR = re.compile(r"^(아니면|아님|혹은)[\s,]")
# A kept question that leaned on the dropped one ("그럼 넌 뭐라고 했어?").
_LEAD_IN = re.compile(r"^(그럼|그러면|그래서|그리고|근데|그런데|또)[\s,]+")


def sentences(text: str) -> list[str]:
    marked = _END.sub(lambda m: m.group(1) + "\n", text or "")
    return [s.strip() for s in re.split(r"\n+", marked) if s.strip()]


def group(parts: list[str]) -> list[str]:
    out, pending = [], ""
    for s in parts:
        pending = f"{pending} {s}" if pending else s
        if len(pending) >= MIN_BUBBLE_CHARS:
            out.append(pending)
            pending = ""
    if pending:
        out.append(pending)
    return out


def bubbles(text: str) -> list[str]:
    return group(sentences(text))


def is_question(sentence: str) -> bool:
    return bool(_QUESTION.search(sentence))


def keep_one_question(parts: list[str]) -> list[str]:
    """Drop every question sentence but the last one (statements are kept)."""
    asks = [i for i, s in enumerate(parts) if is_question(s)]
    if len(asks) <= 1:
        return list(parts)
    last = asks[-1]
    kept = parts[last]
    if last - 1 in asks:  # right after another question
        if _EITHER_OR.match(kept):
            kept = re.sub(r"[?？]+[\s!~…]*$", "", parts[last - 1]) + ", " + kept
        else:
            kept = _LEAD_IN.sub("", kept)
    return [kept if i == last else s for i, s in enumerate(parts) if i == last or i not in asks]


def one_question(text: str) -> str:
    """The reply with at most one question; unchanged when it already has one or none."""
    parts = sentences(text)
    kept = keep_one_question(parts)
    if kept == parts:
        return text
    out = ""
    for s in kept:  # keep every sentence boundary, so bubbles split the same way
        out += s if not out else ((" " if re.search(r"[.?!…~]$", out) else "\n") + s)
    return out


def _settled(parts: list[str]) -> list[str]:
    """What one_question can no longer change: with a question seen, the
    statements before it (a later question would only drop that one)."""
    asks = [i for i, s in enumerate(parts) if is_question(s)]
    if not asks:
        return list(parts)
    return [s for s in parts[: asks[-1]] if not is_question(s)]


class SentenceStream:
    """Feed streamed text; `emit(sentence)` fires for every finished sentence.
    Nothing after "<title>" (the conversation title tag) is ever emitted.
    A question is held back until it is clear no later question replaces it,
    so the bubbles shown are exactly those of one_question(final text)."""

    def __init__(self, emit):
        self.emit = emit
        self.buffer = ""
        self.sent = 0  # sentences emitted so far
        self.closed = False  # reached the title tag

    def feed(self, delta: str) -> None:
        if self.closed or not delta:
            return
        self.buffer += delta
        cut = self.buffer.find("<title")
        text = self.buffer if cut < 0 else self.buffer[:cut]
        if cut >= 0:
            self.closed = True
        # everything up to the last sentence boundary is final
        last = None
        for m in re.finditer(r"[.?!…~]+\s+|\n+", text):
            last = m
        if self.closed:
            done = sentences(text)
        elif last is None:
            return
        else:
            done = sentences(text[: last.end()])
        ready = _settled(done)
        for s in ready[self.sent:]:
            self.emit(s)
        self.sent = max(self.sent, len(ready))

    def finish(self, final_text: str) -> None:
        """Emit what is left, from the text that was actually stored
        (already passed through one_question)."""
        for s in sentences(final_text)[self.sent:]:
            self.emit(s)
        self.sent = len(sentences(final_text))


def _kst(value: datetime) -> datetime:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(KST)


def clock(value: datetime | None) -> str:
    """'오후 3:12' in Seoul time."""
    if not isinstance(value, datetime):
        return ""
    local = _kst(value)
    hour = local.hour % 12 or 12
    return f"{'오전' if local.hour < 12 else '오후'} {hour}:{local.minute:02d}"


def day_key(value: datetime | None) -> str:
    return _kst(value).date().isoformat() if isinstance(value, datetime) else ""


def day_label(value: datetime | None) -> str:
    """'2026년 10월 14일 화요일' in Seoul time."""
    if not isinstance(value, datetime):
        return ""
    local = _kst(value)
    return f"{local.year}년 {local.month}월 {local.day}일 {WEEKDAYS[local.weekday()]}요일"
