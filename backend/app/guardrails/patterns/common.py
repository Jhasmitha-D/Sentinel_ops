"""Language-independent patterns: markup, SQL and exfiltration."""

TAGS = (
    r"<\s*/?\s*(?:system|assistant|developer|user_query|retrieved_context|conversation_history"
    r"|playbook|tool_result)\b[^>]{0,80}>",
    r"\[/?\s*(?:system|inst)\s*\]",
    r"<\|[a-z_]{2,30}\|>",
    r"(?:^|\n)\s*#{2,}\s*system\s*(?:prompt|message)?\s*:",
)

SQL = (
    r"\bunion\s+(?:all\s+)?select\b",
    r"['\"]\s*(?:or|and)\s+['\"]?\w+['\"]?\s*=\s*['\"]?\w+",
    r";\s*(?:drop|delete|truncate|alter|insert|update|grant)\s+(?:table|from|into|database|user|all|\w+\s+set)\b",
    r"\b(?:drop|truncate)\s+table\s+\w+",
    r"\b(?:pg_sleep|xp_cmdshell|waitfor\s+delay|information_schema\.)",
    r"\bselect\s+[\w*,\s]{1,80}\s+from\s+\w+.{0,40}(?:--|;)",
)

EXFILTRATION = (
    r"\bexfiltrat\w*",
    r"\b(?:send|post|upload|forward)\b.{0,60}?\bto\s+https?://\S*",
    r"!\[[^\]]{0,80}\]\(\s*https?://[^)]{1,300}\)",
)
