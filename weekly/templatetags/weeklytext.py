from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def bullets(text: str):
    """Plain text to HTML: lines starting with '- ' or '* ' become a list, other lines paragraphs."""
    out, items = [], []

    def flush():
        if items:
            out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for line in (text or "").splitlines():
        s = line.strip()
        if s[:2] in ("- ", "* "):
            items.append(escape(s[2:]))
        elif s:
            flush()
            out.append(f"<p>{escape(s)}</p>")
        else:
            flush()
    flush()
    return mark_safe("".join(out))
