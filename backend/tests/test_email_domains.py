"""University email domains: student subdomains match, lookalikes and malformed domains don't.

Regression for students.duet.edu.pk being refused although duet.edu.pk is listed.
"""

import pytest

from tests.conftest import UNI, auth


def validate(client, email: str):
    return client.post("/api/tenants/validate-email", json={"email": email})


@pytest.mark.parametrize(
    "email",
    [
        "24F-AI-125@students.nu.edu.pk",  # the reported case, on the test tenant's domain
        "k231234@khi.nu.edu.pk",
        "someone@cs.khi.nu.edu.pk",  # any depth below a listed domain
        "Mixed.Case@Students.NU.edu.PK",
    ],
)
def test_subdomain_of_a_listed_domain_is_accepted(client, email):
    res = validate(client, email)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["uniId"] == UNI
    assert body["domain"] == "nu.edu.pk"  # the listed domain that matched


@pytest.mark.parametrize(
    "email",
    [
        "x@gmail.com",
        "x@evilnu.edu.pk",  # suffix without a dot boundary
        "x@nu.edu.pk.evil.com",  # listed domain as a prefix
        "x@edu.pk",  # parent of a listed domain
    ],
)
def test_unlisted_and_lookalike_domains_are_refused(client, email):
    res = validate(client, email)
    assert res.status_code == 403, res.text
    assert "isn't a supported university" in res.json()["detail"]


@pytest.mark.parametrize(
    "email",
    [
        "x@.nu.edu.pk",
        "x@students..nu.edu.pk",
        "x@nu.edu.pk.",
        "a@b@nu.edu.pk",
        "x@-bad.nu.edu.pk",
        "x@stu dents.nu.edu.pk",
        "x@pk",  # no registrable domain
    ],
)
def test_malformed_domains_are_rejected(client, email):
    assert validate(client, email).status_code == 422


def test_most_specific_listed_domain_wins(client, db):
    # Two tenants where one lists a subdomain of the other's domain (like PNEC and NUST).
    db.collection("universities").document("pnec").set(
        {"name": "PNEC", "shortName": "PNEC", "domains": ["pnec.nu.edu.pk"], "degrees": ["BSCS"]}
    )
    assert validate(client, "x@students.pnec.nu.edu.pk").json()["uniId"] == "pnec"
    assert validate(client, "x@pnec.nu.edu.pk").json()["uniId"] == "pnec"
    assert validate(client, "x@students.nu.edu.pk").json()["uniId"] == UNI


def test_onboarding_works_for_a_subdomain_email(client, db):
    db.collection("users").document("zara").set({"uid": "zara", "email": "24f-ai-125@students.nu.edu.pk"})
    res = client.post(
        "/api/onboarding/complete",
        json={"name": "Zara", "degree": "BSCS", "semester": 3, "sectionName": "a", "confirmNewSection": True, "courseIds": ["CS2001"]},
        headers=auth("zara"),
    )
    assert res.status_code == 200, res.text
    assert res.json()["uniId"] == UNI
