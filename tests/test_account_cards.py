"""Bank-card metadata and immutable ownership; all identifiers synthetic."""

import os
import sqlite3
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from fin.domain.accounts import (
    AccountKind,
    Bank,
    BankCard,
    CashAccount,
    OpeningBalance,
    OpeningSnapshot,
)
from fin.domain.money import Money
from fin.persistence import SCHEMA_VERSION, SQLiteCashRepository
from fin.persistence.sqlite_bank import (
    _SCHEMA,
    _SCHEMA_V2,
    _SCHEMA_V3,
    _SCHEMA_V4,
    _SCHEMA_V5,
    _SCHEMA_V6,
    _SCHEMA_V7,
)
from fin.web import create_app


def test_cards_share_bank_account_balance_and_do_not_create_money(tmp_path):
    path = tmp_path / "fictional.sqlite3"
    with SQLiteCashRepository(path) as repo:
        repo.add_bank(Bank("demo", "Fictional Bank"))
        account = CashAccount("money", "Operating", "UAH", AccountKind.BANK, "demo")
        repo.add_account(account)
        repo.save_opening_snapshot(
            OpeningSnapshot(
                date(2028, 1, 1), (OpeningBalance("money", Money(Decimal("99"), "UAH")),)
            )
        )
        repo.add_card(BankCard("a", "money", "Digital", "Visa", "0000"))
        repo.add_card(BankCard("b", "money", "Plastic", "Mastercard", "1111"))
        assert [card.last_four for card in repo.list_cards()] == ["0000", "1111"]
        assert repo.balances_on(date(2028, 1, 1)) == {"money": Money(Decimal("99"), "UAH")}
        with pytest.raises(ValueError, match="cards|карты"):
            repo.plan_delete("account", "money")
        card = repo.get_card("a")
        with pytest.raises(ValueError, match="another"):
            repo.update_card(
                BankCard(card.id, "different", card.name, card.provider, card.last_four)
            )
    with SQLiteCashRepository(path) as repo:
        assert len(repo.list_cards()) == 2
        plan = repo.plan_delete("card", "a")
        assert plan.counts == (("Банковские карты", 1),)


def test_card_input_never_accepts_full_pan_and_cash_is_not_a_card_account(tmp_path):
    with pytest.raises(ValueError, match="last four"):
        BankCard("a", "acc", "Card", "Visa", "1234567890123456")
    with pytest.raises(ValueError, match="provider"):
        BankCard("a", "acc", "Card", "Invalid", "1234")
    with SQLiteCashRepository(tmp_path / "invented.sqlite3") as repo:
        repo.add_account(CashAccount("cash", "Pocket", "UAH", AccountKind.CASH))
        with pytest.raises(ValueError, match="bank account"):
            repo.add_card(BankCard("a", "cash", "Card", "Visa", "0000"))


def test_iban_validation_and_link_normalization():
    bank = Bank("demo", "Fictional", "www.google.com", "https://example.org")
    assert bank.website_url == "https://www.google.com"
    with pytest.raises(ValueError, match="HTTPS"):
        Bank("demo", "Fictional", "http://example.org")
    with pytest.raises(ValueError, match="IBAN"):
        CashAccount("a", "Account", "UAH", AccountKind.BANK, iban="UA00INVALID")


