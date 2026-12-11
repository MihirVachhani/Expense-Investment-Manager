"""Engine-backed acceptance drill. Uses an isolated project, random port and disposable volume."""

import http.client
import json
import os
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    env = os.environ | {
        "COMPOSE_PROJECT_NAME": "trackercheck-" + secrets.token_hex(6),
        "TRACKER_PORT": str(port),
        "TRACKER_ORIGIN": origin,
        "TRACKER_DB_NAME": "tracker.sqlite3",
    }
    cli = [env["TRACKER_COMPOSE_BINARY"]] if env.get("TRACKER_COMPOSE_BINARY") else ["docker", "compose"]

    def compose(*args, capture=False, stdin=None):
        result = subprocess.run(
            [*cli, *args],
            cwd=ROOT,
            env=env,
            check=True,
            stdin=stdin,
            stdout=subprocess.PIPE if capture else None,
        )
        return result.stdout.decode().strip() if capture else None

    def command(*args):
        return json.loads(compose("exec", "-T", "app", "python", "-m", "backend", *args, capture=True))

    def api(method, route, *, data=None, cookie="", csrf="", key="", expected=200):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(
                method,
                "/api/v1/" + route,
                json.dumps(data) if data else None,
                {
                    "Origin": origin,
                    "Cookie": cookie,
                    "X-CSRF-Token": csrf,
                    "Content-Type": "application/json",
                    **({"Idempotency-Key": key} if key else {}),
                },
            )
            response = conn.getresponse()
            if response.status != expected:
                raise RuntimeError(f"{method} {route}: expected {expected}, got {response.status}")
            return json.loads(response.read()), response.getheader("Set-Cookie", "").split(";")[0]
        finally:
            conn.close()

    compose("--env-file", ".env.example", "config", "--quiet")
    compose("build")
    try:
        compose("run", "--rm", "app", "init")
        compose("up", "-d", "--wait", "--wait-timeout", "90")
        assert compose("exec", "-T", "app", "id", "-u", capture=True) == "10001"
        identity = command("check")
        credentials = {"username": "ci.owner", "password": secrets.token_urlsafe(24)}
        session, cookie = api(
            "POST",
            "setup",
            data=credentials | {"setup_token": command("setup-token")["setup_token"]},
            expected=201,
        )
        api("PATCH", "settings", data={"theme": "dark"}, cookie=cookie, csrf=session["csrf_token"])
        auth = {"cookie": cookie, "csrf": session["csrf_token"]}
        api(
            "POST",
            "accounts/setup",
            data={
                "currency": "INR",
                "opening_date": "2024-01-01",
                "wallet_opening": "0",
                "banks": [
                    {
                        "name": f"Account {n}",
                        "bank_name": f"Institution {n}",
                        "nickname": f"Bank {n}",
                        "opening_balance": "100",
                    }
                    for n in range(1, 4)
                ],
            },
            key="compose-opening",
            **auth,
        )
        transfer = {
            "kind": "transfer",
            "currency": "INR",
            "date": "2024-01-02",
            "source_id": 1,
            "destination_id": 4,
            "amount": "10.50",
        }
        receipt, _ = api("POST", "transactions", data=transfer, key="compose-withdrawal", **auth)
        report_route = "dashboards/personal?start=2024-01-01&end=2024-01-31"
        report, _ = api("GET", report_route, **auth)
        assert report["expense"] == "0.00" and report["book"]["accounts"][3]["balance"] == "10.50"
        api(
            "POST",
            "demat/setup",
            key="compose-brokers",
            data={
                "date": "2024-01-01",
                "currency": "INR",
                "brokers": [
                    dict(nickname=f"Desk {i}", broker_name=f"Broker {i}", bank_id=i, opening_balance="100")
                    for i in (1, 2)
                ],
            },
            **auth,
        )
        instrument, _ = api(
            "POST",
            "instruments",
            data=dict(name="Recovery ETF", symbol="DEMO", kind="ETF", quantity_scale=0, price_scale=2),
            expected=201,
            **auth,
        )
        fill = dict(
            kind="buy",
            broker_id=1,
            instrument_id=instrument["id"],
            currency="INR",
            date="2024-01-03",
            price="10",
            quantity="2",
            charges={"gst": "0.01"},
        )
        api("POST", "investments/commands", data=fill, key="compose-buy", **auth)
        sale = fill | {
            "kind": "sell",
            "quantity": "1",
            "price": "12",
            "timing": "pending",
            "charges": {"brokerage": "0.02"},
        }
        sale_receipt, _ = api("POST", "investments/commands", data=sale, key="compose-sale", **auth)
        investment_route = "dashboards/investments?as_of=2024-01-31"
        fd_terms = dict(
            currency="INR",
            name="Recovery deposit",
            reference="FD-recovery",
            bank="Issuer",
            bank_id=2,
            principal="20",
            start_date="2024-04-01",
            maturity_date="2025-04-01",
            rate="8",
            interest_type="simple",
            treatment="at_maturity",
            day_count="ACT/365F",
            anchor="unknown",
            stub="unknown",
            rounding="final",
        )
        fd_receipt, _ = api("POST", "fixed-deposits", data=fd_terms, key="compose-deposit", **auth)
        issue, _ = api(
            "POST",
            "ipos",
            expected=201,
            data=dict(
                currency="INR",
                name="Recovery issue",
                instrument=dict(
                    name="Recovery stock", symbol="RECO", kind="Stock", quantity_scale=0, price_scale=2
                ),
                open_date="2024-04-01",
                close_date="2024-04-03",
                lot_size=1,
                band_low="14",
                band_high="15",
            ),
            **auth,
        )
        api(
            "POST",
            "ipo-applications",
            key="compose-application",
            data=dict(
                currency="INR",
                offer_id=issue["id"],
                ownership="friend_receivable",
                friend="Recovery applicant",
                apply_account="External custody",
                external_payment_account="External bank",
                bank_id=1,
                rail="lien",
                date="2024-04-02",
                applied_lots=1,
                ipo_price="14.97",
                value="15",
                reference="App-1",
            ),
            **auth,
        )
        api(
            "POST",
            "ipo-applications/1/events",
            data=dict(
                currency="INR", date="2024-04-02", action="advance", amount="15", reference="Advance-1"
            ),
            key="compose-advance",
            **auth,
        )
        split = dict(
            currency="INR",
            date="2024-04-10",
            bank_id=3,
            amount="8",
            reference="Return-1",
            splits=[dict(app_id=1, principal="6", profit="2", entitlement="3", final=True)],
        )
        split_receipt, _ = api("POST", "ipo-receipts", data=split, key="compose-split", **auth)
        fd_route = "fixed-deposits?as_of=2024-05-01"
        ipo_route = "dashboards/ipo?as_of=2024-05-01"
        fd_report, _ = api("GET", fd_route, **auth)
        ipo_report, _ = api("GET", ipo_route, **auth)
        assert (
            fd_report["estimated_maturity"] == "21.60"
            and ipo_report["totals"]["principal_due"] == "9.00"
            and ipo_report["totals"]["profit_due"] == "1.00"
        )
        positions, _ = api("GET", investment_route, **auth)
        assert positions["performance"]["realized"] == "1.98"
        analytics_routes = (
            "dashboards/overview?as_of=2024-05-01",
            "reports?section=ipo&month=2024-04&transaction_type=receipt",
        )
        analytics = {u: api("GET", u, **auth)[0] for u in analytics_routes}
        assert analytics[analytics_routes[1]]["total_rows"] == 1
        command("backup", "/data/snapshots/verified.sqlite3")
        with tempfile.TemporaryDirectory() as directory:
            export = Path(directory) / "verified.sqlite3"
            compose("cp", "app:/data/snapshots/verified.sqlite3", str(export))
            compose("down", "-v")  # Only this randomly named disposable project.
            with export.open("rb") as snapshot:
                compose(
                    "run",
                    "--rm",
                    "-T",
                    "--entrypoint",
                    "python",
                    "app",
                    "-c",
                    "import shutil,sys; f=open('/data/import.sqlite3','xb'); shutil.copyfileobj(sys.stdin.buffer,f); f.close()",
                    stdin=snapshot,
                )
            compose("run", "--rm", "app", "restore", "/data/import.sqlite3", "/data/recovered.sqlite3")
        env["TRACKER_DB_NAME"] = "recovered.sqlite3"
        compose("up", "-d", "--wait", "--wait-timeout", "90")
        assert command("check") == identity
        api("GET", "session", cookie=cookie, expected=401)
        restored, cookie = api("POST", "session", data=credentials)
        assert restored["preferences"]["theme"] == "dark"
        auth = {"cookie": cookie, "csrf": restored["csrf_token"]}
        assert api("POST", "transactions", data=transfer, key="compose-withdrawal", **auth)[0] == receipt
        assert api("GET", report_route, **auth)[0] == report
        assert api("POST", "investments/commands", data=sale, key="compose-sale", **auth)[0] == sale_receipt
        assert api("GET", investment_route, **auth)[0] == positions
        for url, expected in analytics.items():
            assert api("GET", url, **auth)[0] == expected
        assert api("GET", fd_route, **auth)[0] == fd_report and api("GET", ipo_route, **auth)[0] == ipo_report
        assert api("POST", "fixed-deposits", data=fd_terms, key="compose-deposit", **auth)[0] == fd_receipt
        assert api("POST", "ipo-receipts", data=split, key="compose-split", **auth)[0] == split_receipt
        print(
            "Compose install, owner login, non-root storage, financial journal/report recovery and session invalidation passed."
        )
    finally:
        compose("down", "-v")


if __name__ == "__main__":
    main()
