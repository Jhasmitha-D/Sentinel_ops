"""Test users with documents in three companies, for trying the running local app: python scripts/add_test_users.py

Works through the app itself, as people would: an Admin invites, each person accepts the emailed invite,
Admins upload, and every account is then checked. Nobody may see anything of another company. Running it again adds only what is missing.
Needs only Python 3.11 and the demo data of scripts/seed.py. Options, as environment variables:
  API_URL, MAIL_URL   the app and its test mail server
  CHECKS=off          only add what is missing; use it with a real AI, which answers slowly and in its own words
  DOCUMENTS           a folder with study files; those in STUDY_FILES that exist there are uploaded too
"""

import html.parser
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API = os.environ.get("API_URL", "http://localhost:8000")
MAIL = os.environ.get("MAIL_URL", "http://localhost:8025")
FOLDER = Path(os.environ.get("DOCUMENTS") or Path.home() / "Downloads")
OWNER_PASSWORD = "demo-password-2027"
PASSWORD = "Test-Users-2027"
LEVELS = {"viewer": 1, "analyst": 2, "admin": 3}

# name: (role, departments; None means the whole organisation)
PEOPLE = {
    "priya.appadmin": ("admin", None),
    "arjun.appadmin": ("admin", None),
    "meera.hradmin": ("admin", ["HR"]),
    "karthik.itadmin": ("admin", ["IT"]),
    "divya.financeadmin": ("admin", ["Finance"]),
    "rahul.analyst": ("analyst", ["IT"]),
    "sneha.analyst": ("analyst", ["HR", "Finance"]),
    "vikram.user": ("viewer", ["IT"]),
    "ananya.user": ("viewer", ["HR"]),
    "rohan.user": ("viewer", ["Finance"]),
}
# (uploader, title, category, department or None for everyone, access level, text)
WRITTEN = [
    ("priya.appadmin", "Office Holiday Calendar 2027", "General", None, 1,
     "The office is closed on 26 January, 15 August and 2 October 2027. Optional holidays need two weeks of notice."),
    ("arjun.appadmin", "Visitor and Badge Policy", "General", None, 1,
     "Every visitor signs in at reception and wears a yellow visitor badge. Visitors leave before 18:30."),
    ("meera.hradmin", "Annual Leave Policy", "HR", "HR", 1,
     "Employees receive 24 days of annual leave each year. Unused annual leave up to 8 days carries over to March."),
    ("meera.hradmin", "Salary Bands Confidential", "HR", "HR", 3,
     "Confidential. Salary band A starts at 6 lakh rupees and salary band B starts at 11 lakh rupees per year."),
    ("karthik.itadmin", "Laptop and Password Policy", "IT", "IT", 1,
     "Passwords need at least 14 characters. A lost laptop is reported to the IT help desk within 2 hours."),
    ("karthik.itadmin", "Server Patching Runbook", "IT", "IT", 2,
     "Patch the staging servers on Tuesday and the production servers on Thursday after 21:00, one zone at a time."),
    ("divya.financeadmin", "Travel Expense Policy", "Finance", "Finance", 1,
     "Hotel expenses are limited to 5000 rupees per night. Travel receipts are submitted within 10 working days."),
    ("divya.financeadmin", "Quarterly Budget Review", "Finance", "Finance", 2,
     "The marketing budget for the first quarter is 12 lakh rupees. The budget review meeting is on 5 April 2027."),
]  # fmt: skip


def everyones_guides(company: str, orgadmin: str, leave: int, hours: int) -> list[tuple]:
    """Answers to the questions that the chat page suggests, for the whole organisation."""
    return [
        (orgadmin, f"{company} Lost Laptop Guide", "IT", None, 1,
         f"What to do if your laptop is lost or stolen at {company}. 1. Report the lost laptop to the IT help desk "
         f"within {hours} hours. 2. Change your password from another device. 3. Tell your manager. "
         "IT then locks the laptop and lends you another one."),
        (orgadmin, f"{company} Leave Guide for Everyone", "HR", None, 1,
         f"How many days of annual leave you get: every employee at {company} gets {leave} days of annual leave "
         "a year. Ask your manager for leave at least one week before."),
    ]  # fmt: skip


