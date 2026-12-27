from django.dispatch import Signal

#: Sent after the commit of ``Dataset.replace_coverage()``, with ``dataset`` and ``using``.
coverage_replaced = Signal()
