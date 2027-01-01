import uuid

import pytest

from app.core.config import get_settings
from app.services import malware, storage
from tests.ai_fixtures import add_document, chunks, document, events, retry_jobs, run_jobs, spent, upload
from tests.test_extraction import DOCX, EICAR, docx_bytes, fake_clamd, scanned_pdf


async def search(gateway, session_for, member, query="annual leave days"):
    from app.toolbox.registry import execute_authorized_tool

    async with session_for(member) as db:
        args = {"query": query}
        return (await execute_authorized_tool("search_policy_docs", args, member.auth, db, gateway))[
            "matches"
        ]


@pytest.fixture
async def admin(org):
    return await org.member("admin", all_departments=True, primary="HR")


async def test_upload_is_processed_by_a_job(ai, org, admin, client_for, gateway, session_for):
    client = client_for(admin)
    response = await upload(client, org)
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert await search(gateway, session_for, admin) == []
    await run_jobs(org.id)
    row = (await client.get("/api/documents")).json()[0]
    assert (row["status"], row["scan_status"], row["category_name"], row["department_name"]) == (
        "ready",
        "not_scanned",
        "HR",
        "HR",
    )
    match = (await search(gateway, session_for, admin))[0]
    assert set(match) == {"chunk_id", "content", "title", "version"}
    assert match["content"].startswith("Annual leave")
    assert await events(org, "DOCUMENT_UPLOADED") == 1


@pytest.mark.parametrize("name", ["word", "scan"])
async def test_word_and_scanned_pdf(ai, org, admin, client_for, gateway, session_for, name):
    files = {
        "word": ("policy.docx", docx_bytes(), DOCX),
        "scan": ("scan.pdf", scanned_pdf(), "application/pdf"),
    }
    await add_document(client_for(admin), org, file=files[name])
    assert "24 days" in (await search(gateway, session_for, admin))[0]["content"]


async def test_upload_limits(ai, org, admin, client_for):
    client = client_for(admin)
    big = ("big.txt", b"x" * (5 * 1024 * 1024 + 1), "text/plain")
    assert (await upload(client, org, file=big)).status_code == 413
    assert (await upload(client, org, file=("a.pdf", b"not a pdf", "application/pdf"))).status_code == 400
    assert (await upload(client, org, level=4)).status_code == 400
    assert (await client.get("/api/documents")).json() == []


async def test_indexing_waits_for_the_ai_mode(ai, make_org, client_for):
    org = await make_org(ready=False)
    client = client_for(await org.member("admin", all_departments=True))
    assert (await upload(client, org)).status_code == 409


async def test_who_may_upload(ai, org, client_for):
    for role in ("viewer", "analyst"):
        assert (await upload(client_for(await org.member(role, ("HR",))), org)).status_code == 403
    client = client_for(await org.member("admin", ("HR",)))
    assert (await upload(client, org)).status_code == 202
    assert (await upload(client, org, department="IT")).status_code == 403
    assert (await upload(client, org, department=None)).status_code == 403
    assert await events(org, "RBAC_DENIED") == 2


async def test_no_document_crosses_department_level_or_organisation(
    ai, org, make_org, admin, client_for, gateway, session_for
):
    client = client_for(admin)
    ids = {
        "HR": await add_document(client, org, title="HR one"),
        "HR high": await add_document(client, org, title="HR high", level=3),
        "IT": await add_document(client, org, title="IT one", department="IT"),
        "All": await add_document(client, org, title="For all", department=None),
    }
    other = await make_org("Other")
    other_admin = await other.member("admin", all_departments=True)
    await add_document(client_for(other_admin), other, title="Foreign")
    expected = [
        (await org.member("viewer", ("HR",)), {"HR one", "For all"}),
        (await org.member("viewer"), {"For all"}),
        (await org.member("analyst", ("HR", "IT")), {"HR one", "IT one", "For all"}),
        (await org.member("admin", ("HR",)), {"HR one", "HR high", "For all"}),
        (await org.member("viewer", all_departments=True), {"HR one", "IT one", "For all"}),
        (other_admin, {"Foreign"}),
    ]
    for member, titles in expected:
        listed = (await client_for(member).get("/api/documents")).json()
        assert {row["title"] for row in listed} == titles
        assert {m["title"] for m in await search(gateway, session_for, member)} == titles
    stranger = client_for(other_admin)
    for document_id in ids.values():
        for path in ("", "/permanent"):
            response = await stranger.delete(f"/api/documents/{document_id}{path}?confirm=true")
            assert response.status_code == 404
        assert (await stranger.get(f"/api/documents/{document_id}/versions")).status_code == 404
        assert (await stranger.get(f"/api/documents/{document_id}/versions/1/file")).status_code == 404
    hr_admin = client_for(await org.member("admin", ("HR",)))
    assert (await hr_admin.delete(f"/api/documents/{ids['IT']}?confirm=true")).status_code == 404
    assert (await hr_admin.delete(f"/api/documents/{ids['All']}?confirm=true")).status_code == 403


