import logging
from datetime import date
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.services import alerts_service, base_valuation_service as bv, exit_plan_service, notice_service, price_monitor_service as pm, split_service
from app.application.services import valuation_reality_service as vr
from app.application.services.portfolio_service import PortfolioService
from app.application.services.thesis_review_service import fetch_reported_dates
from app.infrastructure.db.database import get_db
from app.infrastructure.dependencies import get_asset_repository, get_notice_repository, get_portfolio_service, get_settings_from_db, get_watchlist_repository
from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
from app.infrastructure.repositories.sqlalchemy_notice_repository import SqlAlchemyNoticeRepository
from app.infrastructure.repositories.sqlalchemy_watchlist_repository import SqlAlchemyWatchlistRepository
from app.infrastructure.templates import templates
from app.interfaces.views.market_views import INDEX_CACHE, ensure_prices_cached, get_currency_symbol, price_decimals
from utils.number_format import es

logger = logging.getLogger(__name__)

from app.infrastructure.db.models import DBAsset
router = APIRouter(tags=["Watchlist"])

NOTE_KEY = "watchlist_note"
# «Mi precio»: un precio de compra puesto a mano, aparte de la valoración. Avisa al alcanzarlo y pide revisarlo cada 90 días
MY_PRICE_KEY, MY_PRICE_REVIEW_DAYS = "my_buy_price", 90
MY_PRICE_EXPIRE_DAYS = 180   # sin revisar tanto tiempo, deja «Precio objetivo» y pasa a «Universo» (no se borra)
MY_PRICE_LOG_KEY = "my_buy_price_log"   # [{date, price}] cada vez que pones, cambias o quitas (None) tu precio: para los informes
# Cercanía al precio de compra: caída necesaria para llegar a él (como la antigua página de Oportunidades)
NEAR_PCT, WATCH_PCT = 15, 30
LIST_LIMIT = 6   # avisos visibles en cada lista del panel; el resto tras «Ver N más»


class WatchlistAdd(BaseModel):
    ticker: str
    note: Optional[str] = None


class WatchlistNote(BaseModel):
    note: Optional[str] = None


class MyPricePayload(BaseModel):
    price: Optional[float] = None   # vacío: lo quita


def _price(ticker: str) -> Optional[Dict[str, float]]:
    d = INDEX_CACHE["data"].get(ticker)
    return d if d and d.get("price") else None


def proximity(val: Optional[Dict[str, Any]], price: Optional[float]) -> tuple:
    """(grupo, caída necesaria en %) respecto al precio de compra al 18 % de la valoración base (Portada, Listas, Decisiones)."""
    if not val or not price:
        return "sin", None
    raw = 100 * (1 - val["buy_price"] / price)   # ≤0: ya cotiza por debajo (sin redondear: 0,04 % por encima no es «en zona»)
    drop = round(raw, 1) if raw <= 0 else max(round(raw, 1), 0.1)   # por encima, aunque sea poco, nunca «0,0 %»
    return ("zona" if raw <= 0 else "cerca" if drop <= NEAR_PCT else "seguimiento" if drop <= WATCH_PCT else "lejos"), drop


