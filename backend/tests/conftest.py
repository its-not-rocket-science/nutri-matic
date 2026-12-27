import pytest


@pytest.fixture(autouse=True)
def _reset_enumeration_rate_limits():
    """The share and registration-conflict limits (app/enumeration_protection.py)
    and the account export/deletion limits (app/account_protection.py) are
    process-wide; without a reset, enough duplicate-registration or
    sharing tests across the suite would start getting real 429s. Imported
    lazily so no app module is imported before a test module has set the
    environment it needs."""
    from app.account_protection import reset_account_rate_limits
    from app.enumeration_protection import reset_enumeration_rate_limits

    reset_enumeration_rate_limits()
    reset_account_rate_limits()
    yield