async def new_version(client, org, document_id, text):
    files = {"file": ("policy.txt", text.encode(), "text/plain")}
    response = await client.post(f"/api/documents/{document_id}/versions", files=files)
    assert response.status_code == 202, response.text
    return response.json()["id"]


async def test_versions(ai, org, admin, client_for, gateway, session_for):
    client = client_for(admin)
    first = await add_document(client, org, "Annual leave is 20 days.")
    second = await new_version(client, org, first, "Annual leave is 24 days.")
    # The old version answers until the new one is ready.
    assert [m["version"] for m in await search(gateway, session_for, admin)] == [1]
    await run_jobs(org.id)
    assert [(m["version"], m["content"]) for m in await search(gateway, session_for, admin)] == [
        (2, "Annual leave is 24 days.")
    ]
    assert await chunks(org, document_id=uuid.UUID(first)) == []
    assert [row["id"] for row in (await client.get("/api/documents")).json()] == [second]

    versions = (await client.get(f"/api/documents/{second}/versions")).json()
    assert [(v["version"], v["is_current"], v["uploaded_by"]) for v in versions] == [
        (2, True, admin.email),
        (1, False, admin.email),
    ]
    old = await client.get(f"/api/documents/{second}/versions/1/file")
    assert old.content == b"Annual leave is 20 days."
    for member in (await org.member("admin", ("HR",)), await org.member("analyst", ("HR",))):
        assert (await client_for(member).get(f"/api/documents/{second}/versions")).status_code == 403
        assert (await client_for(member).get(f"/api/documents/{second}/versions/1/file")).status_code == 403
    viewer = await org.member("viewer", ("HR",))
    assert [row["version"] for row in (await client_for(viewer).get("/api/documents")).json()] == [2]


async def test_a_failed_version_leaves_the_current_one(ai, org, admin, client_for, gateway, session_for):
    client = client_for(admin)
    first = await add_document(client, org)
    files = {"file": ("scan.pdf", scanned_pdf(" "), "application/pdf")}
    await client.post(f"/api/documents/{first}/versions", files=files)
    await run_jobs(org.id)
    rows = {row["version"]: row for row in (await client.get("/api/documents")).json()}
    assert (rows[1]["status"], rows[2]["status"]) == ("ready", "failed")
    assert "No readable text" in rows[2]["error"]
    assert [m["version"] for m in await search(gateway, session_for, admin)] == [1]
    # A later version still works.
    await new_version(client, org, first, "Annual leave is 30 days.")
    await run_jobs(org.id)
    assert [m["version"] for m in await search(gateway, session_for, admin)] == [3]


async def test_archive_and_permanent_delete(ai, org, admin, client_for, gateway, session_for):
    client = client_for(admin)
    document_id = await add_document(client, org)
    assert (await client.delete(f"/api/documents/{document_id}")).status_code == 400
    assert (await client.delete(f"/api/documents/{document_id}?confirm=true")).status_code == 204
    assert (await client.get("/api/documents")).json() == []
    assert len((await client.get("/api/documents?status=archived")).json()) == 1
    assert await search(gateway, session_for, admin) == []
    files = {"file": ("a.txt", b"text", "text/plain")}
    assert (await client.post(f"/api/documents/{document_id}/versions", files=files)).status_code == 409

    path = f"/api/documents/{document_id}/permanent"
    department_admin = client_for(await org.member("admin", ("HR",)))
    assert (await department_admin.delete(f"{path}?confirm=true")).status_code == 403
    assert (await client.delete(path)).status_code == 400
    key = (await document(org, document_id)).storage_path
    assert await storage.read(key)
    assert (await client.delete(f"{path}?confirm=true")).status_code == 204
    assert await document(org, document_id) is None
    with pytest.raises(storage.FileNotStored):
        await storage.read(key)
    assert (await events(org, "DOCUMENT_ARCHIVED"), await events(org, "DOCUMENT_DELETED")) == (1, 1)


@pytest.fixture
async def clamd(monkeypatch):
    server, address = await fake_clamd()
    settings = get_settings().model_copy(update={"clamav_host": address})
    monkeypatch.setattr(malware, "get_settings", lambda: settings)
    async with server:
        yield settings


