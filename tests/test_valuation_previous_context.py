"""«Generar valoración base» recibe la valoración anterior con su porqué, el plan de salida y los hechos de las cuentas."""
from app.interfaces.api.analysis_api import previous_valuation_context


def test_sin_valoracion_anterior_no_hay_contexto():
    assert previous_valuation_context({}, {}) == ""
    assert previous_valuation_context({}, {"legacy": True, "growth": 0.1}) == ""


def test_lleva_supuestos_porque_plan_y_hechos():
    old = {"metric": "fcf", "year0_source": "analysts", "growth": 0.14, "exit_multiple": 14.5, "dps": 0,
           "buy_multiple": 12.5, "rationale": "FCF normalizado ×0,66", "last_updated": "2026-11-18"}
    data = {"exit_plan_cfg": {"fair_multiple": 14.5, "trim1_multiple": 19.1, "trim2_multiple": 22.4,
                              "rationale": "22x normalizado"},
            "accounts_notes": "Reservas de seguros +3.066 M$."}
    ctx = previous_valuation_context(data, old)
    assert "VALORACIÓN ANTERIOR (guardada el 2026-11-18)" in ctx
    assert "crecimiento 14.0 %" in ctx and "múltiplo de salida 14.5x" in ctx and "múltiplo de compra 12.5x" in ctx
    assert "Porqué: FCF normalizado ×0,66" in ctx
    assert "justo 14.5x · recortar ⅓ 19.1x · salir 22.4x" in ctx and "22x normalizado" in ctx
    assert "HECHOS DE LAS CUENTAS" in ctx and "Reservas de seguros" in ctx
