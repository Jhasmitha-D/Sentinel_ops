"""Search over the documents the signed-in user may read."""

from typing import Any

from pydantic import Field

from app.services.retrieval import search_chunks
from app.toolbox.base import Tool, ToolArguments, ToolContext


class SearchArguments(ToolArguments):
    query: str = Field(min_length=1, max_length=1000)
    category: str | None = Field(None, max_length=255)


async def run(context: ToolContext, arguments: SearchArguments) -> dict[str, Any]:
    matches = await search_chunks(
        context.db, context.auth, context.gateway, arguments.query, arguments.category, context.playbook
    )
    return {"matches": matches}


TOOL = Tool(
    name="search_policy_docs",
    description="Search the organisation's policy documents the user may read. Returns up to 5 passages.",
    arguments=SearchArguments,
    run=run,
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to look for, as a full question or phrase."},
            "category": {"type": "string", "description": "Optional document category name."},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
)