WRITTEN += everyones_guides("Acme", "priya.appadmin", 24, 2)
# (uploader, file name, category, department or None for everyone, access level). HTML is sent as text.
STUDY_FILES = [
    ("priya.appadmin", "esd_notes.pdf", "General", None, 1),
    ("priya.appadmin", "web-programming-study-guide.html", "General", None, 1),
    ("arjun.appadmin", "CS23511-Theory-of-Computation-Sem-Guide.html", "General", None, 1),
    ("arjun.appadmin", "SNA_Sheet4_cascades_epidemics_anomaly.html", "General", None, 2),
    ("meera.hradmin", "CAT-II Complete Revision.pdf", "HR", "HR", 1),
    ("meera.hradmin", "SE_Unit1_Study_Guide.docx", "HR", "HR", 2),
    ("karthik.itadmin", "AI-200 Week 1 — Containerized solutions.pdf", "IT", "IT", 1),
    ("karthik.itadmin", "AI-200 Week 2 — Data services.pdf", "IT", "IT", 1),
    ("karthik.itadmin", "AI-200 Week 3 — Caching, messaging, serverless.pdf", "IT", "IT", 2),
    ("karthik.itadmin", "AI-200 Week 4 — Security, monitoring, troubleshooting.pdf", "IT", "IT", 3),
    ("karthik.itadmin", "CN_Semester_Study_Guide.html", "IT", "IT", 1),
    ("karthik.itadmin", "cn-6.pdf", "IT", "IT", 1),
    ("karthik.itadmin", "AWK Scripting.docx", "IT", "IT", 1),
    ("karthik.itadmin", "Assignment-ETH-1-SOL-2026.pdf", "IT", "IT", 2),
    ("divya.financeadmin", "Handling missing data.pdf", "Finance", "Finance", 1),
    ("divya.financeadmin", "nlp-ai23632.html", "Finance", "Finance", 2),
]
# A question whose answer is in the title given, asked by everyone in Acme.
QUESTIONS = {
    "How many days of annual leave do employees receive each year?": "Annual Leave Policy",
    "When are the production servers patched?": "Server Patching Runbook",
    "What are hotel expenses limited to per night in rupees?": "Travel Expense Policy",
}


# The same structure in every other company, with its own facts, so a mix-up between companies would show.
OTHER_PEOPLE = {
    "orgadmin": ("admin", None),
    "hradmin": ("admin", ["HR"]),
    "itadmin": ("admin", ["IT"]),
    "analyst": ("analyst", ["IT", "Finance"]),
    "user": ("viewer", ["HR"]),
}
OTHER_COMPANIES = {
    # domain: (first names in the order above, leave days, hotel limit, patch day, badge colour, budget in lakh)
    "globex": (("fatima", "george", "harini", "imran", "julia"), 18, 7500, "Monday", "green", 31),
    "initech": (("kavya", "liam", "nisha", "omar", "pooja"), 30, 3200, "Friday", "orange", 47),
}


