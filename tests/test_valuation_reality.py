"""Supuestos de la valoración base frente a lo real (sin internet)."""
import pytest

from app.application.services import valuation_reality_service as vr

FIN = {"years": ["2019", "2020", "2021", "2022", "2023", "2024", "LTM"],
       "eps": [1.0, 1.1, 1.21, 1.331, 1.4641, 1.61051, 1.7]}
CLOSES = {"2019": 20, "2020": 22, "2021": 24.2, "2022": 26.62, "2023": 29.282, "2024": 32.2102}   # PER 20x todos los años


def test_history_crecimiento_y_multiplo_reales():
    h = vr.history(FIN, CLOSES)["eps"]
    assert h["cagr5"] == pytest.approx(10.0) and h["cagr3"] == pytest.approx(10.0)
    assert h["mult_avg5"] == pytest.approx(20.0)


def test_peniques_y_crecimientos_absurdos():
    h = vr.history(FIN, {y: c * 100 for y, c in CLOSES.items()}, unit=100)["eps"]   # Londres: cotiza en peniques
    assert h["mult_avg5"] == pytest.approx(20.0)
    jump = {"years": ["2020", "2021", "2022", "2023"], "eps": [0.01, 0.5, 1, 2]}
    assert vr.history(jump, {})["eps"]["cagr3"] is None   # de casi cero: no comparable


@pytest.mark.parametrize("g, mult, tone", [(0.08, 19, "good"), (0.13, 22, "mid"), (0.18, 20, "bad"), (0.08, 26, "bad")])
def test_veredicto(g, mult, tone):
    vd = vr.verdict({"metric": "eps", "growth": g, "exit_multiple": mult}, vr.history(FIN, CLOSES))
    assert vd["tone"] == tone and vd["label"] == vr.LABELS[tone]
    assert (vr.warning(vd) is not None) == (tone == "bad")


def test_sin_datos():
    assert vr.verdict({"metric": "eps", "growth": 0.1, "exit_multiple": 20}, vr.history({}, {})) is None
    assert vr.warning(None) is None


def test_grupos_de_los_avisos():
    from app.application.services.notification_service import filter_of
    assert filter_of({"group": "avisos", "type": "insider_buy"}) == "analistas"
    assert filter_of({"group": "avisos", "type": "estimate_rise"}) == "analistas"
    assert filter_of({"group": "avisos", "type": "zona"}) == filter_of({"group": "avisos", "type": "cerca"}) == "comprar"
    assert filter_of({"group": "monitor", "type": "anormal"}) == "precio"
    assert filter_of({"group": "noticias"}) == "noticias"
    assert filter_of({"group": "alertas", "kind": "valoración", "counts": True}) == "comprar"   # hacia barata o ganga
    assert filter_of({"group": "alertas", "kind": "valoración", "counts": False}) == "otros"
    assert filter_of({"group": "alertas", "kind": "caída", "counts": True}) == "precio"
    assert filter_of({"group": "alertas", "kind": "recuperada", "counts": True}) == "otros"
    assert filter_of({"group": "avisos", "type": "report"}) == filter_of({"group": "avisos", "type": "legacy"}) == "cartera"
    # un split que afecta a lo anotado a mano: «Tu cartera» solo si la empresa está en cartera (Keyence, 19/11/2026)
    assert filter_of({"group": "avisos", "type": "split_manual", "portfolio": True}) == "cartera"
    assert filter_of({"group": "avisos", "type": "split_manual", "portfolio": False}) == "otros"
    assert filter_of({"group": "avisos", "type": "split", "portfolio": True}) == "cartera"


