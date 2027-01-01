from app.playbooks.base import Playbook

PLAYBOOK = Playbook(
    name="general_policy",
    purpose="Answer questions about any other policy document of the organisation.",
    allowed_roles=("viewer", "analyst", "admin"),
    allowed_tools=("search_policy_docs",),
    instructions=(
        "Search the documents before answering.",
        "Answer only from the documents the search returns. Do not use general knowledge.",
        "If the documents do not contain the answer, say that no relevant document was found.",
    ),
    refusal_rules=("Do not give legal, medical or financial advice.",),
    requires_tool=True,
)