def other_company(domain: str) -> tuple[dict, list[tuple], dict[str, str]]:
    """People, written documents and questions of a company that is not Acme."""
    first_names, leave, hotel, day, colour, budget = OTHER_COMPANIES[domain]
    names = {level: f"{first}.{level}" for first, level in zip(first_names, OTHER_PEOPLE, strict=True)}
    people = {names[level]: rights for level, rights in OTHER_PEOPLE.items()}
    company = domain.title()
    written = [
        (names["orgadmin"], f"{company} Visitor Policy", "General", None, 1,
         f"Every {company} visitor wears a {colour} visitor badge and signs in at reception."),
        (names["orgadmin"], f"{company} Travel Expense Policy", "Finance", "Finance", 1,
         f"Hotel expenses are limited to {hotel} rupees per night at {company}."),
        (names["orgadmin"], f"{company} Budget Review", "Finance", "Finance", 2,
         f"The {company} marketing budget for the first quarter is {budget} lakh rupees."),
        (names["hradmin"], f"{company} Annual Leave Policy", "HR", "HR", 1,
         f"Employees receive {leave} days of annual leave each year at {company}."),
        (names["hradmin"], f"{company} Salary Bands Confidential", "HR", "HR", 3,
         f"Confidential. Salary band A at {company} starts at {budget // 5} lakh rupees per year."),
        (names["itadmin"], f"{company} Server Patching Runbook", "IT", "IT", 2,
         f"The production servers of {company} are patched every {day} after 22:00."),
    ] + everyones_guides(company, names["orgadmin"], leave, budget // 10)  # fmt: skip
    return people, written, {question: f"{company} {title}" for question, title in QUESTIONS.items()}


class Text(html.parser.HTMLParser):
    """The readable text of a page, one line per block."""

    BLOCKS = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "table"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("script", "style")
        if tag in self.BLOCKS:
            self.parts.append("\n" + "#" * int(tag[1]) + " " if re.fullmatch("h[1-6]", tag) else "\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        self.hidden -= tag in ("script", "style") and self.hidden > 0
        if re.fullmatch("h[1-6]", tag):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def page_text(page: str) -> str:
    parser = Text()
    parser.feed(page)
    return re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts)).strip()


class Person:
    """One signed-in person. Waits and tries again when the app says there were too many requests."""

    def __init__(self, email: str = "", password: str = PASSWORD) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.call("GET", "/health")
        if email:
            status, body = self.call("POST", "/api/auth/login", {"email": email, "password": password})
            if status != 200 or body["status"] != "ok":
                raise SystemExit(f"{email} could not sign in: {status} {body}")
            self.me = self.call("GET", "/api/auth/me")[1]

    def call(self, method: str, path: str, body=None, form: tuple[str, bytes] | None = None):
        headers = {"X-CSRF-Token": next((c.value for c in self.jar if c.name == "csrf_token"), "")}
        data = None
        if form:
            headers["Content-Type"], data = form
        elif body is not None:
            headers["Content-Type"], data = "application/json", json.dumps(body).encode()
        for _ in range(8):
            request = urllib.request.Request(API + path, data, headers, method=method)
            try:
                with self.opener.open(request, timeout=90) as answer:
                    status, raw = answer.status, answer.read().decode()
            except urllib.error.HTTPError as error:
                status, raw = error.code, error.read().decode()
            if status != 429:
                break
            time.sleep(10)
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, raw

    def upload(self, title: str, name: str, data: bytes, category: str, department: str | None, level: int):
        fields = {"title": title, "category_id": category, "access_level": str(level)}
        if department:
            fields["department_id"] = department
        edge = uuid.uuid4().hex
        parts = [
            f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, v in fields.items()
        ]
        parts.append(
            f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n".encode()
            + data
            + b"\r\n"
        )
        body = b"".join(parts) + f"--{edge}--\r\n".encode()
        return self.call(
            "POST", "/api/documents/upload", form=(f"multipart/form-data; boundary={edge}", body)
        )

    def documents(self) -> dict[str, dict]:
        return {d["title"]: d for d in self.call("GET", "/api/documents?limit=200")[1]}

    def ask(self, question: str) -> dict:
        status, raw = self.call("POST", "/api/chat/stream", {"message": question, "language": "en"})
        if status != 200:
            return {"type": "error", "detail": f"{status} {raw}"}
        events = [json.loads(p[6:]) for p in str(raw).split("\n\n") if p.startswith("data: ")]
        answer = next((e for e in events if e["type"] == "answer"), events[-1])
        return {**answer, **next((e for e in events if e["type"] == "citations"), {}), "type": answer["type"]}


def email(name: str, domain: str) -> str:
    return f"{name}@{domain}.example"


def invite_token(address: str) -> str:
    """The link in the newest invite email to this address."""
    query = urllib.parse.urlencode({"query": f'to:"{address}"'})
    for _ in range(60):
        with urllib.request.urlopen(f"{MAIL}/api/v1/search?{query}") as found:
            messages = json.load(found)["messages"]
        if messages:
            with urllib.request.urlopen(f"{MAIL}/api/v1/message/{messages[0]['ID']}") as message:
                if link := re.search(r"/accept-invite\?token=([\w.~%-]+)", json.load(message)["Text"]):
                    return link[1]
        time.sleep(1)
    raise SystemExit(f"No invite email arrived for {address}.")


