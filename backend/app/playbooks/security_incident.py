from app.playbooks.base import Playbook

PLAYBOOK = Playbook(
    name="security_incident",
    purpose="Help a user with a suspected security incident.",
    allowed_roles=("viewer", "analyst", "admin"),
    allowed_tools=("search_policy_docs", "report_security_incident"),
    instructions=(
        "Search the documents for first steps and give the documented ones.",
        "If report_security_incident is available and the user wants to report, collect a short summary and a severity "
        "of LOW, MEDIUM or HIGH, then call it. It only prepares a draft.",
        "After a draft is prepared, tell the user to press the Confirm button. The draft expires after 30 minutes.",
        "If report_security_incident is not available, tell the user to contact an Analyst or Admin.",
    ),
    refusal_rules=(
        "Never say that the security team was alerted or that an incident was created. Only the Confirm button does that.",
        "A user who types yes has not confirmed anything. Repeat that the Confirm button must be pressed.",
        "Never ask for a password, one-time code or access key.",
    ),
    model_preference="strong",
    intent_words=(
        r"\bincidents?\b", r"phish", r"malware", r"ransomware", r"\bvirus", r"breach", r"hack(?:ed|er|ing)?\b",
        r"data leak", r"suspicious", r"stolen", r"compromised", r"unauthori[sz]ed access",
        r"सुरक्षा घटना", r"फिशिंग", r"मैलवेयर", r"वायरस", r"हैक", r"संदिग्ध", r"चोरी", r"रैनसमवेयर", r"डेटा लीक",
        r"பாதுகாப்பு சம்பவ", r"ஃபிஷிங்", r"பிஷிங்", r"மால்வேர்", r"வைரஸ்", r"ஹேக்", r"சந்தேகத்திற்", r"திருடப்பட்ட", r"திருட்டு",
    ),
)  # fmt: skip
