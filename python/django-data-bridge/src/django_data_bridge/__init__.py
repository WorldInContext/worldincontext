"""Imports that run in the background, only record what changed, and can be explained.

Models live in ``django_data_bridge.models`` because Django only allows importing them once
the app registry is ready.
"""

from .pipelines import Pipeline, Sink, get_pipeline, get_pipelines, in_order

__version__ = "0.1.0"

__all__ = ["Pipeline", "Sink", "get_pipeline", "get_pipelines", "in_order"]
