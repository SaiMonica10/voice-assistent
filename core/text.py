"""core/text.py — make model output safe to speak aloud and show in the UI."""

import re


def clean_reply(text: str | None) -> str:
    """Remove markdown so the voice doesn't read symbols aloud."""
    if not text:
        return ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)          # leaked reasoning
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)                    # code blocks
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)                           # **bold**
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", text)     # *italic*
    text = re.sub(r"`([^`]*)`", r"\1", text)                                  # `code`
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)                      # [link](url)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)          # # headers
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", text, flags=re.MULTILINE)   # list markers
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
