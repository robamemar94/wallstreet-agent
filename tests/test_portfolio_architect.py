"""Arquitecto de cartera (Portfolio ideal → Análisis): cifras de diversificación, prompt, limpieza de la respuesta y pintado."""
import pandas as pd
import pytest

from app.application.services import portfolio_architect_service as pa

ROLES = [{"key": k, "name": k.title(), "emoji": "", "color": "#888", "min": 10, "max": 40, "objective": "x"}
         for k in ("CORE", "QUALITY", "GROWTH", "OPTIONALITY")]


def _corr():
    t = ["A", "B", "C"]
    return pd.DataFrame([[1, 0.8, 0.2], [0.8, 1, 0.4], [0.2, 0.4, 1]], index=t, columns=t)


def test_concentration_by_block():
    rows = [{"ticker": "A", "value_eur": 600, "sector": "Tec", "industry": "Soft", "country": "EE. UU.", "currency": "USD"},
            {"ticker": "B", "value_eur": 300, "sector": "Tec", "industry": "Semis", "country": "EE. UU.", "currency": "USD"},
            {"ticker": "C", "value_eur": 100, "sector": "Salud", "industry": "Dx", "country": "Suecia", "currency": "SEK"}]
    c = pa.concentration(rows, total_portfolio=2000, corr=_corr())
    assert c["n"] == 3 and c["weight_pct"] == 50.0
    assert c["effective_n"] == round(1 / (0.36 + 0.09 + 0.01), 1)
    assert c["largest"] == {"ticker": "A", "share_of_group_pct": 60.0}
    assert c["by_sector"] == {"Tec": 90.0, "Salud": 10.0}
    assert list(c["by_currency"]) == ["USD", "SEK"]
    assert c["avg_corr_1y"] == round((0.8 + 0.2 + 0.4) / 3, 2)


def test_concentration_empty_block():
    assert pa.concentration([], 1000) == {"n": 0, "weight_pct": 0.0}


def test_pairs_and_closest():
    assert pa.high_pairs(_corr(), ["A", "B", "C"]) == [{"a": "A", "b": "B", "corr": 0.8}]
    assert pa.closest_held(_corr(), "C", ["A", "B"]) == {"ticker": "B", "corr": 0.4}
    assert pa.closest_held(None, "C", ["A"]) is None
    assert pa.avg_corr(_corr(), ["A"]) is None


def test_prompt_has_data_and_schema():
    prompt = pa.build_prompt({"date": "2026-11-05", "positions": [{"ticker": "MSFT"}]})
    assert "Hoy es 2026-11-05" in prompt and "{fecha}" not in prompt
    assert '"ticker": "MSFT"' in prompt
    assert prompt.rstrip().endswith("(como mucho 5).")
    assert "Diversificación DENTRO de cada bloque" in prompt


def test_normalize_cleans_answer():
    raw = {"headline": "Cartera concentrada en IA",
           "diagnosis": {"strengths": ["a", None, ""], "weaknesses": "no es lista"},
           "blocks": [{"role": "core", "verdict": "concentrado", "weight_target_pct": "35"}, {"role": "XX"}],
           "positions": [{"ticker": "MSFT", "action": "Ampliar", "confidence": "Alta", "role": "CORE", "role_change": "GROWTH",
                          "quality": 9, "weight_target_pct": 12.345},
                         {"ticker": "ZZZ", "action": "comprar a lo loco", "role": "nada"}, {"action": "vender"}],
           "priorities": [{"action": f"p{i}"} for i in range(8)]}
    out = pa.normalize(raw, [r["key"] for r in ROLES], held=["MSFT"])
    assert out["diagnosis"]["strengths"] == ["a"] and out["diagnosis"]["weaknesses"] == []
    assert [b["role"] for b in out["blocks"]] == ["CORE"] and out["blocks"][0]["weight_target_pct"] == 35.0
    msft, zzz = out["positions"]
    assert (msft["action"], msft["confidence"], msft["role_change"], msft["held"], msft["weight_target_pct"]) == ("ampliar", "alta", "GROWTH", True, 12.3)
    assert (zzz["action"], zzz["role"], zzz["held"]) == ("mantener", None, False)
    assert len(out["priorities"]) == 5


