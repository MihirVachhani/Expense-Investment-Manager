import secrets
import tempfile
import unittest
from pathlib import Path

from backend import personal
from backend.contracts import OwnerSetup
from backend.database import initialize, load_migrations, migrate
from backend.owner import OwnerStore
from backend.personal_models import AccountSetup


class ProductCase(unittest.TestCase):
    start_at_schema_four = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "products.db"
        self.m = load_migrations()
        self.identity = initialize(self.path, self.m[:4])
        old = OwnerStore(self.path, self.m[:4])
        self.token, s = old.setup(
            OwnerSetup(
                username="test.owner",
                password=secrets.token_urlsafe(24),
                setup_token=old.issue_proof()["setup_token"],
            )
        )
        self.csrf = s.csrf_token
        with old.access(self.token, write=True, csrf=self.csrf) as db:
            personal.setup_accounts(
                db,
                AccountSetup(
                    currency="INR",
                    opening_date="2020-01-01",
                    wallet_opening="0",
                    banks=[
                        dict(
                            name=f"Bank {i}",
                            bank_name=f"Bank {i}",
                            nickname=f"Bank {i}",
                            opening_balance="100000",
                        )
                        for i in (1, 2, 3)
                    ],
                ),
                "product-opening",
            )
        if self.start_at_schema_four:
            self.store = old
        else:
            self.assertEqual(migrate(self.path, self.m).dataset_id, self.identity.dataset_id)
            self.store = OwnerStore(self.path, self.m)

    def tx(self):
        return self.store.access(self.token, write=True, csrf=self.csrf)

    def read(self):
        return self.store.access(self.token)