def my_price(ticker: str, d: Dict[str, Any], price: Optional[float], today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Tu precio de compra puesto a mano (ajustado por los splits posteriores), lo que falta para llegar y si toca revisarlo."""
    mp = d.get(MY_PRICE_KEY)
    if not mp or not mp.get("price"):
        return None
    set_at = mp.get("set_at") or ""
    buy = mp["price"] / split_service.factor_since(split_service.fetch_splits(ticker), set_at) if set_at else mp["price"]
    drop = round(100 * (1 - buy / price), 1) if price else None   # ≤0: ya cotiza por debajo
    try:
        age = ((today or date.today()) - date.fromisoformat(set_at[:10])).days
    except ValueError:
        age = None
    return {"price": buy, "set_at": set_at, "drop": drop, "hit": drop is not None and drop <= 0,
            "age_days": age, "review_due": age is not None and age >= MY_PRICE_REVIEW_DAYS,
            "expired": age is not None and age >= MY_PRICE_EXPIRE_DAYS}


def next_results_date(ticker: str, company: str) -> Optional[Dict[str, Any]]:
    """Próxima presentación de resultados {date, days}: la misma que la Agenda (Yahoo o la fecha buscada y guardada;
    nunca llama a la IA). None si no hay fecha."""
    from app.application.services import results_calendar, thesis_review_service
    try:
        info = thesis_review_service._earnings_info(ticker) or {}
        nxt = results_calendar.next_results(ticker, company, info.get("next"), info.get("next_time"))
        when = date.fromisoformat(nxt["date"][:10]) if nxt and nxt.get("date") else None
    except Exception:
        return None
    if not when or when < date.today():
        return None
    return {"date": when.isoformat(), "days": (when - date.today()).days}


def scale_bar(price: Optional[float], entry: Optional[Dict[str, Any]], mine: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Mini-escala de la fila: tramos (Ganga, Barato, Justo, Caro, Burbuja) y posición de hoy y de «Mi precio», en % del ancho.
    Los tramos salen de los niveles razonados de la empresa (`entry_level`); sin Justo o sin corte, el resto va en gris."""
    if not entry or not price:
        return None
    barato, ganga, fair, trim = entry["price"], entry.get("ganga"), entry.get("fair"), entry.get("trim")
    pts = [x for x in (barato, ganga, fair, trim, price) if x]   # «Mi precio» muy lejano no aplasta la escala: se pega al borde
    lo, hi = min(pts) * 0.92, max(pts) * 1.06
    pos = lambda v: round(min(100.0, max(0.0, 100 * (v - lo) / (hi - lo))), 1)
    if fair and trim and trim > fair:
        caro_from = (fair + trim) / 2
    else:
        caro_from = fair
    cuts = [(lo, "z-barato")]
    if ganga and ganga < barato:
        cuts = [(lo, "z-ganga"), (ganga, "z-barato")]
    cuts.append((barato, "z-justo" if fair else "z-sobre"))
    if caro_from and caro_from > barato:
        cuts.append((caro_from, "z-caro" if trim and trim > fair else "z-sobre"))
    if trim and fair and trim > fair:
        cuts.append((trim, "z-burbuja"))
    segs = [{"l": pos(a), "w": round(pos(b) - pos(a), 1), "c": c} for (a, c), (b, _) in zip(cuts, cuts[1:] + [(hi, "")])]
    return {"segs": [x for x in segs if x["w"] > 0], "price": pos(price), "mine": pos(mine) if mine else None}


def entry_proximity(ticker: str, data: Dict[str, Any], price: Optional[float]) -> tuple:
    """Como `proximity`, pero contra el nivel Barato de la empresa (`exit_plan_service.entry_level`); sin él, «sin»."""
    e = exit_plan_service.entry_level(ticker, data, price) if price else None
    return proximity({"buy_price": e["price"]} if e else None, price)


def watchlist_rows(repo: SqlAlchemyWatchlistRepository, asset_repo: SqlAlchemyAssetRepository,
                   held: Set[str], benchmark: str, weights: Optional[Dict[str, float]] = None,
                   outside: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """Watchlist = Tier 1 + Tier 2 + las de las listas que sigues + las que tienen «Mi precio» (también las de cartera,
    para ampliar) + las añadidas a mano, con la valoración base de su ficha al precio de hoy. Un solo histórico de precios da el precio, la variación del día, la distancia al máximo de 52 semanas y el monitor."""
    from app.application.services import tier_service
    manual = {i["ticker"]: i for i in repo.list_items()}
    auto = asset_repo.get_watch_candidates()
    themes = tier_service.themes_by_ticker(asset_repo.db)
    favs = {a.ticker for a in asset_repo.db.query(DBAsset.ticker).filter(DBAsset.is_favorite.is_(True)).all()}
    muted = tier_service.muted_tickers(asset_repo.db)
    outside = set(outside or ()) - set(manual) - set(auto)   # Tier 3 sin más: solo para verlas en la tabla («Tier 3»); no avisan por aquí
    tickers = sorted(set(manual) | set(auto) | outside)
    data = {t: asset_repo.get_asset_data(t) for t in tickers}
    try:
        df = pm.download_history(tickers + [benchmark]) if tickers else None
    except Exception:
        logger.exception("Watchlist: fallo al descargar el histórico de precios")
        df = None
    bench = df[benchmark] if df is not None and benchmark in df.columns else None
    raw = pm.download_history(tickers + [benchmark], fill=False) if df is not None else None

    today = date.today().isoformat()

    def row(t):
        d, item = data[t], manual.get(t) or {}
        # solo las sesiones de ese valor: antes de abrir su bolsa la «fila de hoy» es el cierre de ayer repetido
        st = pm.price_stats(raw[t], bench) if raw is not None and t in raw.columns else None
        price = st["price"] if st else None
        info = auto.get(t) or {}
        tier = tier_service.tier_of(t in favs, d, t in held)
        mine = my_price(t, d, price)
        origins = [o for o, on in (("manual", t in manual), ("tier1", tier == "1"), ("tier2", tier == "2"), ("tier3", tier == "seg"),
                                   ("lista", bool(info.get("themes"))), ("mine", bool(mine))) if on]
        val = bv.live(t, d, price)
        entry = exit_plan_service.entry_level(t, d, price)   # Barato razonado: la base de «compra»; sin él, «sin valorar»
        group, drop = proximity({"buy_price": entry["price"]} if entry else None, price)   # distancia a Barato
        agroup, adrop = proximity(val, price)   # precio al 18 %: solo para el paso único a Barato de los avisos (legacy)
        stale = bv.staleness(val["inputs"], fetch_reported_dates(t)) if val else None
        # precio al añadirla, ajustado por los splits posteriores (Yahoo ya ajusta el de hoy)
        added_price = item.get("added_price")
        if added_price:
            added_price = added_price / split_service.factor_since(split_service.fetch_splits(t), item.get("added_at"))
        nxt = next_results_date(t, d.get("company_name") or t)
        return {"ticker": t, "name": d.get("company_name") or t, "cur": get_currency_symbol(d.get("currency", "USD"), t), "dec": price_decimals(d.get("currency")),
                "price": price, "held": t in held, "outside": t in outside, "weight": (weights or {}).get(t), "origins": origins, "tier": tier, "themes": [th["name"] for th in themes.get(t, []) if th["watch"] and not th["muted"]],
                "silent": t in muted, "muted_self": bool(d.get(tier_service.MUTE_KEY)), "role": d.get("portfolio_role"), "note": d.get(NOTE_KEY) or "", "stats": st,
                # solo si su mercado ha abierto hoy; si no, la última sesión va en el título
                "day_pct": (st.get("change") or {}).get("1d") if st and st.get("date") == today else None,
                "last_session": st.get("date") if st else None, "last_day_pct": (st.get("change") or {}).get("1d") if st else None,
                "from_high_pct": st.get("from_high_pct") if st else None, "next": nxt,
                "added_at": item.get("added_at"), "added_price": added_price,
                "val": val, "entry": entry, "zone": exit_plan_service.zone(price, entry), "bar": scale_bar(price, entry, (mine or {}).get("price")), "group": group, "agroup": agroup, "adrop_pct": adrop, "drop_pct": drop, "stale": stale, "mine": mine,
                # pestaña «Precio objetivo»: con tu precio y revisado hace menos de MY_PRICE_EXPIRE_DAYS
                "mira": bool(mine and not mine["expired"]),
                # supuestos de la valoración frente a lo real: solo se enseña si son optimistas
                "reality_warn": vr.warning(vr.for_ticker(t, d), "PER" if val["metric"] == "eps" else "P/FCF") if val else None}

    with ThreadPoolExecutor(max_workers=8) as pool:   # la métrica TTM (si no está en caché) se descarga por empresa
        rows = list(pool.map(row, tickers))
    # por lo que falta hasta su Barato (las que ya están en zona primero); sin valorar, al final
    def order(r):
        return (r["drop_pct"] is None, r["drop_pct"] if r["drop_pct"] is not None else 0)
    return sorted(rows, key=order)


@router.get("/watchlist", response_class=HTMLResponse)
def watchlist_page(request: Request, db_session: Session = Depends(get_db)):
    """Página de la Watchlist (la tabla se pide aparte a /watchlist/tabla para no frenar la página)."""
    return templates.TemplateResponse("watchlist.html", {
        "request": request, "settings": get_settings_from_db(db_session), "wl_target": bv.TARGET_RETURN_PCT})


def _names(rows: List[Dict[str, Any]], limit: int = 8) -> str:
    from app.infrastructure.templates import short_name
    names = ", ".join(short_name(r.get("name") or r["ticker"], r["ticker"]) for r in rows[:limit])   # nombres, no tickers
    return names + (f" y {len(rows) - limit} más" if len(rows) > limit else "")


def _basis(r: Dict[str, Any], legacy: bool) -> tuple:
    """(grupo, caída en %, precio de compra) de los avisos: tu Barato, o con legacy el precio al 18 % de antes."""
    v = r["val"]
    if legacy:
        return r["agroup"], r["adrop_pct"], v["buy_price"]
    e = r.get("entry")
    return (r["group"], r["drop_pct"], e["price"]) if e else ("sin", None, None)


def watchlist_attention(rows: List[Dict[str, Any]], legacy: bool = False) -> List[Dict[str, Any]]:
    """Lo accionable de la watchlist (sin las que ya tienes en cartera, salvo tu precio para ampliar), por prioridad.
    Zona y «cerca» se miden contra Barato (sin Barato fijado no avisan); `legacy`: contra el precio al 18 % de antes."""
    mine_rows = [r for r in rows if not r.get("silent")]   # las silenciadas no avisan
    rows = [r for r in mine_rows if not r["held"]]
    fresh = [r for r in rows if r["val"] and not r["val"]["inputs"].get("legacy")]
    out = []
    for r in fresh:
        v = r["val"]
        grp, drop, buy = _basis(r, legacy)
        cagr = f" · rentabilidad estimada {es(v['cagr'], 1)}%" if v["cagr"] is not None else ""
        if grp == "zona":
            # la señal de compra sale de unos supuestos viejos: que se note antes de comprar
            old = " · valoración anticuada: revísala antes de comprar" if (r["stale"] or {}).get("stale") else ""
            old += f" · {r['reality_warn']}: revísalos antes de comprar" if r.get("reality_warn") else ""
            out.append({"prio": 0, "type": "zona", "ticker": r["ticker"], "href": f"/ticker/{r['ticker']}#valoracion", "text": f"Por debajo de su {'precio de compra al ' + es(v['target'], 0) + '%' if legacy else 'Barato'} ({es(buy, 2)}; cotiza a {es(r['price'], 2)}){cagr}{old}"})
        elif grp == "cerca" and r.get("tier") == "1":   # cerca de compra: solo las Tier 1 (objetivo)
            warn = f" · {r['reality_warn']}" if r.get("reality_warn") else ""
            out.append({"prio": 1, "type": "cerca", "ticker": r["ticker"], "href": f"/ticker/{r['ticker']}#valoracion", "text": f"A un {es(drop, 1)}% de su {'precio de compra' if legacy else 'Barato'} ({es(buy, 2)}){cagr}{warn}"})
    for r in mine_rows:   # tu precio puesto a mano (no depende de la valoración); en las de cartera, para ampliar
        m = r.get("mine")
        if not m:
            continue
        if m["hit"]:
            what = "para ampliar" if r["held"] else "de compra"
            out.append({"prio": 0, "type": "mi_precio", "ticker": r["ticker"], "ref": f"{m['price']:.4f}", "href": f"/ticker/{r['ticker']}",
                        "text": f"{'Ampliar: c' if r['held'] else 'C'}otiza a {es(r['price'], 2)}, bajo tu precio {what} ({es(m['price'], 2)})"})
        if m["review_due"]:
            out.append({"prio": 2, "type": "mi_precio_revisar", "ticker": r["ticker"], "ref": m["set_at"], "href": "/watchlist?miprecio=1",
                        "text": f"Revisar tu precio {'para ampliar' if r['held'] else 'de compra'} ({es(m['price'], 2)}), fijado hace {m['age_days']} días"})
    for r in fresh:   # el año corregido a mano ya tiene dato real: la corrección ha dejado de aplicarse
        a = r["val"]["anchor"]
        if a and a["state"] == "expired":
            label = bv.METRICS[r["val"]["metric"]]["label"]
            out.append({"prio": 2, "type": "anchor_expired", "ticker": r["ticker"], "ref": str(a["year"]), "href": f"/ticker/{r['ticker']}#valoracion",
                        "text": f"Tu {label} {a['year']} corregido ({es(a['value'], 2)}) ya ha pasado: el de los últimos 12 meses es {es(a['auto'], 2)} "
                                f"({es(100 * (a['auto'] / a['value'] - 1), 1, sign=True)}% frente a tu corrección). La corrección ya no se aplica: revisa el crecimiento"})
    from app.application.services.insider_service import signal_notices
    out += signal_notices([r["ticker"] for r in rows], prio=1)   # compras de directivos en bolsa
    from app.application.services import estimate_revisions_service
    out += estimate_revisions_service.signal_notices([r["ticker"] for r in rows if r.get("tier") == "1"], prio=2)   # recortes (Tier 1)
    # al alza: Tier 1 en zona o cerca de compra (precio donde quieres y más beneficio esperado)
    out += estimate_revisions_service.rise_notices([r for r in fresh if r.get("tier") == "1" and _basis(r, legacy)[0] in ("zona", "cerca")], prio=1)
    legacy = [r for r in rows if r["val"] and r["val"]["inputs"].get("legacy")]
    if legacy:
        out.append({"prio": 3, "type": "legacy", "ticker": None, "label": f"{len(legacy)} empresas", "text": f"Valoración antigua sin revisar (no generan avisos): {_names(legacy)}"})
    missing = [r for r in rows if not r["val"] and r["price"]]
    if missing:
        out.append({"prio": 3, "type": "missing", "ticker": None, "label": f"{len(missing)} empresas", "text": f"Sin valoración base: {_names(missing)}"})
    return sorted(out, key=lambda a: a["prio"])


def watchlist_monitor(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Monitor de precios de las candidatas (las que tienes en cartera ya salen en el Resumen)."""
    signals = [sig for r in rows if not r["held"] and not r.get("silent") and r["stats"] for sig in pm.price_signals(r["ticker"], r["stats"])]
    return sorted(signals, key=lambda s: (s.get("date") or "", s["ticker"]), reverse=True)


def followed_monitor(db, held: Set[str], shown: Set[str], benchmark: str) -> tuple:
    """Monitor de precios del Tier 2 y 3 que no está en la watchlist (avisa igual que ella). Devuelve (señales, sin datos, tickers)."""
    from app.application.services import tier_service
    tickers = sorted(set(tier_service.followed_outside_watchlist(db)) - held - shown)
    if not tickers:
        return [], set(), []
    try:
        df = pm.download_history(tickers + [benchmark])
        raw = pm.download_history(tickers + [benchmark], fill=False)
    except Exception:
        logger.exception("Monitor del Tier 2 y 3: fallo al descargar el histórico de precios")
        return [], set(tickers), tickers
    bench = df[benchmark] if benchmark in df.columns else None
    signals, no_data = [], set()
    for t in tickers:
        st = pm.price_stats(raw[t], bench) if t in raw.columns else None
        if not st:
            no_data.add(t)
            continue
        signals += pm.price_signals(t, st)
    return signals, no_data, tickers


@router.get("/watchlist/plano")
def watchlist_plano_page():
    """El plano es una pestaña de la Watchlist (#plano); los puntos se piden aparte a `/api/watchlist/plano`."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/watchlist#plano")


@router.get("/api/watchlist/plano")
def watchlist_plano_data(portfolio_service: PortfolioService = Depends(get_portfolio_service), db_session: Session = Depends(get_db)):
    from app.application.services import quality_price_map_service
    held = {i.ticker for i in portfolio_service.get_active_portfolio() if i.shares > 0}
    from app.interfaces.views.market_views import INDEX_CACHE
    return quality_price_map_service.points(db_session, held, INDEX_CACHE["data"])


BASIS_KEY = "watchlist_notices_basis"


def _baseline_barato(db_session: Session, notice_repo: SqlAlchemyNoticeRepository, rows: List[Dict[str, Any]]) -> None:
    """Una sola vez (20/11/2026): los avisos de zona y «cerca» pasan del precio al 18 % a tu Barato. Para que el cambio no
    suelte avisos de golpe, se descartan los que saldrían ahora y antes no (descartar = no vuelven mientras dure la situación)."""
    from app.interfaces.views.settings_views import save_settings_to_db
    if get_settings_from_db(db_session).get(BASIS_KEY) == "barato":
        return
    if not rows or sum(1 for r in rows if r["price"]) < 0.9 * len(rows):
        return   # sin precios (Yahoo caído): no se da por hecho el paso, o saltarían de golpe en la carga siguiente
    before = {notice_service.attention_key("watchlist", a) for a in watchlist_attention(rows, legacy=True)}
    extra = [{**a, "key": notice_service.attention_key("watchlist", a), "ticker": a.get("ticker"), "kind": a.get("type")}
             for a in watchlist_attention(rows) if a.get("type") in ("zona", "cerca", "estimate_rise")
             and notice_service.attention_key("watchlist", a) not in before]
    if extra:
        notice_repo.dismiss_attention("watchlist", extra)
    save_settings_to_db(db_session, {BASIS_KEY: "barato"})


@router.get("/watchlist/tabla", response_class=HTMLResponse)
def watchlist_fragment(
    request: Request,
    repo: SqlAlchemyWatchlistRepository = Depends(get_watchlist_repository),
    asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository),
    portfolio_service: PortfolioService = Depends(get_portfolio_service),
    db_session: Session = Depends(get_db),
    notice_repo: SqlAlchemyNoticeRepository = Depends(get_notice_repository),
):
    """Contenido de la página Watchlist: avisos, monitor y tabla (se carga aparte para no frenar la página)."""
    from app.interfaces.views.market_views import portfolio_weights
    active = [i for i in portfolio_service.get_active_portfolio() if i.shares > 0]
    held = {i.ticker for i in active}
    benchmark = (get_settings_from_db(db_session).get("performance") or {}).get("benchmark_ticker") or "URTH"
    from app.application.services import tier_service
    tier3 = {t for t, tier in tier_service.followed_outside_watchlist(db_session).items() if tier == "seg"}
    all_rows = watchlist_rows(repo, asset_repo, held, benchmark, portfolio_weights(active, asset_repo), outside=tier3)
    # el Tier 3 sin más solo sale en la tabla (filtro «Tier 3»): alertas, monitor y avisos siguen como antes
    rows = [r for r in all_rows if not r["outside"]]
    # alertas (cambios de zona y caídas) con los precios que ya tenemos, en segundo plano
    alerts_service.scan_in_background({r["ticker"]: r["price"] for r in rows if r["price"]}, {r["ticker"] for r in rows})
    # el Tier 2 y 3 que no está en la watchlist no sale en la tabla, pero avisa igual (monitor y compras de directivos)
    extra, extra_no_data, extra_tickers = followed_monitor(db_session, held, {r["ticker"] for r in rows}, benchmark)
    monitor = sorted(watchlist_monitor(rows) + extra, key=lambda s: (s.get("date") or "", s["ticker"]), reverse=True)
    from app.application.services.insider_service import signal_notices
    _baseline_barato(db_session, notice_repo, rows)
    attention = sorted(watchlist_attention(rows) + signal_notices(extra_tickers, prio=1), key=lambda a: a["prio"])
    attention, signals, history = notice_service.track(notice_repo, "watchlist", attention, monitor,
                                                       no_data={r["ticker"] for r in rows if not r["stats"]} | extra_no_data)
    return templates.TemplateResponse("_watchlist_table.html", {
        "request": request, "rows": all_rows, "attention": attention, "signals": signals, "signal_history": history,
        "seen_keys": [a["key"] for a in attention if a["seen"]], "dismissed_keys": notice_repo.dismissed_keys("watchlist"),
        "target": bv.TARGET_RETURN_PCT, "metrics": bv.METRICS, "zone_labels": exit_plan_service.ZONE_LABELS, "near": NEAR_PCT, "watch": WATCH_PCT, "list_limit": LIST_LIMIT, "my_review": MY_PRICE_REVIEW_DAYS,
    })


@router.post("/api/watchlist")
def add_to_watchlist(
    payload: WatchlistAdd,
    repo: SqlAlchemyWatchlistRepository = Depends(get_watchlist_repository),
    asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository),
    db_session: Session = Depends(get_db),
):
    """Añadir = pasarla a Tier 2 (vigilancia). Solo si aún no está en tu base de datos se apunta «a mano»."""
    from app.application.services import tier_service
    ticker = payload.ticker.strip().upper()
    if not ticker:
        raise HTTPException(status_code=400, detail="Indica un ticker")
    asset = db_session.query(DBAsset).filter(DBAsset.ticker == ticker).first()
    if repo.get_by_ticker(ticker) or (asset and tier_service.tier_of(asset.is_favorite, asset.data) in ("1", "2")):
        raise HTTPException(status_code=400, detail=f"{ticker} ya está en la watchlist")
    ensure_prices_cached([ticker], asset_repo)
    p = _price(ticker)
    if not p:
        raise HTTPException(status_code=400, detail=f"No hay cotización para {ticker}: revisa el ticker (p. ej. ASML.AS, LIFCO-B.ST)")
    if (payload.note or "").strip():
        asset_repo.save_asset_data(ticker, NOTE_KEY, payload.note.strip())
    if asset:
        tier_service.set_tier(db_session, ticker, "2")
        return {"status": "success", "tier": "2"}
    return {"status": "success", "item": repo.add_item(ticker, p["price"])}


@router.put("/api/watchlist/{ticker}/note")
def update_watchlist_note(
    ticker: str,
    payload: WatchlistNote,
    asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository),
):
    asset_repo.save_asset_data(ticker.upper(), NOTE_KEY, (payload.note or "").strip() or None)
    return {"status": "success"}


@router.put("/api/watchlist/{ticker}/mi-precio")
def update_my_price(
    ticker: str,
    payload: MyPricePayload,
    asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository),
):
    """Pone, confirma (mismo precio: vuelve a contar los 90 días) o quita tu precio de compra a mano."""
    if payload.price is not None and payload.price <= 0:
        raise HTTPException(status_code=400, detail="El precio tiene que ser mayor que cero")
    value = {"price": payload.price, "set_at": date.today().isoformat()} if payload.price else None
    data = asset_repo.get_asset_data(ticker.upper()) or {}
    log = list(data.get(MY_PRICE_LOG_KEY) or [])
    prev = data.get(MY_PRICE_KEY) or {}
    if not log and prev.get("price"):   # el que había antes de llevar el historial
        log.append({"date": (prev.get("set_at") or date.today().isoformat())[:10], "price": prev["price"]})
    if (log[-1]["price"] if log else None) != (value or {}).get("price"):
        log.append({"date": date.today().isoformat(), "price": (value or {}).get("price")})   # None: lo quitaste
        asset_repo.save_asset_data(ticker.upper(), MY_PRICE_LOG_KEY, log)
    asset_repo.save_asset_data(ticker.upper(), MY_PRICE_KEY, value)
    return {"status": "success", "mine": value}


