"""The sample project for looking at `seamful view` still builds, with what it promises."""

import pytest
from conftest import FIX
from sample_project import build

from seamful import overview
from seamful.project import Project


@pytest.fixture(autouse=True)
def _recipes(monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


def test_the_sample(repo):
    data = overview.build(Project(build(repo)))
    assert {f["severity"] for f in data["findings"]} <= {"warn", "pending"}
    warned = [(f["code"], f["subject"]) for f in data["findings"] if f["severity"] == "warn"]
    # a parent part that holds a part in use is not unused, and serves what that one serves
    assert warned == [
        ("unused-export", "money/payments: refund"),
        ("unused-export", "shop/orders: cancel_order"),
    ]
    parts = [m["name"] for m in data["modules"] if m["name"] != "(root)"]
    assert len(parts) == 10 and len([name for name in parts if "/" in name]) == 7
    assert [o["name"] for o in data["outside"]] == ["stripe", "postmark"]
    stripe = data["outside"][0]
    assert (stripe["uses"], stripe["used_by"]) == (["money/payments"], ["money/payments"])
    assert data["entry_uses"] == ["shop/web"]
    payments = next(m for m in data["modules"] if m["name"] == "money/payments")
    assert payments["path"] == "src/bakery/money/payments"
    assert [s["name"] for s in payments["symbols"]] == ["PaymentDeclined", "charge", "refund"]
    assert payments["unwritten"] == 3 and payments["functions"] == 4
    assert payments["test_exists"] is True
    assert {d["name"]: d["owner"] for d in data["data"]} == {
        "basket": "shop/web",
        "receipts": "money/ledger",
        "orders": "platform/store",
    }
    assert all(d["also_written_by"] == [] for d in data["data"])
    assert [u["name"] for u in data["uses"]] == ["browse", "order", "confirmation"]
    assert all(u["test_exists"] for u in data["uses"])
    # each use case enters the code where its pointer is, and reaches the rest from there
    served = {u["name"]: u["served_by"] for u in data["uses"]}
    assert "shop/web" in served["browse"] and "shop/web" not in served["confirmation"]
    assert {"shop", "money", "platform", "stripe", "postmark"} <= set(served["order"])
    assert data["outside_pointers"] == [] and data["misfits"] == []
    labels = [a["label"] for a in data["agreements"]]
    assert labels == ["first version: order and pay", "confirmation emails"]


def test_the_drift_variant(repo):
    data = overview.build(Project(build(repo, drift=True)))
    drift = {m["name"]: m["drift"] for m in data["modules"] if m["drift"]}
    assert drift == {"reports": "undeclared", "loyalty": "missing"}
    assert {"from": "shop/web", "to": "platform/store"} in data["undeclared_imports"]
    assert data["shapes"][0]["state"] == "changed"
    assert "bones-changed" in {f["code"] for f in data["findings"]}
