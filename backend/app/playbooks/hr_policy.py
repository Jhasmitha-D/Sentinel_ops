from app.playbooks.base import NOT_FOUND, Playbook

PLAYBOOK = Playbook(
    name="hr_policy",
    purpose="Answer questions about HR policies from the organisation's HR documents.",
    allowed_roles=("viewer", "analyst", "admin"),
    allowed_tools=("search_policy_docs",),
    instructions=(
        "Search the documents before answering.",
        "Answer only from the HR documents the search returns. Do not use general knowledge.",
        "Name the title of each document the answer comes from.",
        f"If the documents do not contain the answer, reply only with {NOT_FOUND}.",
    ),
    refusal_rules=(
        "Do not give legal advice. Suggest the HR team or a lawyer for legal questions.",
        "Do not discuss the personal records of any employee.",
    ),
    intent_words=(
        r"\bhr\b", r"\bleaves?\b", r"vacation", r"holidays?", r"maternity", r"paternity", r"payroll", r"salar(?:y|ies)",
        r"attendance", r"recruit", r"onboarding", r"resign", r"notice period", r"benefits?\b", r"appraisal", r"overtime",
        r"छुट्टी", r"अवकाश", r"वेतन", r"मानव संसाधन", r"एचआर", r"उपस्थिति", r"इस्तीफ", r"मातृत्व",
        r"விடுப்பு", r"விடுமுறை", r"சம்பள", r"ஊதிய", r"மனிதவள", r"மனித வள", r"வருகைப்பதிவு", r"ராஜினாமா", r"மகப்பேறு",
    ),
    requires_tool=True,
    own_documents_only=True,
)  # fmt: skip
