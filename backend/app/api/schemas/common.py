import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

Role = Literal["viewer", "analyst", "admin"]
Language = Literal["en", "hi", "ta"]
Severity = Literal["LOW", "MEDIUM", "HIGH"]
Playbook = Literal["hr_policy", "it_policy", "finops_ops", "security_incident", "general_policy"]
Email = Annotated[EmailStr, AfterValidator(lambda v: v.strip().lower())]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class RequestModel(BaseModel):
    """Unknown fields are refused, so a caller cannot slip in a role or organisation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(ResponseModel):
    message: str


class IdName(ResponseModel):
    id: uuid.UUID
    name: str


class NameRequest(RequestModel):
    name: Name
