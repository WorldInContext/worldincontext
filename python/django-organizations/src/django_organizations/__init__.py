"""Organizations of any country, whose facts change over time and come from several sources.

Models live in ``django_organizations.models`` because Django only allows importing them once
the app registry is ready.
"""

__version__ = "0.1.0"

#: Version of the persisted SQL contract (see contracts/organizations), not of this package.
SCHEMA_CONTRACT_VERSION = 1

__all__ = ["SCHEMA_CONTRACT_VERSION"]
