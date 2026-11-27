from pathlib import Path

import pytest

from native.fluent import Contract, Unit, extract_contract, parse_file

FIXTURES = Path(__file__).parent / "fixtures" / "ftl"


@pytest.fixture(scope="session")
def browser_units() -> dict[str, Unit]:
    return {u.id: u for u in parse_file(FIXTURES / "browser.ftl")}


@pytest.fixture(scope="session")
def browser_contracts(browser_units: dict[str, Unit]) -> dict[str, Contract]:
    return {uid: extract_contract(u) for uid, u in browser_units.items()}


@pytest.fixture(scope="session")
def sk_contracts() -> dict[str, Contract]:
    return {u.id: extract_contract(u) for u in parse_file(FIXTURES / "sk-terms.ftl")}
