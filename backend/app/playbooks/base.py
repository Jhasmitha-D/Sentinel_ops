"""The fields every playbook has."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Playbook:
    name: str
    purpose: str
    allowed_roles: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    instructions: tuple[str, ...]
    refusal_rules: tuple[str, ...]
    model_preference: str = "low"
    # Words that select this playbook, in every supported language.
    intent_words: tuple[str, ...] = ()
    # Answers must come from a tool, so the first round has to call one.
    requires_tool: bool = False
    # Search only documents whose category belongs to this playbook.
    own_documents_only: bool = False
