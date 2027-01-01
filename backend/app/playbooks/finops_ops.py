from app.playbooks.base import Playbook

PLAYBOOK = Playbook(
    name="finops_ops",
    purpose="Analyse the organisation's cloud spending.",
    allowed_roles=("analyst", "admin"),
    allowed_tools=("query_cloud_spend", "search_policy_docs"),
    instructions=(
        "Get figures with query_cloud_spend. Use only figures that a tool returned; never estimate or invent one.",
        "State the period and the currency with every figure.",
        "When the tool marks data as sample, say clearly that the figures are sample data.",
    ),
    refusal_rules=("Do not show spending of departments that the tool did not return.",),
    model_preference="low",
    intent_words=(
        r"\bcosts?\b", r"\bspen(?:d|t|ding)\b", r"budgets?", r"billing", r"\bbills?\b", r"finops", r"expens(?:e|es|ive)",
        r"लागत", r"खर्च", r"व्यय", r"बजट", r"बिल", r"फिनऑप्स",
        r"செலவ", r"செலவு", r"பட்ஜெட்", r"வரவு செலவு", r"கட்டண", r"பில்",
    ),
    requires_tool=True,
)  # fmt: skip
