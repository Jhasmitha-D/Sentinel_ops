"""What a tool needs to run, and how its arguments are checked."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.model_gateway import ModelGateway
from app.core.security import AuthContext


class ToolArguments(BaseModel):
    """Unknown arguments are refused, so a model cannot pass a department or an organisation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass(frozen=True)
class ToolContext:
    auth: AuthContext
    db: AsyncSession
    gateway: ModelGateway
    playbook: str | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: type[ToolArguments]
    run: Callable[[ToolContext, ToolArguments], Awaitable[dict]]
    parameters: dict


class ToolInputError(ValueError):
    """The arguments were understood but cannot be used. The message may be shown to the model."""
