"""Abstracts from arXiv and Hugging Face keep their LaTeX (\\textbf{E}xploration, $\\sim$2x): show it as text."""

import re

from django import template

register = template.Library()

_WRAP = re.compile(r"\\(?:textbf|textit|emph|texttt|textsc|mathrm|mathbf|mathit|mathcal|text|underline)\s*\{([^{}]*)\}")
_SYMBOLS = {r"\times": "×", r"\sim": "~", r"\approx": "≈", r"\leq": "≤", r"\geq": "≥", r"\le": "≤", r"\ge": "≥",
            r"\rightarrow": "→", r"\to": "→", r"\pm": "±", r"\cdot": "·", r"\%": "%", r"\&": "&", r"\_": "_",
            r"\#": "#", r"\$": "$", r"\infty": "∞", r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\lambda": "λ",
            r"\mu": "μ", r"\sigma": "σ", r"\epsilon": "ε", r"\times10": "×10", r"\ldots": "…",
            r"\dots": "…"}
_SYM = re.compile("(?:" + "|".join(re.escape(k) for k in sorted(_SYMBOLS, key=len, reverse=True)) + r")(?![a-zA-Z])")


def detex(text: str) -> str:
    if not text or ("\\" not in text and "$" not in text):
        return text or ""
    for _ in range(3):
        text = _WRAP.sub(r"\1", text)
    text = _SYM.sub(lambda m: _SYMBOLS[m.group(0)], text)
    text = re.sub(r"(?<!\\)\$", "", text)  # math delimiters
    text = re.sub(r"\^\{([^{}]*)\}", r"^\1", text)
    text = re.sub(r"_\{([^{}]*)\}", r"_\1", text)
    return re.sub(r"[ \t]{2,}", " ", text)


register.filter("detex", detex)


@register.filter
def initials(name: str) -> str:
    """'Keunhong Park' -> 'KP'."""
    parts = [p for p in (name or "").replace("-", " ").split() if p[:1].isalpha()]
    return ((parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")) if parts else "?").upper()
