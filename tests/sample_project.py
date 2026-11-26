"""A sample project for looking at `seamful view`: a small bakery order app.

Seven parts nested in three parent parts (shop, money, platform; payments a package that
exports from its `__init__.py`), each of the seven built with something, two outside
services (one calls back into the app), what the app keeps (orders, receipts, a basket),
three use cases (one started by an event), each entering the code at a `seam: use` pointer,
two exports nothing uses yet, unfilled stubs, the agent's decisions, and two agreed
changes. With `drift=True` it also has one of each kind of difference from what was agreed.

    uv run python tests/sample_project.py <empty dir> [--drift]
"""

import os
import sys
from pathlib import Path

from conftest import FIX, invoke

BONES = """
[parts.shop]
purpose = "What customers see and the rules of an order"

[parts."shop/web"]
purpose = "The pages customers use to browse and order"
uses = ["shop/catalog", "shop/orders"]
keeps = { basket = "the session cookie" }
built_with = ["Flask", "Jinja"]

[parts."shop/orders"]
purpose = "Order rules: what can be ordered, totals and the status of each order"
uses = ["shop/catalog", "money/payments", "platform/store"]
built_with = ["Python"]

[parts."shop/catalog"]
purpose = "Products, prices and what is in stock today"
uses = ["platform/store"]
built_with = ["Python"]

[parts.money]
purpose = "Taking payment and keeping the receipts"

[parts."money/payments"]
purpose = "Takes card payments for orders and records refunds"
uses = ["money/ledger", "stripe"]
built_with = ["Stripe SDK"]
test = "tests/test_payments.py"

[parts."money/ledger"]
purpose = "Keeps the receipts of every payment"
keeps = { receipts = "the SQLite file under the data folder" }
built_with = ["SQLite"]

[parts.platform]
purpose = "Storage and sending mail"

[parts."platform/store"]
purpose = "Keeps orders and products"
keeps = { orders = "a JSON file per day under the data folder" }
built_with = ["JSON files"]

[parts.stripe]
outside = true
purpose = "Charges the card and calls back with paid or declined"
uses = ["money/payments"]
built_with = ["Stripe"]

[uses.browse]
story = "I open the shop and see what is baked today."
steps = ["opens: the shop's page", "sees: today's breads and their prices"]

[uses.order]
story = "I pick what I want, pay by card and see that my order is placed."
steps = ["picks: two loaves", "pays: by card", "sees: order placed, and its number"]
stores = ["orders", "receipts", "basket"]
"""

# the second agreement: orders may now use notify, and these are added
ORDERS_USES = 'uses = ["shop/catalog", "money/payments", "platform/store"]'
NOTIFY_USES = 'uses = ["shop/catalog", "money/payments", "platform/store", "platform/notify"]'
NOTIFY_BONES = """
[parts."platform/notify"]
purpose = "Sends order confirmations by email"
uses = ["postmark"]
built_with = ["Postmark API"]

[parts.postmark]
outside = true
purpose = "Delivers one email per paid order"
built_with = ["Postmark"]

[uses.confirmation]
story = "Once I have paid, I get an email that confirms my order."
trigger = "a payment goes through"
steps = ["receives: an email with the order number"]
"""

ENTRY = '''import sys

from bakery.shop.web import home, order


def main(argv: list[str] | None = None) -> int:
    """Print the home page, or place the order named on the command line."""
    items = argv if argv is not None else sys.argv[1:]
    print(order(items) if items else home())
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''

CODE = {
    "shop/web": '''from bakery.shop.catalog import list_products
from bakery.shop.orders import order_status, place_order


def home() -> str:  # seam: use browse
    """Render the home page with today's products."""
    return ", ".join(list_products())


def order(items: list[str]) -> str:  # seam: use order
    """Place an order from the order form and show its status."""
    # seam: writes basket
    return order_status(place_order(items))
''',
    "shop/orders": '''from bakery.money.payments import PaymentDeclined, charge
from bakery.platform.store import save

from .catalog import price_of


def place_order(items: list[str]) -> int:
    """Place an order for these items and return its id."""
    total = sum(price_of(item) for item in items)
    save("order", total)
    try:
        charge(1, total)
    except PaymentDeclined:
        save("unpaid", 1)
    return 1


def order_status(order_id: int) -> str:
    """Whether the order is paid, baking or ready."""
    return "paid"


def cancel_order(order_id: int, reason: str = "") -> None:
    """Cancel an order that is not baked yet."""
    raise NotImplementedError
''',
    "shop/catalog": '''from bakery.platform.store import load


def list_products() -> list[str]:
    """The names of the products in stock today."""
    return load("products") or []


def price_of(sku: str) -> int:
    """The price of one product in cents."""
    return 350
''',
    "money/payments/__init__.py": '''"""Card payments: what orders may call."""

from bakery.money.payments.card import PaymentDeclined, charge, refund

__all__ = ["PaymentDeclined", "charge", "refund"]
''',
    "money/payments/card.py": '''from bakery.money.ledger import record
