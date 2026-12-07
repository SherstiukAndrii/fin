"""Bank-card metadata and immutable ownership; all identifiers synthetic."""

from datetime import date
from decimal import Decimal

import pytest

from fin.domain.accounts import AccountKind, Bank, BankCard, CashAccount, OpeningBalance, OpeningSnapshot
from fin.domain.money import Money
from fin.persistence import SQLiteCashRepository


def test_cards_share_bank_account_balance_and_do_not_create_money(tmp_path):
    path = tmp_path / "fictional.sqlite3"
    with SQLiteCashRepository(path) as repo:
        repo.add_bank(Bank("demo", "Fictional Bank"))
        account = CashAccount("money", "Operating", "UAH", AccountKind.BANK, "demo")
        repo.add_account(account)
        repo.save_opening_snapshot(
            OpeningSnapshot(date(2028, 1, 1), (OpeningBalance("money", Money(Decimal("99"), "UAH")),))
        )
        repo.add_card(BankCard("a", "money", "Digital", "Visa", "0000"))
        repo.add_card(BankCard("b", "money", "Plastic", "Mastercard", "1111"))
        assert [card.last_four for card in repo.list_cards()] == ["0000", "1111"]
        assert repo.balances_on(date(2028, 1, 1)) == {"money": Money(Decimal("99"), "UAH")}
        with pytest.raises(ValueError, match="cards|карты"):
            repo.plan_delete("account", "money")
        card = repo.get_card("a")
        with pytest.raises(ValueError, match="another"):
            repo.update_card(BankCard(card.id, "different", card.name, card.provider, card.last_four))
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
