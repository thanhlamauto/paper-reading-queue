from django import template

register = template.Library()


@register.filter
def get_item(mapping, key):
    return mapping.get(key)


@register.filter
def mmss(seconds):
    s = int(float(seconds or 0))
    return f"{s // 60}:{s % 60:02d}"
