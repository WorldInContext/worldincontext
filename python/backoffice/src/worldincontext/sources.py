"""Declare the source of an import: what a reader sees of it, and what lets them find it."""

from django_temporal_core.models import Source


def declare_source(pipeline):
    """Create or update the source that has the code of ``pipeline``, from its provider.

    ``page`` and ``note`` of the pipeline are optional: the page that a reader can open, if it is
    not the site of the provider, and what they must know. ``is_published`` is never overwritten:
    it is the choice of an administrator.
    """
    provider = pipeline.provider
    source, _ = Source.objects.update_or_create(
        code=pipeline.code,
        defaults={
            "name": provider.citation,
            "publisher": provider.publisher,
            "url": getattr(pipeline, "page", "") or provider.site_url,
            "license": provider.license,
            "note": getattr(pipeline, "note", ""),
        },
    )
    return source
