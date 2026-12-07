from django import template

from experiments.charts import fmt

register = template.Library()


@register.filter
def num(v):
    """A metric value with up to 4 significant digits, the way the charts label it."""
    try:
        return fmt(float(v))
    except (TypeError, ValueError):
        return v
