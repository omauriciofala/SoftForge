from src.slices.financas.service import _advance_date_iso, _resolve_period_bounds


def test_financas_period_and_recurrence_helpers() -> None:
    period, start, end = _resolve_period_bounds("2026-11")
    assert period == "2026-11"
    assert start == "2026-11-01"
    assert end == "2026-11-30"

    assert _advance_date_iso("2026-01-31", 1, "monthly") == "2026-02-28"
    assert _advance_date_iso("2026-11-05", 2, "weekly") == "2026-11-19"
    assert _advance_date_iso("2026-11-05", 1, "yearly") == "2027-11-05"