def create_people(owner: Person, domain: str, people: dict, departments: dict[str, str]) -> None:
    known = {u["email"]: u["status"] for u in owner.call("GET", "/api/organisation/users?limit=200")[1]}
    for name, (role, granted) in people.items():
        address = email(name, domain)
        if known.get(address) == "active":
            continue
        ids = [departments[d] for d in granted or []]
        body = {
            "email": address,
            "role": role,
            "all_departments": granted is None,
            "department_ids": ids,
            "primary_department_id": ids[0] if ids else departments["IT"],
        }
        status, answer = owner.call("POST", "/api/organisation/users", body)
        if status != 201:
            raise SystemExit(f"Inviting {address} failed: {status} {answer}")
        accept = {"token": invite_token(address), "password": PASSWORD}
        status, answer = Person().call("POST", "/api/auth/invite/accept", accept)
        if status != 200:
            raise SystemExit(f"{address} could not accept the invite: {status} {answer}")


def planned_files(written: list[tuple], study: list[tuple]) -> tuple[list[tuple], list[str]]:
    files = [(w, t, t + ".md", f"# {t}\n\n{x}\n".encode(), c, d, n) for w, t, c, d, n, x in written]
    missing = []
    for who, name, category, department, level in study:
        path = FOLDER / name
        if not path.is_file():
            missing.append(name)
            continue
        data = path.read_bytes()
        if path.suffix == ".html":
            name, data = path.stem + ".md", page_text(data.decode("utf-8", "replace")).encode()
        files.append((who, path.stem, name, data, category, department, level))
    return files, missing


class Checks:
    def __init__(self) -> None:
        self.count = 0
        self.problems: list[str] = []

    def that(self, right: bool, problem: str) -> None:
        self.count += 1
        if not right:
            self.problems.append(problem)


def set_up(domain: str, people: dict, written: list[tuple], study: list[tuple], checks: Checks) -> dict:
    """Create what is missing in one company. Returns its signed-in people and its documents that are ready."""
    owner = Person(email("admin", domain), OWNER_PASSWORD)
    departments = {d["name"]: d["id"] for d in owner.call("GET", "/api/organisation/departments")[1]}
    categories = {c["name"]: c["id"] for c in owner.call("GET", "/api/organisation/categories")[1]}
    if not owner.call("GET", "/api/organisation/settings")[1]["ai_ready"]:
        # Free of charge with the offline answers, which are the local default.
        owner.call("PATCH", "/api/organisation/settings", {"ai_mode": "paid", "confirm_ai_mode": True})
    create_people(owner, domain, people, departments)
    signed_in = {name: Person(email(name, domain)) for name in people}

    files, missing = planned_files(written, study)
    there = owner.documents()
    for who, title, name, data, category, department, level in files:
        if title in there:
            if there[title]["status"] != "failed":
                continue
            owner.call("DELETE", f"/api/documents/{there[title]['id']}/permanent?confirm=true")
        status, answer = signed_in[who].upload(
            title, name, data, categories[category], departments.get(department or ""), level
        )
        if status != 202:
            checks.problems.append(f"Upload of {title} was refused: {status} {answer}")
    for _ in range(150):
        there = owner.documents()
        if not any(d["status"] in ("queued", "processing") for d in there.values()):
            break
        time.sleep(2)
    for _, title, *_ in files:
        state = there.get(title, {"status": "missing"})
        if state["status"] == "failed":
            print(f"Not readable, kept as an example of a failed upload: {title}. {state['error']}")
        elif state["status"] != "ready":
            checks.problems.append(f"{title}: {state['status']} {state.get('error') or ''}")
    print(f"{domain}: {len(people)} people can sign in, {len(files)} documents sent.")
    if missing:
        print(f"Not found in {FOLDER}: {', '.join(missing)}.")
    return {
        "people": signed_in,
        "departments": departments,
        "categories": categories,
        "rules": {t: (d, n) for _, t, _, _, _, d, n in files if there.get(t, {}).get("status") == "ready"},
        "ids": {d["id"] for d in there.values()},
    }


