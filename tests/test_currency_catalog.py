"""Finite user-expandable currency catalog; synthetic data only."""

import sqlite3
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from fin.domain.accounts import AccountKind, CashAccount
from fin.domain.money import Money
from fin.domain.securities_import import SecuritiesEntry
from fin.persistence import SCHEMA_VERSION, SQLiteCashRepository
from fin.persistence.sqlite_bank import (
    _SCHEMA,
    _SCHEMA_V2,
    _SCHEMA_V3,
    _SCHEMA_V4,
    _SCHEMA_V5,
    _SCHEMA_V6,
)
from fin.web import create_app


def test_catalog_is_finite_persistent_and_user_expandable(tmp_path):
    path = tmp_path / "fictional-currencies.sqlite3"
    with SQLiteCashRepository(path) as repo:
        assert repo.list_currencies() == ("UAH", "USD", "EUR")
        with pytest.raises(ValueError, match="not registered"):
            repo.add_account(CashAccount("new", "Imaginary", "PLN", AccountKind.CASH))
        assert repo.list_accounts() == ()
        repo.add_currency("pln")
        assert repo.list_currencies() == ("UAH", "USD", "EUR", "PLN")
        repo.add_account(CashAccount("new", "Imaginary", "PLN", AccountKind.CASH))
        with pytest.raises(ValueError, match="already registered"):
            repo.add_currency("PLN")
        with pytest.raises(ValueError, match="Currency"):
            repo.add_currency("UAH USD")
    with SQLiteCashRepository(path) as repo:
        assert repo.list_currencies() == ("UAH", "USD", "EUR", "PLN")
        assert repo.get_account("new").currency == "PLN"


def test_catalog_is_used_in_all_new_currency_forms_and_post_validation(tmp_path):
    path = tmp_path / "invented.sqlite3"
    with SQLiteCashRepository(path):
        pass
    with TestClient(create_app(path), base_url="http://localhost") as client:
        token = client.app.state.csrf_token
        assert (
            client.post(
                "/bank/bank",
                data={"csrf": token, "id": "fictional_bank", "name": "Fictional Bank"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        page = client.get("/bank/forms").text
        for action in ("/bank/account", "/bank/cash", "/bank/bond", "/bank/deposit"):
            html = page.split(f'action="{action}"', 1)[1].split("</form>", 1)[0]
            assert '<select name="currency" required>' in html
            assert '<input name="currency"' not in html
        workspace = client.get("/bank?area=money").text
        assert 'data-form-id="form-currency"' in workspace
        bad = client.post(
            "/bank/cash",
            data={"csrf": token, "currency": "NOTREGISTERED"},
            follow_redirects=False,
        )
        assert bad.status_code == 422
        assert (
            client.post(
                "/bank/currency",
                data={"csrf": token, "code": "pln"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        assert 'value="PLN"' in client.get("/bank/forms").text
        assert (
            client.post(
                "/bank/cash",
                data={"csrf": token, "currency": "PLN"},
                follow_redirects=False,
            ).status_code
            == 303
        )
    with SQLiteCashRepository(path) as repo:
        assert len(repo.list_accounts()) == 1
        assert repo.list_accounts()[0].currency == "PLN"


def test_migrate_v6_registers_legacy_codes_without_changing_money(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "private"))
    path = tmp_path / "old-v6.sqlite3"
    with sqlite3.connect(path) as db:
        for schema in (_SCHEMA, _SCHEMA_V2, _SCHEMA_V3, _SCHEMA_V4, _SCHEMA_V5, _SCHEMA_V6):
            for statement in schema:
                db.execute(statement)
        db.execute("PRAGMA user_version = 6")
        db.execute(
            "INSERT INTO cash_accounts(id,name,currency,kind) "
            "VALUES ('legacy-cash','Invented wallet','GBP','cash')"
        )
        db.execute("INSERT INTO opening_snapshot(id,as_of) VALUES (1,'2027-01-01')")
        db.execute(
            "INSERT INTO opening_balances(account_id,amount,currency) "
            "VALUES ('legacy-cash','12.34','GBP')"
        )
    with SQLiteCashRepository(path) as repo:
        assert repo.schema_version() == SCHEMA_VERSION == 7
        assert repo.list_currencies() == ("UAH", "USD", "EUR", "GBP")
        assert repo.get_account("legacy-cash").currency == "GBP"
        assert repo.get_opening_snapshot().balances[0].amount == Money(Decimal("12.34"), "GBP")
    backups = list((tmp_path / "private" / "fin" / "backups").glob("fin-pre-v7-*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
    with SQLiteCashRepository(path) as repo:
        assert repo.list_currencies() == ("UAH", "USD", "EUR", "GBP")
    assert len(list((tmp_path / "private" / "fin" / "backups").glob("fin-pre-v7-*.sqlite3"))) == 1



def test_securities_import_does_not_bypass_catalog(tmp_path):
    path = tmp_path / "fictional-import.sqlite3"
    entry = SecuritiesEntry(
        "a" * 64,
        "b" * 64,
        "Fictional Depositary",
        "UA1234567890",
        date(2028, 1, 1),
        "closing",
        2,
        Money(Decimal("100"), "PLN"),
    )
    with SQLiteCashRepository(path) as repo:
        with pytest.raises(ValueError, match="not registered"):
            repo.import_securities_entries((entry,))
        assert repo.list_securities_entries() == ()
        repo.add_currency("PLN")
        assert repo.import_securities_entries((entry,)) == 1
        assert repo.list_securities_entries() == (entry,)
