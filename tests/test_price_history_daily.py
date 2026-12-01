"""El histórico común del monitor siempre tiene un cierre por día, aunque el respaldo traiga barras intradía (21/10/2026)."""
import numpy as np
import pandas as pd

from app.application.services import price_monitor_service as pm
from app.application.services import session_fill


def test_intraday_backup_does_not_flatten_the_rest(tmp_path, monkeypatch):
    days = pd.bdate_range("2025-04-01", "2026-10-21")
    rng = np.random.default_rng(1)
    good = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.02, len(days))), index=days)
    # respaldo de B: diario + dos días de barras de 5 minutos (lo que dejó la descarga cruzada del 16/10)
    intraday = pd.date_range("2026-10-14 15:30", "2026-10-15 22:00", freq="5min")
    b = pd.concat([pd.Series(50.0, index=days), pd.Series(50.0 + np.arange(len(intraday)) * 0.001, index=intraday)])
    monkeypatch.setattr(pm, "BACKUP_FILE", str(tmp_path / "backup.pkl"))
    pd.to_pickle({"B": b}, pm.BACKUP_FILE)
    pm._cache.clear()
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda *a, **k: pd.DataFrame({"A": good}))   # B no llega en el bloque
    monkeypatch.setattr(pm, "_single_history", lambda sym: None)
    monkeypatch.setattr(session_fill, "fill_today", lambda df, symbols=None: df)

    df = pm.download_history(["A", "B"])
    assert df.index.is_unique and (df.index == df.index.normalize()).all()
    st = pm.price_stats(df["A"])
    assert 0.015 < st["sigma_d"] < 0.025          # la σ de A no se aplasta con filas copiadas
    assert (df.index[-1] - df["A"].iloc[-252:].index[0]).days > 300   # sus 52 semanas son un año, no dos días
    assert len(pm._load_backup()["B"]) == len(days)   # el respaldo sale limpio: un precio por día


def test_subset_reuses_a_recent_download(tmp_path, monkeypatch):
    """Otra pantalla pide menos valores de los ya descargados: se recorta sin volver a Yahoo (03/11/2026)."""
    days = pd.bdate_range("2025-04-01", "2026-10-21")
    jp_only = days[:-1].append(pd.DatetimeIndex(["2026-10-22"]))   # un día en que solo cotiza el valor B
    a = pd.Series(100.0, index=days)
    b = pd.Series(50.0, index=jp_only)
    monkeypatch.setattr(pm, "BACKUP_FILE", str(tmp_path / "backup.pkl"))
    pm._cache.clear()
    import yfinance as yf
    calls = []
    monkeypatch.setattr(yf, "download", lambda *a_, **k: calls.append(1) or pd.DataFrame({"A": a, "B": b}))
    monkeypatch.setattr(session_fill, "fill_today", lambda df, symbols=None: df)

    full = pm.download_history(["A", "B"])
    only_a = pm.download_history(["A"])
    assert len(calls) == 1                                  # la segunda no descargó nada
    assert list(only_a.columns) == ["A"] and only_a.index[-1] == days[-1]   # sin el día en que A no cotizó
    assert pm.download_history(["A"], fill=False).equals(only_a)
    assert full.index[-1] == pd.Timestamp("2026-10-22")


def test_beta_matches_the_inner_join_with_the_market():
    """La beta se calcula sobre los días comunes con el índice, igual que el cruce «inner» de pandas (03/11/2026)."""
    days = pd.bdate_range("2025-04-01", "2026-10-21")
    rng = np.random.default_rng(7)
    mkt = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, len(days))), index=days)
    stock = pd.Series(50 * np.cumprod(1 + 1.5 * mkt.pct_change().fillna(0) + rng.normal(0, 0.005, len(days))), index=days)
    stock = stock.drop(days[100:110])   # días en que el valor no cotizó
    st = pm.price_stats(stock, mkt)

    rets, b = stock.pct_change().dropna(), mkt.pct_change().dropna()
    joined = pd.concat([rets, b], axis=1, join="inner").dropna().iloc[-252:]
    x, y = joined.iloc[:, 1].values, joined.iloc[:, 0].values
    assert abs(st["beta"] - float(np.cov(y, x)[0, 1] / np.var(x))) < 1e-9


def test_force_downloads_again_even_with_a_fresh_cache(tmp_path, monkeypatch):
    days = pd.bdate_range("2025-04-01", "2026-10-21")
    monkeypatch.setattr(pm, "BACKUP_FILE", str(tmp_path / "backup.pkl"))
    pm._cache.clear()
    import yfinance as yf
    calls = []
    monkeypatch.setattr(yf, "download", lambda *a, **k: calls.append(1) or pd.DataFrame({"A": pd.Series(100.0, index=days)}))
    monkeypatch.setattr(session_fill, "fill_today", lambda df, symbols=None: df)
    pm.download_history(["A"])
    pm.download_history(["A"])
    assert len(calls) == 1
    pm.download_history(["A"], force=True)   # el precargador renueva antes de que caduque
    assert len(calls) == 2
