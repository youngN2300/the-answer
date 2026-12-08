from pydantic import BaseModel, ConfigDict


class CanonicalModel(BaseModel):
    """
    Base class for all canonical THE ANSWER data contracts.

    All canonical records:
    - Reject unexpected fields.
    - Are immutable after creation.
    - Strip whitespace from strings.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    schema_version: str = "1.0.0"
