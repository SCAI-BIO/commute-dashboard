"""Exceptions raised by backend services."""


class PatientNotFoundError(LookupError):
    """Raised when a requested patient does not exist."""


class InvalidPatientDataError(ValueError):
    """Raised when patient data is invalid."""


class InvalidPatientFeatureUpdateError(ValueError):
    """Raised when a patient feature/demographic update is invalid.

    The patient update endpoint maps this to HTTP 400; patient create keeps
    its existing 422 validation behavior.
    """


class InvalidGeneticsDataError(ValueError):
    """Raised when a gene, allele, or drug cannot be interpreted."""
