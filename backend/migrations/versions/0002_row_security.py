"""Database roles and row-level security.

sentinel_tenant sees organisation rows through the policies below. sentinel_identity serves sign-in,
platform administration and the queue, and has no privilege on documents, chats or incidents.
The application signs in as the account in DATABASE_URL, which may only switch to these two roles.
"""

from alembic import op
from sqlalchemy.engine import make_url

from app.core.config import get_settings

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION app_scope() RETURNS jsonb LANGUAGE sql STABLE AS
  $$ SELECT coalesce(nullif(current_setting('app.scope', true), ''), '{}')::jsonb $$;
CREATE FUNCTION app_tenant() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT (app_scope()->>'tenant_id')::uuid $$;
CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT (app_scope()->>'user_id')::uuid $$;
CREATE FUNCTION app_is(actor text) RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT coalesce(app_scope()->>'actor' = actor, false) $$;
CREATE FUNCTION app_all_departments() RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT coalesce((app_scope()->>'all_departments')::boolean, false) $$;
CREATE FUNCTION app_departments() RETURNS uuid[] LANGUAGE sql STABLE AS
  $$ SELECT coalesce(array_agg(d::uuid), '{}') FROM
     jsonb_array_elements_text(coalesce(app_scope()->'departments', '[]')) d $$;
CREATE FUNCTION app_level() RETURNS int LANGUAGE sql STABLE AS
  $$ SELECT coalesce((app_scope()->>'max_level')::int, 0) $$;
CREATE FUNCTION app_rank() RETURNS int LANGUAGE sql STABLE AS
  $$ SELECT CASE WHEN app_is('user') THEN coalesce((app_scope()->>'role_rank')::int, 0) ELSE 0 END $$;
CREATE FUNCTION app_org_admin() RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT app_rank() >= 3 AND app_all_departments() $$;
CREATE FUNCTION app_platform_approved() RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT app_is('platform') AND EXISTS (SELECT 1 FROM access_requests r
     WHERE r.tenant_id = app_tenant() AND r.platform_admin_id = app_user_id()
       AND r.status = 'approved' AND r.expires_at > now()) $$;