from bakery.money.payments.gateway import Gateway


class PaymentDeclined(Exception):
    """The card was declined."""


def charge(order_id: int, amount_cents: int, *, currency: str = "EUR") -> str:
    """Charge the customer's card and return the receipt id."""
    receipt = Gateway().create_charge(amount_cents, currency)
    record(receipt, amount_cents)
    return receipt


def refund(receipt_id: str) -> None:
    """Refund a charge made in the last 30 days."""
    raise NotImplementedError
''',
    "money/ledger": '''def record(receipt_id: str, amount_cents: int) -> None:
    """Record one receipt."""
    # seam: writes receipts
''',
    "money/payments/gateway.py": '''class Gateway:
    """The Stripe calls; only card.py uses it."""

    def create_charge(self, amount_cents: int, currency: str) -> str:
        """Create a charge and return its id."""
        raise NotImplementedError

    def create_refund(self, charge_id: str) -> None:
        """Refund a charge."""
        raise NotImplementedError
''',
    "platform/store": '''_DATA: dict = {}


def save(kind: str, value: object) -> None:
    """Save one value of this kind."""
    _DATA[kind] = value  # seam: writes orders


def load(kind: str) -> object:
    """Load the value of this kind, or None."""
    return _DATA.get(kind)
''',
}

NOTIFY = '''def confirm(order_id: int, email: str) -> None:
    """Send the order confirmation."""
    raise NotImplementedError
'''

REPORTS = '''from bakery.platform.store import load


def daily_sales() -> int:
    """Total sales today in cents."""
    return int(load("order") or 0)
'''


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _use_test(root: Path, name: str) -> None:
    _write(root, f"tests/uses/test_{name}.py", "def test_use_case():\n    pass\n")


def _ok(root: Path, *argv: str) -> None:
    code, out, err = invoke(root, *argv)
    if code != 0:
        raise RuntimeError(f"seamful {' '.join(argv)} failed:\n{out}{err}")


def build(root: Path, drift: bool = False) -> Path:
    """Build the sample in `root` (an empty directory). Needs SEAMFUL_RECIPES_PATH set to the
    fixture recipes, and a git identity."""
    _ok(root, "init")
    _ok(root, "add", "pylang", "pycli", "--param", "package=bakery")
    bones_path = root / ".seamful/bones.toml"
    with bones_path.open("a") as bones:
        bones.write(BONES)
    _write(root, "src/bakery/__main__.py", ENTRY)
    for name, text in CODE.items():
        _write(root, f"src/bakery/{name if name.endswith('.py') else name + '.py'}", text)
    for parent in ("shop", "money", "platform"):
        _write(root, f"src/bakery/{parent}/__init__.py", "")
    _write(root, "tests/test_payments.py", "def test_charge():\n    pass\n")
    for name in ("browse", "order"):
        _use_test(root, name)
    _write(
        root,
        ".seamful/decisions.md",
        "# Decisions\n\n"
        "- Stripe for card payments: the bakery already has an account.\n"
        "- Files on disk, not a database: one shop, a few dozen orders a day.\n",
    )
    _ok(root, "agree", "first version: order and pay")

    bones_path.write_text(bones_path.read_text().replace(ORDERS_USES, NOTIFY_USES) + NOTIFY_BONES)
    _write(root, "src/bakery/platform/notify.py", NOTIFY)
    orders = root / "src/bakery/shop/orders.py"
    orders.write_text(
        "from bakery.platform.notify import confirm\n"
        + orders.read_text().replace(
            "        charge(1, total)\n",
            "        charge(1, total)\n"
            '        confirm(1, "customer@example.com")  # seam: use confirmation\n',
        )
    )
    _use_test(root, "confirmation")
    _ok(root, "agree", "confirmation emails")

    if drift:
        # in the code, not in the plan; and a use with no agreed connection
        _write(root, "src/bakery/reports.py", REPORTS)
        # in the plan, no code
        with bones_path.open("a") as bones:
            bones.write('\n[parts.loyalty]\npurpose = "Stamps and rewards"\n')
        # a new public function: the recorded shape differs
        catalog = root / "src/bakery/shop/catalog.py"
        catalog.write_text(
            catalog.read_text() + "\n\ndef set_stock(sku: str, count: int) -> None:\n"
            '    """Set how many are in stock."""\n'
        )
        # web reaches into store without an agreed connection
        web = root / "src/bakery/shop/web.py"
        web.write_text("from bakery.platform.store import load\n" + web.read_text())
    return root


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve()
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("SEAMFUL_RECIPES_PATH", str(FIX))
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    for key, value in {
        "GIT_AUTHOR_NAME": "Sample",
        "GIT_AUTHOR_EMAIL": "sample@example.com",
        "GIT_COMMITTER_NAME": "Sample",
        "GIT_COMMITTER_EMAIL": "sample@example.com",
    }.items():
        os.environ.setdefault(key, value)
    import subprocess

    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=target, check=True)
    build(target, drift="--drift" in sys.argv)
    print(target)
