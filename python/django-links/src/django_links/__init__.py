"""Dated links between two parties, for Django on any database it supports.

Models live in ``django_links.models`` because Django only allows importing them once the app
registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/links), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
