"""Prepares an incident draft. Only the Confirm button in the app turns a draft into an incident."""

from typing import Any, Literal

from pydantic import Field

from app.services import incidents
from app.toolbox.base import Tool, ToolArguments, ToolContext


class IncidentArguments(ToolArguments):
    summary: str = Field(min_length=5, max_length=2000)
    severity: Literal["LOW", "MEDIUM", "HIGH"]


async def run(context: ToolContext, arguments: IncidentArguments) -> dict[str, Any]:
    # create_draft rechecks the organisation's incident roles and applies the output checks.
    draft = await incidents.create_draft(context.db, context.auth, arguments.summary, arguments.severity)
    return {
        "draft": draft,
        "status": "draft only, not reported",
        "next_step": "The user must press the Confirm button. Nobody has been alerted.",
    }


TOOL = Tool(
    name="report_security_incident",
    description="Prepare a security incident draft for the user to confirm with a button. It does not alert anyone.",
    arguments=IncidentArguments,
    run=run,
    parameters={
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                "maxLength": 2000,
                "description": "What happened, when and what is affected.",
            },
            "severity": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
        },
        "required": ["summary", "severity"],
        "additionalProperties": False,
    },
)
