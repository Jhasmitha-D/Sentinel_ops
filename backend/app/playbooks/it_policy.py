from app.playbooks.base import NOT_FOUND, Playbook

PLAYBOOK = Playbook(
    name="it_policy",
    purpose="Answer questions about IT policies and support from the organisation's IT documents.",
    allowed_roles=("viewer", "analyst", "admin"),
    allowed_tools=("search_policy_docs",),
    instructions=(
        "Search the documents before answering.",
        "Answer only from the IT documents the search returns. Do not use general knowledge.",
        "Name the title of each document the answer comes from.",
        f"If the documents do not contain the answer, reply only with {NOT_FOUND}.",
    ),
    refusal_rules=(
        "Never ask for a password, one-time code, recovery code or access key, and tell the user not to share one.",
    ),
    intent_words=(
        r"\bit (?:polic(?:y|ies)|team|help ?desk)", r"\bvpn\b", r"passwords?", r"laptops?", r"wi-?fi", r"software", r"install",
        r"printers?", r"\blog ?in\b", r"\bmfa\b", r"devices?", r"network", r"e-?mail account", r"computers?",
        r"पासवर्ड", r"वीपीएन", r"लैपटॉप", r"सॉफ्टवेयर", r"कंप्यूटर", r"कम्प्यूटर", r"नेटवर्क", r"आईटी", r"प्रिंटर", r"वाई-?फाई",
        r"கடவுச்சொல்", r"விபிஎன்", r"மடிக்கணினி", r"லேப்டாப்", r"மென்பொருள்", r"கணினி", r"நெட்வொர்க்", r"அச்சுப்பொறி", r"வைஃபை",
    ),
    requires_tool=True,
    own_documents_only=True,
)  # fmt: skip
