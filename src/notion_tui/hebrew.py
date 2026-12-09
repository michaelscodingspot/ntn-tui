"""Hebrew keyboard layout: a key typed on the Hebrew layout → the key on the same spot of the
English layout, so the shortcuts work without switching layouts (as aerc and nvim do)."""

from __future__ import annotations

# Standard Hebrew layout (SI-1452): each Hebrew letter → the English letter on the same key.
LETTERS = dict(zip("קראטוןםפשדגכעיחלךזסבהנמצ", "ertyuiopasdfghjklzxcvbnm"))
# Punctuation keys Textual names by Unicode name: Hebrew `.` sits on the English `/` key,
# Hebrew `ת` on the `,` key (handled with the letters below).
NAMES = {"full_stop": "slash", "ת": "comma", "ף": "semicolon"}


def latin_key(key: str) -> str | None:
    """The English-layout key for a Hebrew-layout key name ("ח" → "j", "alt+ח" → "alt+j",
    "shift+ע" → "G"), or None when the key has nothing Hebrew in it."""
    *mods, base = key.split("+")
    if base in NAMES:
        base = NAMES[base]
    elif base in LETTERS:
        base = LETTERS[base]
        if "shift" in mods:  # Textual names a shifted letter by its capital
            mods.remove("shift")
            base = base.upper()
    else:
        return None
    return "+".join([*mods, base])


def latin_character(key: str) -> str | None:
    """The character a translated key types: itself for a plain letter, none with a modifier."""
    if "+" in key:
        return None
    return {"slash": "/", "comma": ",", "semicolon": ";"}.get(key, key)
