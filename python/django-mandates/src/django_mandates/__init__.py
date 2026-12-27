"""Who held which office and when, with sources and history, for Django.

Models live in ``django_mandates.models`` because Django only allows importing
them once the app registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/mandates), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
