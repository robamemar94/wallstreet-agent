"""Escala de precio común (exit_plan_service.zone): Ganga · Barato · Justo · Caro · Burbuja."""
from app.application.services import exit_plan_service as ep

E = {"price": 17.0, "ganga": 14.0, "fair": 20.0, "trim": 28.0}   # horquilla del Justo: hasta (20 + 28) / 2 = 24


def test_zonas():
    z = lambda p, e=E: ep.zone(p, e)
    assert z(13) == "ganga" and z(15) == "barato" and z(17) == "barato"
    assert z(20.5) == "justo" and z(24) == "justo"   # un 20,5 sobre un Justo de 20 no es caro
    assert z(24.5) == "caro" and z(27.9) == "caro"
    assert z(28) == "burbuja" and z(40) == "burbuja"


def test_ganga_solo_si_esta_bajo_barato():
    # el precio al 18 % por encima de Barato: manda Barato
    assert ep.zone(16, {**E, "ganga": 30.0}) == "ganga"
    assert ep.zone(18, {**E, "ganga": 30.0}) == "justo"


def test_sin_justo_no_se_inventa():
    e = {"price": 17.0, "ganga": None, "fair": None, "trim": None}
    assert ep.zone(16, e) == "barato" and ep.zone(30, e) == "sobre"


def test_corte_por_debajo_del_justo_no_rompe():
    e = {"price": 10.0, "ganga": None, "fair": 20.0, "trim": 18.0}
    assert ep.zone(19, e) == "justo" and ep.zone(21, e) == "caro"


def test_sin_valorar():
    assert ep.zone(10, None) is None and ep.zone(None, E) is None


def test_entry_level_sin_barato_o_bpa_negativo(monkeypatch):
    assert ep.entry_level("X", {}, 10.0) is None
    monkeypatch.setattr(ep, "for_ticker", lambda *a, **k: {"metric0": -2.0})
    assert ep.entry_level("X", {"base_valuation": {"buy_multiple": 15}}, 10.0) is None


def test_mini_escala_de_la_fila():
    from app.interfaces.views.watchlist_views import scale_bar, proximity
    bar = scale_bar(60.0, E, mine=15.0)
    assert [s["c"] for s in bar["segs"]] == ["z-ganga", "z-barato", "z-justo", "z-caro", "z-burbuja"]
    assert abs(sum(s["w"] for s in bar["segs"]) - 100) < 0.5 and 0 < bar["price"] < 100 and 0 <= bar["mine"] <= 100
    assert scale_bar(60.0, E, mine=1.0)["mine"] == 0.0   # «Mi precio» lejano: se pega al borde, no aplasta la escala
    assert [s["c"] for s in scale_bar(30.0, {"price": 17.0, "ganga": None, "fair": None, "trim": None})["segs"]] == ["z-barato", "z-sobre"]
    assert scale_bar(30.0, None) is None
    # 0,04 % por encima del Barato no es «en zona» ni se redondea a 0,0 %
    assert proximity({"buy_price": 100.0}, 100.04)[0] != "zona" and proximity({"buy_price": 100.0}, 100.04)[1] > 0
    assert proximity({"buy_price": 100.0}, 99.0)[0] == "zona"