def test_normalize_odd_types_and_missing_weights():
    """Lo que puede devolver la IA y antes rompía: tipos raros, textos sueltos en lugar de listas y pesos sin rellenar."""
    raw = {"positions": [{"ticker": "IDXX", "action": "comprar", "confidence": 5},
                         {"ticker": "MSFT", "action": None, "confidence": None, "weight_target_pct": 10},
                         {"ticker": "GOOG", "action": 3, "weight_target_pct": 12}],
           "drivers": [{"driver": "Cloud", "tickers": "MSFT"}, {"driver": "IA", "tickers": ["NVDA"], "weight_pct": 20}],
           "redundancies": [{"tickers": "BKNG", "keep": "BKNG"}],
           "missing": [{"function": "Salud", "candidates": "IDXX"}]}
    out = pa.normalize(raw, ["CORE"], held=["MSFT", "GOOG"])
    assert [p["ticker"] for p in out["positions"]] == ["GOOG", "MSFT", "IDXX"]   # sin peso, al final
    assert [p["action"] for p in out["positions"]] == ["mantener", "mantener", "comprar"]
    assert all(p["confidence"] is None for p in out["positions"])
    assert [d["driver"] for d in out["drivers"]] == ["IA", "Cloud"] and out["drivers"][1]["tickers"] == []
    assert out["redundancies"] == [] and out["missing"][0]["candidates"] == []


def test_runs_saved_newest_first(monkeypatch):
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBSetting
    db = SessionLocal()
    try:
        monkeypatch.setattr(pa, "MAX_RUNS", 2)
        for i in range(3):
            pa.save_run(db, {"created_at": f"2026-11-0{i + 1}T10:00:00", "model": "m",
                             "result": {"headline": f"h{i}", "positions": [{"ticker": "MSFT", "action": "mantener" if i < 2 else "reducir"}]}})
        last = pa.latest(db)
        assert [h["headline"] for h in last["history"]] == ["h2", "h1"]
        assert last["prev_actions"] == {"MSFT": "mantener"}
    finally:
        row = db.get(DBSetting, pa.RUNS_KEY)
        if row:
            db.delete(row)
            db.commit()
        db.close()


@pytest.mark.parametrize("with_run", [False, True])
def test_partial_renders(with_run):
    from app.infrastructure.templates import templates
    run = {"created_at": "2026-11-05T10:30:00", "model": "gemini-pro",
           "result": pa.normalize({"headline": "Demasiado IA", "diagnosis": {"quality": "Alta"},
                                   "blocks": [{"role": "CORE", "verdict": "concentrado", "fix": "Cambiar X por Y"}],
                                   "positions": [{"ticker": "MSFT", "action": "reducir", "confidence": "media", "weight_now_pct": 20,
                                                  "weight_target_pct": 12, "why": "solapa con NVDA", "wrong_if": "Azure acelera"},
                                                 {"ticker": "IDXX", "action": "comprar"}],
                                   "drivers": [{"driver": "Capex IA", "tickers": ["MSFT", "NVDA"], "weight_pct": 45},
                                               {"driver": "Viajes", "tickers": ["BKNG"]}],
                                   "priorities": [{"action": "Reducir MSFT", "impact": "alto"}]}, ["CORE"], ["MSFT"]),
           "stats": {"blocks": [{"role": "CORE", "n": 2, "weight_pct": 40, "effective_n": 1.8, "avg_corr_1y": 0.6,
                                 "largest": {"ticker": "MSFT", "share_of_group_pct": 60}, "by_sector": {"Tecnología": 100}}],
                     "portfolio": {"n": 10, "effective_n": 7.2, "avg_corr_1y": 0.4},
                     "high_corr_pairs_1y": [{"a": "MSFT", "b": "NVDA", "corr": 0.7}]}}
    architect = {"run": run if with_run else None, "previous": None, "prev_actions": {"MSFT": "mantener"}, "history": []}
    html = templates.env.from_string(
        '{% macro pct(v) %}{{ format_euro(v, 1) }}%{% endmacro %}{% include "_ideal_analisis.html" %}'
    ).render(architect=architect, roles=ROLES)
    if not with_run:
        assert "Analizar cartera" in html and "ipaTable" not in html
        return
    assert "Demasiado IA" in html and "Volver a analizar" in html
    assert "Reducir" in html and "antes: mantener" in html and "Me equivoco si: Azure acelera" in html
    assert "Cambiar X por Y" in html and "Capex IA" in html and "MSFT–NVDA" in html