def test_web_cards_and_dated_balance_adjustment_are_separate_from_opening(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "private"))
    path = tmp_path / "fictional-ui.sqlite3"
    with SQLiteCashRepository(path) as repo:
        repo.add_bank(Bank("b", "Demo Bank"))
        repo.add_account(CashAccount("a", "Daily", "UAH", AccountKind.BANK, "b"))
        repo.save_opening_snapshot(
            OpeningSnapshot(date(2028, 1, 1), (OpeningBalance("a", Money(Decimal("100"), "UAH")),))
        )
    with TestClient(create_app(path), base_url="http://localhost") as client:
        token = client.app.state.csrf_token
        detail = client.get("/bank?area=money&target=bank:b&as_of=2028-02-01").text
        assert 'data-prefill-bank="b"' in detail
        assert 'data-form-id="form-card"' in detail
        source = client.get("/bank/forms?as_of=2028-02-01").text
        assert 'id="form-card"' in source
        assert 'name="last_four"' in source
        assert 'name="iban"' in source
        assert (
            client.post(
                "/bank/card",
                data={
                    "csrf": token,
                    "account_id": "a",
                    "name": "Digital",
                    "provider": "Visa",
                    "last_four": "0000",
                },
                follow_redirects=False,
            ).status_code
            == 303
        )
        shown = client.get("/bank?area=money&target=a&as_of=2028-02-01").text
        assert "•••• 0000" in shown
        assert 'data-edit-action="/bank/adjust_balance"' in shown
        data = {
            "csrf": token,
            "id": "a",
            "baseline": "100",
            "observed": "125",
            "effective_on": "2028-02-01",
            "reason": "Synthetic reconciliation",
        }
        assert (
            client.post("/bank/adjust_balance", data=data, follow_redirects=False).status_code
            == 303
        )
        assert (
            client.post("/bank/adjust_balance", data=data, follow_redirects=False).status_code
            == 422
        )
    with SQLiteCashRepository(path) as repo:
        assert repo.balances_on(date(2028, 2, 1))["a"].amount == Decimal("125")
        assert repo.get_opening_snapshot().balances[0].amount.amount == Decimal("100")
        assert len(repo.list_cash_events()) == 1
        assert len(repo.list_cards()) == 1
    backups = list((tmp_path / "private" / "fin" / "backups").glob("fin-before-edit-*.sqlite3"))
    assert len(backups) == 2  # one for each attempted submit, even the rejected stale request
    assert all(path.stat().st_mode & 0o077 == 0 for path in backups)


