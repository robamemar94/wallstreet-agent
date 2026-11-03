from datetime import date, timedelta
from unittest.mock import patch

from app.interfaces.views.watchlist_views import next_results_date


def _next(iso):
    with patch("app.application.services.thesis_review_service._earnings_info", return_value={"next": iso}), \
         patch("app.application.services.results_calendar.next_results", return_value={"date": iso} if iso else None):
        return next_results_date("X", "X Inc")


def test_next_results_days():
    assert _next(date.today().isoformat())["days"] == 0
    assert _next((date.today() + timedelta(days=5)).isoformat())["days"] == 5


def test_next_results_past_or_missing():
    assert _next((date.today() - timedelta(days=1)).isoformat()) is None
    assert _next(None) is None