def test_agenda_en_cuadricula():
    """La agenda de la portada: esta semana y la próxima, de lunes a viernes; lo del fin de semana, en el viernes."""
    import datetime
    from app.interfaces.views.portada_views import agenda_grid
    d = datetime.date
    empty = {"esta": {"upcoming": [], "dividends": [], "done": []}, "proxima": {"upcoming": [], "dividends": []}}
    agenda = {**empty, "proxima": {"upcoming": [{"ticker": "META", "date": d(2026, 10, 21)}],
                                   "dividends": [{"ticker": "MSFT", "date": d(2026, 10, 24), "kind": "pago", "gross_eur": 13}]}}
    grid = agenda_grid(d(2026, 10, 15), agenda, empty)
    assert [w["week"] for w in grid] == ["Esta semana", "La próxima"]
    assert [day["date"] for day in grid[1]["days"]] == [d(2026, 10, 19) + datetime.timedelta(days=k) for k in range(5)]
    assert [i["ticker"] for i in grid[1]["days"][2]["items"]] == ["META"]               # miércoles 21
    friday = grid[1]["days"][4]["items"]
    assert [i["ticker"] for i in friday] == ["MSFT"] and friday[0]["weekend"] is True   # sábado 24, en el viernes


def test_accounts_in_another_currency_are_converted_before_comparing():
    """Accelleron: cuentas en USD y cotización en CHF. Sin convertir, el múltiplo real sale ~20 % más bajo (03/11/2026)."""
    fin = {"years": ["2022", "2023", "2024", "2025"], "eps": [1.31, 1.08, 1.81, 2.48]}
    closes = {"2022": 19.1, "2023": 26.3, "2024": 46.7, "2025": 61.5}
    fx = {"2022": 0.954, "2023": 0.896, "2024": 0.882, "2025": 0.829}
    raw, converted = vr.history(fin, closes)["eps"], vr.history(fin, closes, 1.0, fx)["eps"]
    assert converted["mult_avg5"] > raw["mult_avg5"] * 1.1
    assert vr.per_share(fin, "eps", fx)["2025"] == 2.48 * 0.829
    assert converted["cagr3"] == pytest.approx(18.05, abs=0.1) and converted["cagr3"] < raw["cagr3"]   # el franco subió: crece menos en CHF
    assert vr.per_share(fin, "eps", {"2025": 0.8}) == {"2025": 2.48 * 0.8}      # un año sin cambio se deja fuera


def test_adr_multiple_is_not_compared_when_the_ttm_does_not_match():
    """OMAB y TSM: las cuentas son por acción ordinaria y el precio por ADR, el múltiplo no es comparable (03/11/2026)."""
    fin = {"years": ["2023", "2024", "2025"], "eps": [0.5, 0.6, 0.72]}
    closes = {"2023": 90.0, "2024": 100.0, "2025": 110.0}
    assert vr.history(fin, closes)["eps"]["mult_avg5"] is not None
    adr = vr.history(fin, closes, 1.0, None, {"eps": 6.41})["eps"]       # el BPA por ADR es ~9 veces el de las cuentas
    assert adr["mult_avg5"] is None                                       # el múltiplo se deja sin dato
    assert vr.history(fin, closes, 1.0, None, {"eps": 0.8})["eps"]["mult_avg5"] is not None   # TTM parecido: sí se compara


def test_fx_by_year_is_empty_for_the_same_currency(monkeypatch):
    import yfinance as yf
    accounts = {}

    class FakeTicker:
        def __init__(self, sym):
            self.info = {"financialCurrency": accounts["ccy"]}

        def history(self, **kw):
            raise AssertionError("no hay que pedir el cambio si la moneda es la misma")

    monkeypatch.setattr(yf, "Ticker", FakeTicker)
    monkeypatch.setattr(vr.market_cache, "cached", lambda kind, key, fetch, ttl_hours=12, force=False: fetch())
    accounts["ccy"] = "EUR"
    assert vr.fx_by_year("RMS.PA", "EUR") == {}
    accounts["ccy"] = "GBP"
    assert vr.fx_by_year("BP.L", "GBp") == {}      # cotiza en peniques: su moneda principal es la libra