def test_bank_links_are_normalized_and_multiple_errors_are_displayed(tmp_path):
    path = tmp_path / "synthetic-links.sqlite3"
    with SQLiteCashRepository(path):
        pass
    with TestClient(create_app(path), base_url="http://localhost") as client:
        token = client.app.state.csrf_token
        response = client.post(
            "/bank/bank",
            data={
                "csrf": token,
                "name": "Fictional Bank",
                "website_url": "www.google.com",
                "cabinet_url": "example.org",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        with SQLiteCashRepository(path) as repo:
            bank = repo.list_banks()[0]
            assert bank.website_url == "https://www.google.com"
            assert bank.cabinet_url == "https://example.org"
        bad = client.post(
            "/bank/bank",
            data={
                "csrf": token,
                "name": "",
                "website_url": "http://invalid.example",
                "cabinet_url": "javascript:alert(1)",
            },
            follow_redirects=False,
        )
        assert bad.status_code == 422
        for field in ("Название банка:", "Официальный сайт:", "Личный кабинет:"):
            assert field in bad.text


def test_synthetic_iban_roundtrip_without_bank_transfer(tmp_path):
    # Only invented zero-filled account identifiers, never real banking data.
    bban = "0" * 25
    checksum = 98 - int(bban + "301000") % 97
    iban = "UA" + str(checksum).zfill(2) + bban
    path = tmp_path / "fictional-iban.sqlite3"
    with SQLiteCashRepository(path) as repo:
        repo.add_bank(Bank("one", "Fictional One"))
        repo.add_bank(Bank("two", "Fictional Two"))
        repo.add_account(CashAccount("a", "Main", "UAH", AccountKind.BANK, "one", iban=iban))
        stored = repo.get_account("a")
        assert stored.iban == iban
        repo.update_account(CashAccount("a", "Renamed", "UAH", AccountKind.BANK, "one", iban=iban))
        with pytest.raises(ValueError, match="Moving"):
            repo.update_account(CashAccount("a", "Main", "UAH", AccountKind.BANK, "two", iban=iban))
        assert repo.get_account("a").bank_id == "one"


def test_v7_to_v8_migration_keeps_ledger_and_private_backup(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "private"))
    path = tmp_path / "fictional-v7.sqlite3"
    with sqlite3.connect(path) as db:
        for statements in (
            _SCHEMA,
            _SCHEMA_V2,
            _SCHEMA_V3,
            _SCHEMA_V4,
            _SCHEMA_V5,
            _SCHEMA_V6,
            _SCHEMA_V7,
        ):
            for statement in statements:
                db.execute(statement)
        db.execute("PRAGMA user_version = 7")
        db.execute("INSERT INTO banks (id,name) VALUES ('b','Fictional Bank')")
        db.execute(
            "INSERT INTO cash_accounts (id,name,currency,kind,bank_id) "
            "VALUES ('a','Operating','UAH','bank','b')"
        )
        db.execute("INSERT INTO opening_snapshot (id,as_of) VALUES (1,'2028-01-01')")
        db.execute(
            "INSERT INTO opening_balances (account_id,amount,currency) VALUES ('a','50.25','UAH')"
        )
        db.execute(
            "INSERT INTO cash_events (id,effective_on,kind) "
            "VALUES ('inflow1','2028-01-02','inflow')"
        )
        db.execute(
            "INSERT INTO cash_legs (event_id,account_id,amount,currency) "
            "VALUES ('inflow1','a','5.00','UAH')"
        )
        db.execute("INSERT INTO currencies (code) VALUES ('UAH'),('GBP')")
    with SQLiteCashRepository(path) as repo:
        assert repo.schema_version() == SCHEMA_VERSION == 8
        assert repo.get_account("a").iban is None
        assert repo.list_currencies() == ("UAH", "GBP")
        assert repo.list_cards() == ()
        assert repo.balances_on(date(2028, 1, 2)) == {"a": Money(Decimal("55.25"), "UAH")}
        assert len(repo.list_cash_events()) == 1
        repo.add_card(BankCard("card", "a", "Digital", "Visa", "0000"))
    backups = list((tmp_path / "private" / "fin" / "backups").glob("fin-pre-v8-*.sqlite3"))
    assert len(backups) == 1
    assert os.stat(backups[0]).st_mode & 0o077 == 0
    with sqlite3.connect(backups[0]) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("SELECT amount FROM opening_balances").fetchone()[0] == "50.25"
        assert db.execute("SELECT amount FROM cash_legs").fetchone()[0] == "5.00"
    with SQLiteCashRepository(path) as repo:
        assert repo.schema_version() == 8
        assert repo.list_cards() == (BankCard("card", "a", "Digital", "Visa", "0000"),)
    assert len(list((tmp_path / "private" / "fin" / "backups").glob("fin-pre-v8-*.sqlite3"))) == 1


def test_legacy_unassigned_bank_account_is_stable_and_not_moveable(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "private"))
    path = tmp_path / "legacy-unassigned.sqlite3"
    with SQLiteCashRepository(path) as repo:
        repo.add_account(CashAccount("old", "Old Account", "UAH", AccountKind.BANK))
    with TestClient(create_app(path), base_url="http://localhost") as client:
        view = client.get("/bank?area=money&target=old").text
        assert "Old Account" in view
        assert "БАНКОВСКИЙ СЧЁТ" in view
        assert 'data-edit-action="/bank/edit_account"' in view
        forms = client.get("/bank/forms").text
        assert "Исторический счёт без банка" in forms
        assert "Перенос счёта между банками невозможен" in forms
        rejected = client.post(
            "/bank/edit_account",
            data={
                "csrf": client.app.state.csrf_token,
                "id": "old",
                "name": "Changed",
                "currency": "UAH",
                "kind": "bank",
                "bank_id": "another_bank",
            },
            follow_redirects=False,
        )
        assert rejected.status_code == 422
    with SQLiteCashRepository(path) as repo:
        assert repo.get_account("old").bank_id is None
        assert repo.get_account("old").name == "Old Account"
