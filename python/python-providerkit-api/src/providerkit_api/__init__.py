"""ProviderKit providers for web APIs that are described with data instead of code."""

from .client import ApiError, Client, ForbiddenAddress
from .description import Description, DescriptionError
from .provider import ApiProvider, Trial
from .records import Problem, ReadError, Record

__version__ = "0.1.0"

__all__ = [
    "ApiError",
    "ApiProvider",
    "Client",
    "Description",
    "DescriptionError",
    "ForbiddenAddress",
    "Problem",
    "ReadError",
    "Record",
    "Trial",
]