@router.delete("/api/watchlist/{ticker}")
def remove_from_watchlist(ticker: str, repo: SqlAlchemyWatchlistRepository = Depends(get_watchlist_repository),
                          db_session: Session = Depends(get_db)):
    """Quitar = bajarla de Tier 2 a Tier 3 (sigue con agenda y resultados) y quitar la marca «a mano» si la tenía.
    Si es Tier 1, de una lista que sigues o tiene «Mi precio», sigue en la watchlist."""
    from app.application.services import tier_service
    t = ticker.upper()
    asset = db_session.query(DBAsset).filter(DBAsset.ticker == t).first()
    tier = tier_service.tier_of(asset.is_favorite, asset.data) if asset else None
    manual = repo.delete_item(t)
    if tier != "2" and not manual:
        raise HTTPException(status_code=404, detail="No es Tier 2 ni está añadida a mano")
    if asset and tier in ("2", None):   # Tier 2 o añadida a mano sin nivel: pasa a Tier 3 (agenda y resultados)
        tier_service.set_tier(db_session, t, "seg")
    return {"status": "success"}


class NoticeSeen(BaseModel):
    keys: List[str]
    seen: bool = True


@router.post("/api/notices/seen")
def mark_notices_seen(payload: NoticeSeen, notice_repo: SqlAlchemyNoticeRepository = Depends(get_notice_repository),
                      db: Session = Depends(get_db)):
    """Marca (o desmarca) avisos como vistos; vuelven a salir como nuevos si desaparecen y reaparecen.
    Un aviso de noticia leído deja también la noticia como leída (campana, Noticias y Centro de mando)."""
    from app.application.services.notification_service import news_ids_in_notices
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    news_ids = news_ids_in_notices(payload.keys)
    if news_ids and payload.seen:
        SqlAlchemyThesisRepository(db).mark_news_seen(news_ids)
    return {"status": "success", "updated": notice_repo.set_seen(payload.keys, payload.seen)}