"""

SAME_TENANT = "tenant_id = (SELECT app_tenant())"
SYSTEM = "(SELECT app_is('system'))"
ORG_ADMIN = "(SELECT app_org_admin())"
RANK = "(SELECT app_rank())"
ALL_DEPARTMENTS = "(SELECT app_all_departments())"
MINE = "user_id = (SELECT app_user_id())"
IN_DEPARTMENT = f"({ALL_DEPARTMENTS} OR department_id = ANY((SELECT app_departments())::uuid[]))"
ADMIN_WRITE = f"{SAME_TENANT} AND ({SYSTEM} OR {ORG_ADMIN})"

# A document row: organisation-wide or granted department, within the level. Only Admins see rows that
# are not current; the services narrow that to organisation-wide Admins.
DOCUMENT_READ = (
    f"{SAME_TENANT} AND ({SYSTEM} OR (SELECT app_platform_approved()) OR ({RANK} >= 1"
    f" AND (department_id IS NULL OR {IN_DEPARTMENT})"
    f" AND access_level <= (SELECT app_level()) AND (is_current OR {RANK} >= 3)))"
)
DOCUMENT_WRITE = (
    f"{SAME_TENANT} AND ({SYSTEM} OR ({RANK} >= 3 AND access_level <= (SELECT app_level())"
    f" AND ({ALL_DEPARTMENTS} OR (department_id IS NOT NULL AND {IN_DEPARTMENT}))))"
)
CHAT_READ = (
    f"{SAME_TENANT} AND ({SYSTEM} OR (SELECT app_platform_approved()) OR ({RANK} >= 1 AND {MINE}))"
)
CHAT_WRITE = f"{SAME_TENANT} AND ({SYSTEM} OR ({RANK} >= 1 AND {MINE}))"
INCIDENT_MINE = f"({RANK} >= 1 AND reporter_id = (SELECT app_user_id()))"
INCIDENT_SCOPE = (
    f"({ORG_ADMIN} OR (department_id IS NOT NULL AND {IN_DEPARTMENT}))"
)
ANYONE = f"{SAME_TENANT}"

# table: {command: condition}. "write" means insert, update and delete.
TENANT_POLICIES: dict[str, dict[str, str]] = {
    "tenants": {"select": "id = (SELECT app_tenant())", "update": f"id = (SELECT app_tenant()) AND ({SYSTEM} OR {ORG_ADMIN})"},
    "tenant_settings": {"select": ANYONE, "update": ADMIN_WRITE},
    "users": {"select": ANYONE, "update": ADMIN_WRITE},
    "departments": {"select": ANYONE, "write": ADMIN_WRITE},
    "categories": {"select": ANYONE, "write": ADMIN_WRITE},
    "user_departments": {"select": ANYONE, "write": ADMIN_WRITE},
    "approved_contacts": {"select": ANYONE, "write": ADMIN_WRITE},
    "policy_documents": {"select": DOCUMENT_READ, "write": DOCUMENT_WRITE},
    "document_chunks": {"select": DOCUMENT_READ, "write": DOCUMENT_WRITE},
    "cloud_costs": {
        "select": f"{SAME_TENANT} AND ({SYSTEM} OR ({RANK} >= 2 AND {IN_DEPARTMENT}))",
        "write": f"{SAME_TENANT} AND {SYSTEM}",
    },
    "security_incidents": {
        "select": f"{SAME_TENANT} AND ({SYSTEM} OR {INCIDENT_MINE} OR ({RANK} >= 2 AND status <> 'draft' AND {INCIDENT_SCOPE}))",
        "insert": f"{SAME_TENANT} AND ({SYSTEM} OR ({INCIDENT_MINE} AND status = 'draft'))",
        "update": f"{SAME_TENANT} AND ({SYSTEM} OR {INCIDENT_MINE} OR ({RANK} >= 3 AND status <> 'draft' AND {INCIDENT_SCOPE}))",
        "delete": f"{SAME_TENANT} AND ({SYSTEM} OR ({INCIDENT_MINE} AND status = 'draft'))",
    },
    "security_audit_logs": {
        "select": f"{SAME_TENANT} AND ({SYSTEM} OR {ORG_ADMIN} OR ({RANK} >= 2 AND department_ids <> '{{}}'"
        f" AND ({ALL_DEPARTMENTS} OR department_ids && (SELECT app_departments())::uuid[])))",
        "insert": ANYONE,
        "delete": f"{SAME_TENANT} AND {SYSTEM}",
    },
    "audit_chain_heads": {"select": ANYONE, "insert": ANYONE, "update": ANYONE, "delete": f"{SAME_TENANT} AND {SYSTEM}"},
    "audit_checkpoints": {"select": f"{SAME_TENANT} AND {SYSTEM}", "insert": f"{SAME_TENANT} AND {SYSTEM}", "delete": f"{SAME_TENANT} AND {SYSTEM}"},
    "conversations": {"select": CHAT_READ, "write": CHAT_WRITE},
    "messages": {"select": CHAT_READ, "write": CHAT_WRITE},
    "usage_ledger": {"select": ANYONE, "insert": ANYONE, "update": ANYONE},
    "access_requests": {
        "select": f"{SAME_TENANT} AND ({SYSTEM} OR {ORG_ADMIN} OR (SELECT app_is('platform')))",
        "update": f"{SAME_TENANT} AND {ORG_ADMIN}",
        "delete": f"{SAME_TENANT} AND {SYSTEM}",
    },
    "jobs": {"select": ANYONE, "insert": ANYONE, "delete": f"{SAME_TENANT} AND {SYSTEM}"},
}

# What the sign-in and platform services may do. Documents, chats, incidents, costs and contacts are absent.
IDENTITY_GRANTS: dict[str, str] = {
    "accounts": "SELECT, INSERT, UPDATE, DELETE",
    "platform_admins": "SELECT, INSERT, UPDATE",
    "platform_audit_logs": "SELECT, INSERT",
    "platform_settings": "SELECT, INSERT, UPDATE",
    "tenants": "SELECT, INSERT, UPDATE, DELETE",
    "tenant_settings": "SELECT, INSERT, DELETE",
    "users": "SELECT, INSERT, UPDATE, DELETE",
    "departments": "SELECT, DELETE",
    "user_departments": "SELECT, INSERT, UPDATE, DELETE",
    "invites": "SELECT, INSERT, UPDATE, DELETE",
    "reset_tokens": "SELECT, INSERT, UPDATE, DELETE",
    "auth_sessions": "SELECT, INSERT, UPDATE, DELETE",
    "login_challenges": "SELECT, INSERT, UPDATE, DELETE",
    "access_requests": "SELECT, INSERT, DELETE",
    "jobs": "SELECT, INSERT, UPDATE, DELETE",
    "rate_events": "SELECT, INSERT, DELETE",
    "usage_ledger": "SELECT, UPDATE",
    "security_audit_logs": "INSERT",
    "audit_chain_heads": "SELECT, INSERT, UPDATE, DELETE",
}


def _expand(rules: dict[str, str]) -> dict[str, str]:
    expanded = {k: v for k, v in rules.items() if k != "write"}
    if "write" in rules:
        expanded |= {cmd: rules["write"] for cmd in ("insert", "update", "delete")}
    return expanded


def upgrade() -> None:
    connection = op.get_bind()
    url = make_url(get_settings().database_url)
    login = url.username or ""
    owner = connection.exec_driver_sql("SELECT current_user").scalar_one()
    database = connection.exec_driver_sql("SELECT current_database()").scalar_one()
    if login == owner:
        raise RuntimeError("DATABASE_URL must not use the account that owns the tables (MIGRATION_DATABASE_URL).")
    quote = connection.dialect.identifier_preparer.quote_identifier
    password = (url.password or "").replace("'", "''")

    def run(sql: str) -> None:
        connection.exec_driver_sql(sql)

    def role_exists(name: str) -> bool:
        return bool(connection.exec_driver_sql("SELECT 1 FROM pg_roles WHERE rolname = $1", (name,)).scalar())

    for role in ("sentinel_tenant", "sentinel_identity"):
        if not role_exists(role):
            run(f"CREATE ROLE {role} NOLOGIN")
    if not role_exists(login):
        run(f"CREATE ROLE {quote(login)} LOGIN NOINHERIT PASSWORD '{password}'")
    run(f"GRANT CONNECT ON DATABASE {quote(database)} TO {quote(login)}")
    run(f"GRANT sentinel_tenant, sentinel_identity TO {quote(login)} WITH INHERIT FALSE, SET TRUE")
    run("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    run(f"GRANT USAGE ON SCHEMA public TO {quote(login)}, sentinel_tenant, sentinel_identity")

    for statement in FUNCTIONS.split(";\n"):
        if statement.strip():
            run(statement)

    for table in sorted(set(TENANT_POLICIES) | set(IDENTITY_GRANTS) | {"platform_settings"}):
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    for table, rules in TENANT_POLICIES.items():
        for command, condition in _expand(rules).items():
            clauses = {
                "select": f"USING ({condition})",
                "delete": f"USING ({condition})",
                "insert": f"WITH CHECK ({condition})",
                "update": f"USING ({condition}) WITH CHECK ({condition})",
            }[command]
            run(f"CREATE POLICY tenant_{command} ON {table} FOR {command} TO sentinel_tenant {clauses}")
            columns = "(status, export_key, updated_at)" if (table, command) == ("tenants", "update") else ""
            run(f"GRANT {command} {columns} ON {table} TO sentinel_tenant")

    for table, commands in IDENTITY_GRANTS.items():
        run(f"CREATE POLICY identity_all ON {table} TO sentinel_identity USING (true) WITH CHECK (true)")
        run(f"GRANT {commands} ON {table} TO sentinel_identity")
    run("GRANT USAGE ON SEQUENCE rate_events_id_seq TO sentinel_identity")

    run("CREATE POLICY tenant_select ON platform_settings FOR SELECT TO sentinel_tenant USING (true)")
    run("GRANT SELECT ON platform_settings TO sentinel_tenant")

    # Row security hides other organisations, but the platform cap needs the OpenAI total of all of them.
    run(
        "CREATE FUNCTION platform_spend_since(since timestamptz) RETURNS numeric LANGUAGE sql STABLE"
        " SECURITY DEFINER SET search_path = public, pg_temp AS"
        " $$ SELECT coalesce(sum(cost), 0) FROM usage_ledger"
        " WHERE created_at >= since AND provider = 'openai' $$"
    )
    run(f"GRANT sentinel_identity TO {quote(owner)} WITH INHERIT FALSE, SET TRUE")
    run("GRANT CREATE ON SCHEMA public TO sentinel_identity")
    run("ALTER FUNCTION platform_spend_since(timestamptz) OWNER TO sentinel_identity")
    run("REVOKE CREATE ON SCHEMA public FROM sentinel_identity")
    run("SET LOCAL ROLE sentinel_identity")
    run("REVOKE ALL ON FUNCTION platform_spend_since(timestamptz) FROM PUBLIC")
    run("GRANT EXECUTE ON FUNCTION platform_spend_since(timestamptz) TO sentinel_tenant, sentinel_identity")
    run("RESET ROLE")

    run("ALTER TABLE platform_settings NO FORCE ROW LEVEL SECURITY")
    run("INSERT INTO platform_settings (id, monthly_cap_usd) VALUES (1, 25)")
    run("ALTER TABLE platform_settings FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("DROP FUNCTION platform_spend_since(timestamptz)")
    rows = connection.exec_driver_sql(
        "SELECT tablename, policyname FROM pg_policies WHERE schemaname = 'public'"
    ).all()
    for table, policy in rows:
        connection.exec_driver_sql(f"DROP POLICY {policy} ON {table}")
    for table in sorted(set(TENANT_POLICIES) | set(IDENTITY_GRANTS)):
        connection.exec_driver_sql(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        connection.exec_driver_sql(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        connection.exec_driver_sql(f"REVOKE ALL ON {table} FROM sentinel_tenant, sentinel_identity")
    connection.exec_driver_sql("DELETE FROM platform_settings")
    for name, args in (
        ("app_platform_approved", ""), ("app_org_admin", ""), ("app_rank", ""), ("app_level", ""),
        ("app_departments", ""), ("app_all_departments", ""), ("app_is", "text"), ("app_user_id", ""),
        ("app_tenant", ""), ("app_scope", ""),
    ):
        connection.exec_driver_sql(f"DROP FUNCTION {name}({args})")
