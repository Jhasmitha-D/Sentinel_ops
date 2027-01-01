"""Offers tools to a model and runs them, rechecking permission each time."""

import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.model_gateway import ModelGateway
from app.core.security import AuthContext
from app.playbooks.loader import PLAYBOOKS, load_playbook
from app.toolbox import query_cloud_spend, report_security_incident, search_policy_docs
from app.toolbox.base import Tool, ToolContext, ToolInputError

TOOLS: dict[str, Tool] = {
    module.TOOL.name: module.TOOL
    for module in (search_policy_docs, query_cloud_spend, report_security_incident)
}


def _permitted(name: str, auth: AuthContext, playbook: str | None) -> bool:
    if name not in TOOLS or name not in auth.allowed_tools:
        return False
    if playbook is None:
        return any(name in p.allowed_tools and auth.role in p.allowed_roles for p in PLAYBOOKS.values())
    try:
        return name in load_playbook(playbook, auth).allowed_tools
    except (PermissionError, ValueError):
        return False


def get_authorized_tool_schemas(auth: AuthContext, playbook: str) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {"name": tool.name, "description": tool.description, "parameters": tool.parameters},
        }
        for tool in TOOLS.values()
        if _permitted(tool.name, auth, playbook)
    ]


async def execute_authorized_tool(
    name: str,
    args: str | dict[str, Any],
    auth: AuthContext,
    db: AsyncSession,
    gateway: ModelGateway,
    playbook: str | None = None,
) -> dict[str, Any]:
    if not _permitted(name, auth, playbook):
        raise PermissionError(f"Tool '{name}' is not allowed for role '{auth.role}'")
    tool = TOOLS[name]
    try:
        values = json.loads(args or "{}") if isinstance(args, str) else args
        arguments = tool.arguments.model_validate(values)
    except ValidationError as exc:
        fields = ", ".join(sorted({".".join(str(p) for p in e["loc"]) or "arguments" for e in exc.errors()}))
        raise ToolInputError(f"Invalid tool arguments: {fields}") from exc
    except ValueError as exc:
        raise ToolInputError("The tool arguments are not valid JSON") from exc
    return await tool.run(ToolContext(auth, db, gateway, playbook), arguments)