async def test_malware_scanning(ai, org, admin, client_for, clamd):
    client = client_for(admin)
    await org.set(malware_scan=True)
    clean = await add_document(client, org)
    assert (await document(org, clean)).scan_status == "clean"
    infected = await add_document(client, org, file=("eicar.txt", EICAR, "text/plain"))
    row = await document(org, infected)
    assert (row.status, row.scan_status) == ("failed", "infected")
    with pytest.raises(storage.FileNotStored):
        await storage.read(row.storage_path)
    assert (await client.get(f"/api/documents/{infected}/versions/1/file")).status_code == 409
    await org.set(malware_scan=False)
    unscanned = await add_document(client, org, file=("eicar.txt", EICAR, "text/plain"))
    assert (await document(org, unscanned)).scan_status == "not_scanned"


async def test_files_are_held_while_the_scanner_is_down(ai, org, admin, client_for, clamd, monkeypatch):
    await org.set(malware_scan=True)
    down = clamd.model_copy(update={"clamav_host": "127.0.0.1:1"})
    monkeypatch.setattr(malware, "get_settings", lambda: down)
    document_id = (await upload(client_for(admin), org)).json()["id"]
    assert len(await run_jobs(org.id)) == 1
    assert (await document(org, document_id)).status == "held"
    assert await chunks(org) == []
    monkeypatch.setattr(malware, "get_settings", lambda: clamd)
    assert await retry_jobs(org.id) == []
    assert (await document(org, document_id)).status == "ready"


async def test_rescan_of_existing_files(ai, org, admin, client_for, clamd, gateway, session_for):
    from app.db.session import system_session
    from app.services.ingestion import rescan_tenant

    client = client_for(admin)
    good = await add_document(client, org)
    bad = await add_document(client, org, file=("eicar.txt", EICAR, "text/plain"))
    await org.set(malware_scan=True)
    async with system_session(org.id) as db:
        await rescan_tenant(db, org.id)
    assert (await document(org, good)).scan_status == "clean"
    assert (await document(org, bad)).status == "failed"
    assert await chunks(org, document_id=uuid.UUID(bad)) == []


async def test_list_filters(ai, org, admin, client_for):
    client = client_for(admin)
    await add_document(client, org, title="Travel 100%")
    await add_document(client, org, title="Laptops", category="IT", department="IT")

    async def titles(**query):
        return [row["title"] for row in (await client.get("/api/documents", params=query)).json()]

    assert await titles(q="100%") == ["Travel 100%"]
    assert await titles(q="%") == ["Travel 100%"]
    assert await titles(category_id=str(org.categories["IT"].id)) == ["Laptops"]
    assert await titles(department_id=str(org.departments["HR"].id)) == ["Travel 100%"]
    assert await titles(limit=1, offset=1) == ["Travel 100%"]
    assert await titles(status="failed") == []


async def test_free_mode_reads_scans_with_tesseract_only(ai, org, admin, client_for):
    await org.set(ai_mode="free", ocr_provider="azure")
    document_id = await add_document(client_for(admin), org, file=("s.pdf", scanned_pdf(), "application/pdf"))
    assert (await document(org, document_id)).status == "ready"
    assert set(ai.providers) == {"gemini"}


async def test_a_document_waits_at_a_spending_cap(ai, org, admin, client_for):
    await spent(org, "5")
    client = client_for(admin)
    await upload(client, org)
    assert len(await run_jobs(org.id)) == 1
    row = (await client.get("/api/documents")).json()[0]
    assert row["status"] == "queued"
    assert "cap of your organisation" in row["error"]
    await org.set(monthly_cap_usd=100)
    assert await retry_jobs(org.id) == []
    assert (await client.get("/api/documents")).json()[0]["status"] == "ready"


async def test_archiving_wins_over_running_work(ai, org, admin, client_for, monkeypatch):
    from app.services import ingestion

    client = client_for(admin)
    document_id = (await upload(client, org)).json()["id"]
    extract = ingestion.extract_text

    async def archive_meanwhile(*args):
        assert (await client.delete(f"/api/documents/{document_id}?confirm=true")).status_code == 204
        return await extract(*args)

    monkeypatch.setattr(ingestion, "extract_text", archive_meanwhile)
    await spent(org, "5")
    assert await run_jobs(org.id) == []
    assert (await document(org, document_id)).status == "archived"
    assert await chunks(org) == []


async def test_a_provider_switch_during_processing_never_mislabels_vectors(
    ai, org, admin, client_for, monkeypatch
):
    from app.core.providers.base import ProviderError
    from app.services import ingestion

    await upload(client_for(admin), org)
    extract = ingestion.extract_text

    async def switch_meanwhile(*args):
        await org.set(ai_mode="free")
        return await extract(*args)

    monkeypatch.setattr(ingestion, "extract_text", switch_meanwhile)
    with pytest.raises(ProviderError):
        await run_jobs(org.id)
    assert await chunks(org) == []
    await retry_jobs(org.id)
    assert {c.embedding_provider for c in await chunks(org)} == {"gemini"}
