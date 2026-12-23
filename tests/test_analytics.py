"""Tests for the shared analytics helpers used by dashboard and portfolio modules."""

import pytest

from analytics import (
    compute_drawdown_series,
    compute_max_drawdown_pct,
    compute_monthly_period_returns,
    filter_compatible_snapshots,
    snapshot_baseline_matches,
)


def test_snapshot_baseline_tolerance_uses_one_percent_floor():
    assert snapshot_baseline_matches(10000.0, 10050.0) is True
    assert snapshot_baseline_matches(10000.0, 10200.0) is False
    # Small accounts still allow the absolute $1 drift floor.
    assert snapshot_baseline_matches(50.0, 50.8) is True
    assert snapshot_baseline_matches(None, 10000.0) is True
    assert snapshot_baseline_matches(10000.0, 0.0) is True


def test_filter_compatible_snapshots_supports_contiguous_tail():
    snapshots = [
        {"id": "old", "initial_equity": 5000.0},
        {"id": "a", "initial_equity": 10000.0},
        {"id": "b", "initial_equity": 10050.0},
        {"id": "new", "initial_equity": 12000.0},
        {"id": "c", "initial_equity": 10100.0},
    ]
    assert [s["id"] for s in filter_compatible_snapshots(snapshots, 10000.0)] == [
        "a", "b", "c",
    ]
    assert [s["id"] for s in filter_compatible_snapshots(
        snapshots, 10000.0, contiguous=True,
    )] == ["c"]


def test_drawdown_series_and_max_drawdown_match():
    equities = [100.0, 120.0, 90.0, 110.0, 80.0]
    drawdowns = compute_drawdown_series(equities)
    assert drawdowns == pytest.approx([0.0, 0.0, -25.0, -8.333333, -33.333333])
    assert compute_max_drawdown_pct(equities) == pytest.approx(33.333333)


def test_monthly_period_returns_uses_first_and_last_equity_per_month():
    curve = [
        {"timestamp": "2026-01-01T00:00:00", "equity": 100.0},
        {"timestamp": "2026-01-15T00:00:00", "equity": 110.0},
        {"timestamp": "2026-02-01T00:00:00", "equity": 110.0},
        {"timestamp": "2026-02-20T00:00:00", "equity": 99.0},
    ]
    monthly = compute_monthly_period_returns(curve)
    assert [str(m) for m in monthly["month"]] == ["2026-01", "2026-02"]
    assert monthly["pct"].tolist() == pytest.approx([10.0, -10.0])
