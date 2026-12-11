"""Exercise the installed server, public CLI and actual HTTP responses on loopback."""

import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from backend.config import ROOT
from backend.database import initialize, load_migrations


def installed_browser():
    edge = Path(os.environ.get("PROGRAMFILES(X86)", ".")) / "Microsoft/Edge/Application/msedge.exe"
    return (
        os.getenv("TRACKER_BROWSER")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
        or (str(edge) if edge.is_file() else None)
    )


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "book.sqlite3"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.env = os.environ | {
            "TRACKER_DATABASE": str(self.path),
            "TRACKER_HOST": "127.0.0.1",
            "TRACKER_PORT": str(self.port),
            "TRACKER_ORIGIN": self.origin,
            "TRACKER_BIND_MODE": "local",
        }
        self.command = [sys.executable, "-m", "backend"]

    def cli(self, *args, success=True):
        result = subprocess.run(
            [*self.command, *map(str, args)],
            check=False,
            env=self.env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def request(self, method, path, data=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            connection.request(
                method,
                path,
                None if data is None else json.dumps(data),
                {"Content-Type": "application/json", **(headers or {})},
            )
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    @contextmanager
    def server(self):
        process = subprocess.Popen(
            [*self.command, "serve"],
            cwd=ROOT,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self.fail(f"Server exited: {process.communicate()[0]}")
                try:
                    if self.request("GET", "/api/health")[0] == 200:
                        break
                except OSError:
                    pass
                time.sleep(0.05)
            else:
                self.fail("Server did not become ready")
            yield
        finally:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=10)

    def test_normal_installation_upgrade_and_recovery_commands(self):
        self.cli("serve", success=False)
        self.assertFalse(self.path.exists())
        old = self.root / "baseline.sqlite3"
        baseline = initialize(old, load_migrations()[:1])
        self.cli("--database", old, "backup", self.path)
        self.assertIn("pending", self.cli("serve", success=False))
        identity = self.cli("migrate")
        self.assertEqual(
            identity, {"dataset_id": baseline.dataset_id, "schema_version": len(load_migrations())}
        )
        self.assertIn("already exists", self.cli("init", success=False))
        self.assertEqual(self.cli("migrate"), identity)
        self.assertEqual(self.cli("check"), identity)
        snapshot, recovery = self.root / "backups" / "manual.sqlite3", self.root / "recovered.sqlite3"
        with self.server():
            self.assertEqual(self.cli("backup", snapshot), identity)
        self.assertEqual(self.cli("restore", snapshot, recovery), identity)
        self.assertIn("already exists", self.cli("restore", snapshot, self.path, success=False))
        self.path.rename(self.root / "original-offline.sqlite3")
        self.assertEqual(self.cli("--database", recovery, "check"), identity)
        self.env["TRACKER_DATABASE"] = str(recovery)
        with self.server():
            self.assertEqual(
                json.loads(self.request("GET", "/api/health")[2]),
                {"status": "ready", "schema_version": len(load_migrations())},
            )
        self.assertFalse(self.path.exists())

    def test_http_assets_methods_and_readiness_loss(self):
        self.cli("init")
        with self.server():
            index = self.request("GET", "/")[2].decode()
            assets = re.findall(r'(?:src|href)="(/assets/[^" ]+)"', index)
            self.assertTrue(
                any(a.endswith(".js") for a in assets) and any(a.endswith(".css") for a in assets)
            )
            for path in ["/", *assets]:
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                mime = "html" if path == "/" else "css" if path.endswith(".css") else "javascript"
                self.assertIn(mime, headers["Content-Type"])
                self.assertEqual(len(body), int(headers["Content-Length"]))
                head, meta, empty = self.request("HEAD", path)
                self.assertEqual((head, meta["Content-Length"], empty), (200, str(len(body)), b""))
            self.assertEqual(self.request("GET", "/data/book.sqlite3")[0], 404)
            status, headers, _ = self.request("POST", "/api/health")
            self.assertEqual(status, 405)
            self.assertEqual({m.strip() for m in headers["Allow"].split(",")}, {"GET", "HEAD"})
            self.path.rename(self.root / "offline.sqlite3")
            status, _, body = self.request("GET", "/api/health")
            self.assertEqual((status, json.loads(body)), (503, {"status": "unavailable"}))
            self.assertFalse(self.path.exists())

    def test_status_page_in_a_real_browser(self):
        browser = installed_browser()
        if not browser:
            self.skipTest(
                "Set TRACKER_BROWSER to a Chrome/Edge/Chromium executable for the rendered UI check."
            )
        self.cli("init")
        with self.server():

            def render(profile):
                result = subprocess.run(
                    [
                        browser,
                        "--headless",
                        "--disable-gpu",
                        "--no-first-run",
                        "--disable-background-networking",
                        "--disable-extensions",
                        "--disable-sync",
                        f"--user-data-dir={self.root / profile}",
                        "--virtual-time-budget=5000",
                        "--dump-dom",
                        f"{self.origin}/status",
                    ],
                    capture_output=True,
                    check=False,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=35,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            self.assertIn('data-state="ready">Ready<', render("ready-profile"))
            self.path.rename(self.root / "offline.sqlite3")
            self.assertIn('data-state="unavailable">Unavailable<', render("offline-profile"))

    def test_http_owner_gates_and_preference_persistence_across_restart_and_restore(self):
        self.cli("init")
        proof = self.cli("setup-token")["setup_token"]
        creds = {"username": "Case.Owner", "password": secrets.token_urlsafe(24)}
        origin = {"Origin": self.origin}
        with self.server():
            self.assertEqual(self.request("GET", "/app/settings")[:1], (303,))
            self.assertEqual(self.request("GET", "/api/v1/settings")[0], 401)
            self.assertEqual(self.request("POST", "/api/v1/setup", creds | {"setup_token": proof})[0], 403)
            status, _, body = self.request(
                "POST", "/api/v1/setup", creds | {"password": "tiny", "setup_token": proof}, origin
            )
            self.assertEqual(status, 422)
            self.assertNotIn(proof.encode(), body)
            status, headers, body = self.request(
                "POST", "/api/v1/setup", creds | {"setup_token": proof}, origin
            )
            self.assertEqual(status, 201, body)
            cookie = headers["Set-Cookie"].split(";")[0]
            self.assertIn("httponly", headers["Set-Cookie"].lower())
            self.assertIn("samesite=strict", headers["Set-Cookie"].lower())
            view = json.loads(body)
            self.assertEqual((view["username"], view["preferences"]["currency"]), ("case.owner", "INR"))
            browser = origin | {"Cookie": cookie, "X-CSRF-Token": view["csrf_token"]}
            self.assertEqual(
                self.request("PATCH", "/api/v1/settings", {"theme": "dark"}, origin | {"Cookie": cookie})[0],
                403,
            )
            self.assertEqual(
                self.request("PATCH", "/api/v1/settings", {"currency": "JPY", "theme": "dark"}, browser)[0],
                200,
            )
            self.assertEqual(
                self.request("PATCH", "/api/v1/settings", {"timezone": "Unknown/Zone"}, browser)[0], 422
            )
            self.assertEqual(self.request("GET", "/app/settings", headers=browser)[0], 200)
            snapshot = self.root / "saved.db"
            self.cli("backup", snapshot)
        with self.server():
            view = json.loads(self.request("GET", "/api/v1/session", headers=browser)[2])
            self.assertEqual((view["preferences"]["theme"], view["preferences"]["currency"]), ("dark", "JPY"))
        recovery = self.root / "recovered.db"
        self.cli("restore", snapshot, recovery)
        self.env["TRACKER_DATABASE"] = str(recovery)
        with self.server():
            self.assertEqual(self.request("GET", "/api/v1/session", headers=browser)[0], 401)
            self.assertEqual(json.loads(self.request("GET", "/api/v1/setup")[2]), {"required": False})
            status, headers, body = self.request("POST", "/api/v1/session", creds, origin)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["preferences"]["currency"], "JPY")
            browser.update(
                {
                    "Cookie": headers["Set-Cookie"].split(";")[0],
                    "X-CSRF-Token": json.loads(body)["csrf_token"],
                }
            )
            self.assertEqual(self.request("DELETE", "/api/v1/session", headers=browser)[0], 204)
            self.assertEqual(self.request("GET", "/api/v1/session", headers=browser)[0], 401)

    def test_host_accepts_only_configured_authority_and_equivalent_default_port(self):
        self.cli("init")
        for origin, accepted, rejected in (
            ("http://[::1]", ("[::1]", "[::1]:80"), ("[::1]:443", "localhost:80")),
            (
                "https://Book.Example:443",
                ("book.example", "BOOK.EXAMPLE:443"),
                ("book.example:80", "book.example:8443"),
            ),
            ("https://book.example:8443", ("book.example:8443",), ("book.example", "book.example:443")),
        ):
            self.env["TRACKER_ORIGIN"] = origin
            with self.server():
                for host in (*accepted, *rejected):
                    with self.subTest(origin=origin, host=host):
                        status, _, body = self.request("GET", "/api/v1/setup", headers={"Host": host})
                        self.assertEqual(status, 200 if host in accepted else 400)
                        if host in rejected:
                            self.assertEqual(json.loads(body)["code"], "wrong_host")

    def test_app_root_redirects_directly_according_to_session(self):
        self.cli("init")
        proof = self.cli("setup-token")["setup_token"]

        def check_roots(target, headers=None):
            for path in ("/app", "/app/"):
                for method in ("GET", "HEAD"):
                    with self.subTest(path=path, method=method, target=target):
                        status, meta, _ = self.request(method, path, headers=headers)
                        self.assertEqual((status, meta["Location"]), (303, target))

        with self.server():
            check_roots("/?next=overview")
            status, meta, _ = self.request(
                "POST",
                "/api/v1/setup",
                {"username": "test.owner", "password": secrets.token_urlsafe(24), "setup_token": proof},
                {"Origin": self.origin},
            )
            self.assertEqual(status, 201)
            check_roots("/app/overview", {"Cookie": meta["Set-Cookie"].split(";")[0]})

    def test_https_origin_issues_secure_host_only_cookie(self):
        self.cli("init")
        proof = self.cli("setup-token")["setup_token"]
        self.env["TRACKER_ORIGIN"] = "https://Book.Example:443"
        with self.server():
            status, headers, _ = self.request(
                "POST",
                "/api/v1/setup",
                {"username": "test.owner", "password": secrets.token_urlsafe(24), "setup_token": proof},
                {"Host": "book.example", "Origin": "https://book.example"},
            )
            self.assertEqual(status, 201)
            flags = {v.strip().lower() for v in headers["Set-Cookie"].split(";")[1:]}
            self.assertTrue({"secure", "httponly", "samesite=strict", "path=/"} <= flags)
            self.assertFalse(any(v.startswith("domain=") for v in flags))
            self.assertEqual(headers["Cache-Control"], "no-store")

    def test_desktop_and_phone_owner_workflow_in_browser(self):
        self.run_browser_script("browser-check.mjs")

    def test_fixed_deposit_creation_actual_maturity_and_dashboard(self):
        self.run_browser_script("fd-check.mjs")

    def test_ipo_application_cash_settlement_and_lost_reply_in_browser(self):
        self.run_browser_script("ipo-check.mjs")

    def test_analytics_dashboards_filters_source_and_automatic_refresh_in_browser(self):
        self.run_browser_script("analytics-check.mjs")

    def test_report_reads_are_private_and_passive_refresh_does_not_extend_idle_session(self):
        from backend.storage import connect

        self.cli("init")
        proof = self.cli("setup-token")["setup_token"]
        origin = {"Origin": self.origin}
        with self.server():
            for route in (
                "dashboards/overview",
                "reports",
                "reports/options",
                "reports/revision",
                "reports/events/1",
            ):
                self.assertEqual(self.request("GET", "/api/v1/" + route)[0], 401)
            status, meta, _ = self.request(
                "POST",
                "/api/v1/setup",
                dict(username="report.owner", password=secrets.token_urlsafe(24), setup_token=proof),
                origin,
            )
            self.assertEqual(status, 201)
            auth = {"Cookie": meta["Set-Cookie"].split(";")[0]}
            idle = int(time.time()) - 125
            with connect(self.path, writable=True) as db:
                db.execute("UPDATE sessions SET last_seen_at=?", (idle,))
            self.assertEqual(self.request("GET", "/api/v1/reports/revision", headers=auth)[0], 200)
            passive = auth | {"X-Tracker-Refresh": "background"}
            for route in (
                "dashboards/overview",
                "reports/options",
                "reports?section=ipo&month=2024-02",
                "accounts",
                "dashboards/personal",
                "dashboards/investments",
                "dashboards/ipo",
                "fixed-deposits",
            ):
                status, headers, _ = self.request("GET", "/api/v1/" + route, headers=passive)
                self.assertEqual((status, headers["Cache-Control"]), (200, "no-store"))
            with connect(self.path) as db:
                self.assertEqual(db.execute("SELECT last_seen_at FROM sessions").fetchone()[0], idle)
            self.assertEqual(
                self.request("GET", "/api/v1/reports?month=2024-02&year=2024", headers=auth)[0], 422
            )
            self.assertEqual(
                self.request("GET", "/api/v1/reports?unsupported_filter=1", headers=auth)[0], 422
            )
            self.assertEqual(self.request("POST", "/api/v1/reports", {}, origin | passive)[0], 405)
            self.assertEqual(self.request("GET", "/api/v1/reports", headers=auth)[0], 200)
            with connect(self.path) as db:
                self.assertGreater(db.execute("SELECT last_seen_at FROM sessions").fetchone()[0], idle)

    def test_personal_finance_browser_journey_and_lost_transfer_response(self):
        self.run_browser_script("personal-check.mjs")

    def test_broker_stock_etf_journey_partial_multiple_sales_and_retry(self):
        self.run_browser_script("investment-check.mjs")

    def test_broker_stale_drafts_and_distinct_remounted_intents(self):
        self.run_browser_script("investment-drafts-check.mjs")

    def test_personal_api_permissions_currency_lock_and_recovery(self):
        identity = self.cli("init")
        proof = self.cli("setup-token")["setup_token"]
        credentials = {"username": "book.owner", "password": secrets.token_urlsafe(24)}
        origin = {"Origin": self.origin}
        with self.server():
            self.assertEqual(self.request("GET", "/api/v1/dashboards/personal")[0], 401)
            status, meta, body = self.request(
                "POST", "/api/v1/setup", credentials | {"setup_token": proof}, origin
            )
            self.assertEqual(status, 201)
            auth = origin | {
                "Cookie": meta["Set-Cookie"].split(";")[0],
                "X-CSRF-Token": json.loads(body)["csrf_token"],
            }
            c = json.loads(self.request("GET", "/api/v1/categories", headers=auth)[2])
            self.assertEqual(len(c), 10)
            setup = {
                "currency": "INR",
                "opening_date": "2024-01-01",
                "wallet_opening": "0",
                "banks": [
                    {
                        "name": f"Account {i}",
                        "bank_name": f"Bank {i}",
                        "nickname": f"Bank {i}",
                        "opening_balance": "100",
                    }
                    for i in range(3)
                ],
            }
            self.assertEqual(self.request("POST", "/api/v1/accounts/setup", setup, auth)[0], 422)
            key = {"Idempotency-Key": "http-setup"}
            self.assertEqual(
                self.request(
                    "POST", "/api/v1/accounts/setup", setup, origin | key | {"Cookie": auth["Cookie"]}
                )[0],
                403,
            )
            self.assertEqual(self.request("POST", "/api/v1/accounts/setup", setup, auth | key)[0], 200)
            self.assertEqual(self.request("PATCH", "/api/v1/settings", {"currency": "JPY"}, auth)[0], 409)
            expense = {
                "kind": "expense",
                "currency": "INR",
                "date": "2024-02-29",
                "amount": "10.11",
                "source_id": 1,
                "mode": "UPI",
                "category_id": 1,
            }
            bad = self.request(
                "POST",
                "/api/v1/transactions",
                expense | {"amount": 10.11},
                auth | {"Idempotency-Key": "http-spend"},
            )
            self.assertEqual(bad[0], 422)
            status, _, body = self.request(
                "POST", "/api/v1/transactions", expense, auth | {"Idempotency-Key": "http-spend"}
            )
            self.assertEqual(status, 200, body)
            receipt = json.loads(body)
            self.assertEqual(
                json.loads(self.request("GET", "/api/v1/commands/http-spend", headers=auth)[2]), receipt
            )
            url = "/api/v1/dashboards/personal?start=2024-02-29&end=2024-02-29"
            before = json.loads(self.request("GET", url, headers=auth)[2])
            self.assertEqual(before["net_savings"], "-10.11")
            history = json.loads(self.request("GET", "/api/v1/daily-spend?source_id=1", headers=auth)[2])
            self.assertEqual(
                (history["items"][0]["day"], history["items"][0]["account_change"]), ("Thursday", "-10.11")
            )
            broker_setup = {
                "currency": "INR",
                "date": "2024-01-01",
                "brokers": [
                    dict(nickname=f"Desk {i}", broker_name=f"Broker {i}", bank_id=i, opening_balance="100")
                    for i in (1, 2)
                ],
            }
            broker_url = "/api/v1/dashboards/investments?as_of=2024-03-01"
            self.assertEqual(self.request("GET", broker_url)[0], 401)
            self.assertEqual(
                self.request(
                    "POST",
                    "/api/v1/demat/setup",
                    broker_setup,
                    origin | {"Cookie": auth["Cookie"], "Idempotency-Key": "http-brokers"},
                )[0],
                403,
            )
            self.assertEqual(
                self.request(
                    "POST", "/api/v1/demat/setup", broker_setup, auth | {"Idempotency-Key": "http-brokers"}
                )[0],
                200,
            )
            status, _, body = self.request(
                "POST",
                "/api/v1/instruments",
                dict(name="Ledger ETF", symbol="TEST", kind="ETF", quantity_scale=0, price_scale=3),
                auth,
            )
            self.assertEqual(status, 201)
            iid = json.loads(body)["id"]
            buy = dict(
                kind="buy",
                broker_id=1,
                currency="INR",
                date="2024-02-29",
                instrument_id=iid,
                quantity="2",
                price="10",
                charges={"brokerage": "0.01"},
            )
            self.assertEqual(
                self.request(
                    "POST", "/api/v1/investments/commands", buy, auth | {"Idempotency-Key": "http-fill-buy"}
                )[0],
                200,
            )
            sell = buy | {
                "kind": "sell",
                "quantity": "1",
                "price": "11",
                "charges": {"brokerage": "0.02"},
                "timing": "pending",
            }
            sell_key = {"Idempotency-Key": "http-fill-sell"}
            status, _, body = self.request("POST", "/api/v1/investments/commands", sell, auth | sell_key)
            self.assertEqual(status, 200)
            sold = json.loads(body)
            broker_before = json.loads(self.request("GET", broker_url, headers=auth)[2])
            self.assertEqual(broker_before["performance"]["realized"], "0.98")
            self.assertEqual(broker_before["pending_proceeds"], "10.98")
            fd_url = "/api/v1/fixed-deposits?as_of=2024-06-01"
            ipo_url = "/api/v1/dashboards/ipo?as_of=2024-06-01"
            for protected in (fd_url, ipo_url):
                self.assertEqual(self.request("GET", protected)[0], 401)

            def post_product(path, value, key, expected=200):
                status, _, body = self.request(
                    "POST", "/api/v1/" + path, value, auth | {"Idempotency-Key": key}
                )
                self.assertEqual(status, expected, body)
                return json.loads(body)

            fd = dict(
                currency="INR",
                name="Recovery FD",
                reference="FD-HTTP",
                bank="Issuer",
                bank_id=1,
                principal="40",
                rate="8",
                start_date="2024-04-01",
                maturity_date="2025-04-01",
                interest_type="simple",
                treatment="at_maturity",
                day_count="ACT/365F",
                anchor="unknown",
                stub="unknown",
                rounding="final",
            )
            self.assertEqual(
                self.request(
                    "POST",
                    "/api/v1/fixed-deposits",
                    fd,
                    origin | {"Cookie": auth["Cookie"], "Idempotency-Key": "http-fd-open"},
                )[0],
                403,
            )
            fd_receipt = post_product("fixed-deposits", fd, "http-fd-open")
            offer = post_product(
                "ipos",
                dict(
                    currency="INR",
                    name="Recovery issue",
                    open_date="2024-05-01",
                    close_date="2024-05-02",
                    lot_size=1,
                    band_low="14",
                    band_high="15",
                    instrument=dict(
                        name="Recovery issue", symbol="RESTORE", kind="Stock", quantity_scale=0, price_scale=2
                    ),
                ),
                "http-offer",
                201,
            )
            post_product(
                "ipo-applications",
                dict(
                    currency="INR",
                    offer_id=offer["id"],
                    ownership="friend_receivable",
                    friend="Recovery friend",
                    apply_account="External Demat",
                    external_payment_account="External bank",
                    bank_id=2,
                    rail="lien",
                    date="2024-05-01",
                    applied_lots=1,
                    ipo_price="14.97",
                    value="15",
                    reference="application-1",
                ),
                "http-application",
            )
            post_product(
                "ipo-applications/1/events",
                dict(currency="INR", date="2024-05-01", reference="advance-1", action="advance", amount="15"),
                "http-advance",
            )
            split = dict(
                currency="INR",
                date="2024-05-10",
                bank_id=3,
                reference="split-1",
                amount="8",
                splits=[dict(app_id=1, principal="6", profit="2", entitlement="3", final=True)],
            )
            split_receipt = post_product("ipo-receipts", split, "http-split")
            # Financial balances are dated, but the instrument catalogue now also includes the registered IPO stock.
            portfolio_at_backup = json.loads(self.request("GET", broker_url, headers=auth)[2])
            self.assertEqual(portfolio_at_backup["positions"], broker_before["positions"])
            fd_before = json.loads(self.request("GET", fd_url, headers=auth)[2])
            ipo_before = json.loads(self.request("GET", ipo_url, headers=auth)[2])
            self.assertEqual(fd_before["estimated_maturity"], "43.20")
            self.assertEqual(
                (ipo_before["totals"]["principal_due"], ipo_before["totals"]["profit_due"]), ("9.00", "1.00")
            )
            snapshot = self.root / "personal-backup.db"
            analytics_urls = (
                "/api/v1/dashboards/overview?as_of=2024-06-01",
                "/api/v1/reports?section=ipo&month=2024-05&transaction_type=receipt",
            )
            analytics_before = {
                u: json.loads(self.request("GET", u, headers=auth)[2]) for u in analytics_urls
            }
            self.assertEqual(analytics_before[analytics_urls[0]]["net_worth"], "493.87")
            self.assertEqual(analytics_before[analytics_urls[1]]["total_rows"], 1)
            self.assertEqual(self.cli("backup", snapshot), identity)
        restored = self.root / "restored-personal.db"
        self.assertEqual(self.cli("restore", snapshot, restored), identity)
        self.env["TRACKER_DATABASE"] = str(restored)
        with self.server():
            self.assertEqual(self.request("GET", url, headers=auth)[0], 401)
            status, meta, body = self.request("POST", "/api/v1/session", credentials, origin)
            self.assertEqual(status, 200)
            auth.update(
                {"Cookie": meta["Set-Cookie"].split(";")[0], "X-CSRF-Token": json.loads(body)["csrf_token"]}
            )
            self.assertEqual(json.loads(self.request("GET", url, headers=auth)[2]), before)
            for u, expected in analytics_before.items():
                self.assertEqual(json.loads(self.request("GET", u, headers=auth)[2]), expected)
            self.assertEqual(
                json.loads(self.request("GET", broker_url, headers=auth)[2]), portfolio_at_backup
            )
            self.assertEqual(json.loads(self.request("GET", fd_url, headers=auth)[2]), fd_before)
            self.assertEqual(json.loads(self.request("GET", ipo_url, headers=auth)[2]), ipo_before)
            self.assertEqual(post_product("fixed-deposits", fd, "http-fd-open"), fd_receipt)
            self.assertEqual(post_product("ipo-receipts", split, "http-split"), split_receipt)
            self.assertEqual(
                json.loads(self.request("POST", "/api/v1/investments/commands", sell, auth | sell_key)[2]),
                sold,
            )
            self.assertEqual(
                json.loads(
                    self.request(
                        "POST", "/api/v1/transactions", expense, auth | {"Idempotency-Key": "http-spend"}
                    )[2]
                ),
                receipt,
            )

    def run_browser_script(self, script):
        browser = installed_browser()
        if not browser:
            self.skipTest("Set TRACKER_BROWSER to run the responsive browser acceptance test.")
        self.cli("init")
        proof = self.cli("setup-token")["setup_token"]
        with self.server():
            result = subprocess.run(
                ["node", f"scripts/{script}"],
                check=False,
                cwd=ROOT / "frontend",
                env=self.env | {"TRACKER_BROWSER": browser, "TEST_SETUP_PROOF": proof},
                capture_output=True,
                text=True,
                timeout=100,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_vite_dev_proxy_uses_the_browser_origin_for_owner_commands(self):
        self.cli("init")
        token = self.cli("setup-token")["setup_token"]
        with socket.socket() as reserved, socket.socket() as sock:
            reserved.bind(("127.0.0.1", self.port))
            sock.bind(("127.0.0.1", 0))
            dev_port = sock.getsockname()[1]
        dev_origin = f"http://127.0.0.1:{dev_port}"
        self.env["TRACKER_ORIGIN"] = dev_origin
        with self.server(), tempfile.TemporaryFile() as vite_log:
            vite = subprocess.Popen(
                ["node", "node_modules/vite/bin/vite.js", "--port", str(dev_port)],
                cwd=ROOT / "frontend",
                env=self.env
                | {"TRACKER_DEV_API": self.origin, "TRACKER_VITE_CACHE_DIR": str(self.root / "vite-cache")},
                stdout=vite_log,
                stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if vite.poll() is not None:
                        vite_log.seek(0)
                        self.fail(f"Vite exited before readiness: {vite_log.read().decode(errors='replace')}")
                    connection = http.client.HTTPConnection("127.0.0.1", dev_port, timeout=3)
                    try:
                        connection.request("GET", "/api/v1/setup")
                        response = connection.getresponse()
                        self.assertEqual(
                            (response.status, json.loads(response.read())), (200, {"required": True})
                        )
                        break
                    except OSError:
                        time.sleep(0.1)
                    finally:
                        connection.close()
                else:
                    vite.terminate()
                    vite.wait(timeout=10)
                    vite_log.seek(0)
                    self.fail(f"Vite proxy did not become ready: {vite_log.read().decode(errors='replace')}")
                connection = http.client.HTTPConnection("127.0.0.1", dev_port, timeout=5)
                try:
                    data = {
                        "username": "dev.owner",
                        "password": secrets.token_urlsafe(24),
                        "setup_token": token,
                    }
                    connection.request(
                        "POST",
                        "/api/v1/setup",
                        json.dumps(data),
                        {"Content-Type": "application/json", "Origin": dev_origin},
                    )
                    response = connection.getresponse()
                    self.assertEqual(
                        (response.status, json.loads(response.read())["username"]), (201, "dev.owner")
                    )
                finally:
                    connection.close()
            finally:
                if vite.poll() is None:
                    vite.terminate()
                vite.wait(timeout=10)
