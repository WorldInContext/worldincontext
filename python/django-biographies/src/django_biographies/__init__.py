"""Known people and the steps of their lives, for Django on any database it supports.

Models live in ``django_biographies.models`` because Django only allows importing them once the app
registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/biographies), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
