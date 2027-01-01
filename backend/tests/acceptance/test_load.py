"""100 people use the application at the same time, with the fixed offline AI answers."""

import asyncio
import statistics
import time
import uuid

from .conftest import Browser, event, owner

PEOPLE = 100


async def _add_people() -> list[str]:
    """Copies of the demo Viewer, so the test does not send 100 invitations."""
    run = uuid.uuid4().hex[:8]
    emails = [f"load-{run}-{n}@acme.example" for n in range(PEOPLE)]
    async with owner() as db, db.transaction():
        await db.execute(
            "CREATE TEMP TABLE source ON COMMIT DROP AS SELECT u.* FROM users u JOIN accounts a"
            " ON a.id = u.account_id WHERE a.email = 'viewer@acme.example'"
        )
        for email in emails:
            account, user = uuid.uuid4(), uuid.uuid4()
            await db.execute(
                "INSERT INTO accounts SELECT (jsonb_populate_record(a, jsonb_build_object('id', $1::text, 'email', $2::text))).*"
                " FROM accounts a WHERE a.id = (SELECT account_id FROM source)",
                str(account),
                email,
            )
            await db.execute(
                "INSERT INTO users SELECT (jsonb_populate_record(u, jsonb_build_object('id', $1::text, 'account_id', $2::text))).*"
                " FROM users u WHERE u.id = (SELECT id FROM source)",
                str(user),
                str(account),
            )
            await db.execute(
                "INSERT INTO user_departments (id, tenant_id, user_id, department_id, granted_at)"
                " SELECT gen_random_uuid(), tenant_id, $1, primary_department_id, now() FROM source",
                user,
            )
    return emails


async def test_100_people_at_once(admin):
    emails = await _add_people()
    people = [Browser() for _ in emails]
    for start in range(0, PEOPLE, 25):  # Sign-in is limited per address, and all of these share one.
        group = zip(people[start : start + 25], emails[start : start + 25], strict=True)
        await asyncio.gather(*(person.sign_in(email) for person, email in group))
        async with owner() as db:
            await db.execute("DELETE FROM rate_events")

    times: dict[str, list[float]] = {"documents": [], "chat": []}

    async def session(person: Browser) -> None:
        for n in range(2):
            started = time.perf_counter()
            listing = await person.get("/api/documents")
            times["documents"].append(time.perf_counter() - started)
            assert listing.status_code == 200, listing.text
            started = time.perf_counter()
            events = await person.ask(f"What is leave rule {n}?")
            times["chat"].append(time.perf_counter() - started)
            assert event(events, "answer")

    started = time.perf_counter()
    await asyncio.gather(*(session(person) for person in people))
    total = time.perf_counter() - started
    await asyncio.gather(*(person.aclose() for person in people))
    for name, values in times.items():
        p95 = statistics.quantiles(values, n=20)[-1]
        print(f"{name}: {len(values)} requests, median {statistics.median(values):.2f} s, p95 {p95:.2f} s")
    print(f"total: {total:.1f} s")
    assert statistics.quantiles(times["chat"], n=20)[-1] < 20