def check_person(
    who: str, person: Person, rights: tuple, company: dict, questions: dict, foreign: dict, checks: Checks
) -> None:
    role, granted = rights
    may = {
        title
        for title, (department, level) in company["rules"].items()
        if level <= LEVELS[role] and (granted is None or department is None or department in granted)
    }
    documents = person.documents()
    sees = company["rules"].keys() & documents.keys()
    checks.that(sees == may, f"{who} sees the wrong documents: {sorted(sees ^ may)}")
    checks.that({d["id"] for d in documents.values()} <= company["ids"], f"{who} sees another company")
    for question, title in questions.items():
        answer = person.ask(question)
        sources = {c["title"] for c in answer.get("citations") or []}
        checks.that(answer["type"] == "answer", f"{who} got no answer to '{question}': {answer}")
        checks.that((title in sources) == (title in may), f"{who}, '{question}': sources {sorted(sources)}")
        checks.that(
            sources & company["rules"].keys() <= may,
            f"{who} was shown a source above their rights: {sources}",
        )
        # The offline answers quote what was found, so another company's text would show here.
        checks.that(
            not sources & foreign["titles"]
            and not any(name in str(answer.get("content")) for name in foreign["names"]),
            f"{who}, '{question}': another company's text",
        )
    for path, allowed in {
        "/api/organisation/users": granted is None,
        "/api/organisation/settings": granted is None,
        "/api/incidents": role != "viewer",
        "/api/audit/logs": role != "viewer",
        "/api/platform/organisations": False,
    }.items():
        status, _ = person.call("GET", path)
        checks.that((status == 200) == allowed, f"{who}, {path}: status {status}")
    if granted is None:
        people = person.call("GET", "/api/organisation/users?limit=200")[1]
        domain = who.split("@")[1]
        strangers = [u["email"] for u in people if u["email"].split("@")[1] not in (domain, "shared.example")]
        checks.that(not strangers, f"{who} sees people of another company: {strangers}")
        for path in (
            f"/api/documents/{foreign['id']}/versions",
            f"/api/documents/{foreign['id']}/versions/1/file",
        ):
            status, _ = person.call("GET", path)
            checks.that(status == 404, f"{who} opening another company's document: status {status}")
        status, _ = person.call("DELETE", f"/api/documents/{foreign['id']}?confirm=true")
        checks.that(status == 404, f"{who} archiving another company's document: status {status}")
    other = next((d for d in company["departments"] if granted and d not in granted), None)
    if other:
        general, department = company["categories"]["General"], company["departments"][other]
        status, _ = person.upload("No", "no.md", b"no", general, department, 1)
        checks.that(status == 403, f"{who} uploading to {other}: status {status}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    plans = {"acme": (PEOPLE, WRITTEN, QUESTIONS)} | {d: other_company(d) for d in OTHER_COMPANIES}
    checks = Checks()
    companies = {
        domain: set_up(domain, people, written, STUDY_FILES if domain == "acme" else [], checks)
        for domain, (people, written, _) in plans.items()
    }
    for domain, (people, _, questions) in plans.items() if os.environ.get("CHECKS") != "off" else ():
        others = [d for d in companies if d != domain]
        foreign = {
            "titles": set().union(*(companies[d]["rules"] for d in others))
            - companies[domain]["rules"].keys(),
            "names": [d.title() for d in others],
            "id": next(iter(companies[others[0]]["ids"])),
        }
        for name, rights in people.items():
            person = companies[domain]["people"][name]
            check_person(email(name, domain), person, rights, companies[domain], questions, foreign, checks)
    print(f"{checks.count} checks, {len(checks.problems)} problems.")
    for problem in checks.problems:
        print(" -", problem)
    print(f"\nPassword of every person below: {PASSWORD}")
    for domain, (people, _, _) in plans.items():
        for name, (role, granted) in people.items():
            covers = ", ".join(granted) if granted else "whole organisation"
            print(f"  {email(name, domain):36} {role:8} {covers}")
    if checks.problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