@router.post("/api/notices/dismiss")
def dismiss_notices(payload: NoticeSeen, notice_repo: SqlAlchemyNoticeRepository = Depends(get_notice_repository)):
    """Descarta avisos (borrado lógico): no vuelven a salir mientras dure el episodio. seen=false los recupera."""
    return {"status": "success", "updated": notice_repo.set_dismissed(payload.keys, payload.seen)}


@router.delete("/api/notices/{notice_id}")
def delete_notice(notice_id: int, notice_repo: SqlAlchemyNoticeRepository = Depends(get_notice_repository)):
    """Borra una señal del histórico (las activas no se pueden borrar: volverían a salir)."""
    if not notice_repo.delete_inactive(notice_id):
        raise HTTPException(status_code=404, detail="No está en el histórico")
    return {"status": "success"}


class NoticeClear(BaseModel):
    scope: str


@router.post("/api/notices/clear")
def clear_notice_history(payload: NoticeClear, notice_repo: SqlAlchemyNoticeRepository = Depends(get_notice_repository)):
    return {"status": "success", "deleted": notice_repo.clear_history(payload.scope, "signal")}


class TierPayload(BaseModel):
    tier: Optional[str] = None   # '1', '2', 'seg' o vacío (ninguno)


@router.post("/api/ticker/{ticker}/nivel")
def set_level(ticker: str, payload: TierPayload, db_session: Session = Depends(get_db)):
    """Cambia el nivel de una empresa (Tier 1 = la estrella de favorita, Tier 2, Tier 3 o ninguno)."""
    from app.application.services import tier_service
    tier = payload.tier if payload.tier in ("1", "2", "seg") else None
    try:
        return {"status": "success", **tier_service.set_tier(db_session, ticker, tier)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/watchlist/niveles")
def levels_review(db_session: Session = Depends(get_db)):
    """Tier 1 y Tier 2, para repasarlos de un vistazo."""
    from app.application.services import tier_service
    out = []
    for a in db_session.query(DBAsset).all():
        tier = tier_service.tier_of(a.is_favorite, a.data)
        if tier in ("1", "2"):
            out.append({"ticker": a.ticker, "name": (a.data or {}).get("company_name") or a.ticker, "tier": tier})
    return {"items": sorted(out, key=lambda x: (x["tier"], x["ticker"])), "tier1_max": tier_service.TIER1_SOFT_MAX}


class MutePayload(BaseModel):
    muted: bool = True


@router.post("/api/ticker/{ticker}/silencio")
def mute_company(ticker: str, payload: MutePayload, db_session: Session = Depends(get_db)):
    """Silencia (o no) todos los avisos de una empresa."""
    from app.application.services import tier_service
    try:
        return {"status": "success", "muted": tier_service.set_muted(db_session, ticker, payload.muted)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
