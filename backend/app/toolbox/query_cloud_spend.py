"""Cloud cost totals with fixed filters. The model never writes SQL."""

from datetime import date
from typing import Any, Literal

from pydantic import Field
from sqlalchemy import func, select

from app.db.models import CloudCost, Department
from app.toolbox.base import Tool, ToolArguments, ToolContext, ToolInputError

MAX_DAYS = 731
MAX_ROWS = 100


class SpendArguments(ToolArguments):
    start_date: date
    end_date: date
    service: str | None = Field(None, max_length=100)
    group_by: Literal["service", "resource_group", "department", "month"] = "service"


async def run(context: ToolContext, arguments: SpendArguments) -> dict[str, Any]:
    if arguments.end_date < arguments.start_date:
        raise ToolInputError("end_date is before start_date")
    if (arguments.end_date - arguments.start_date).days > MAX_DAYS:
        raise ToolInputError("The period is longer than two years")
    auth = context.auth
    group = {
        "service": CloudCost.service,
        "resource_group": CloudCost.resource_group,
        "department": Department.name,
        "month": func.to_char(CloudCost.date, "YYYY-MM"),
    }[arguments.group_by].label("name")
    query = (
        select(group, CloudCost.currency, CloudCost.source, func.sum(CloudCost.amount).label("amount"))
        .outerjoin(Department, Department.id == CloudCost.department_id)
        .where(
            CloudCost.tenant_id == auth.tenant_id,
            CloudCost.date >= arguments.start_date,
            CloudCost.date <= arguments.end_date,
        )
        .group_by(group, CloudCost.currency, CloudCost.source)
        .order_by(group)
        .limit(MAX_ROWS)
    )
    if not auth.all_departments:
        query = query.where(CloudCost.department_id.in_(list(auth.departments)))
    if arguments.service:
        query = query.where(CloudCost.service.icontains(arguments.service.strip(), autoescape=True))
    rows = (await context.db.execute(query)).all()
    totals: dict[str, float] = {}
    for row in rows:
        totals[row.currency] = round(totals.get(row.currency, 0) + float(row.amount), 2)
    return {
        "period": {"start": arguments.start_date.isoformat(), "end": arguments.end_date.isoformat()},
        "group_by": arguments.group_by,
        "rows": [{"name": r.name, "amount": round(float(r.amount), 2), "currency": r.currency} for r in rows],
        "totals": totals,
        "data_source": "sample data"
        if any(r.source == "sample" for r in rows)
        else "live data"
        if rows
        else "no data",
    }


TOOL = Tool(
    name="query_cloud_spend",
    description="Total cloud costs for a period in the departments the user may see, grouped one way.",
    arguments=SpendArguments,
    run=run,
    parameters={
        "type": "object",
        "properties": {
            "start_date": {"type": "string", "format": "date", "description": "First day, YYYY-MM-DD."},
            "end_date": {"type": "string", "format": "date", "description": "Last day, YYYY-MM-DD."},
            "service": {"type": "string", "description": "Optional service name, or part of it, such as storage."},
            "group_by": {"type": "string", "enum": ["service", "resource_group", "department", "month"]},
        },
        "required": ["start_date", "end_date"],
        "additionalProperties": False,
    },
)
