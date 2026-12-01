import logging
import time
import datetime
import concurrent.futures
import threading
import yfinance as yf
import pandas as pd
from typing import Any, Dict, Optional
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from app.infrastructure.db.database import get_db
from app.infrastructure.db.models import DBAsset, DBTransaction
from app.domain.models import TransactionType
from app.infrastructure.dependencies import (
    get_asset_repository,
    get_portfolio_service,
    get_performance_service,
    get_settings_from_db,
    get_watchlist_repository,
)
from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
from app.infrastructure.repositories.sqlalchemy_watchlist_repository import SqlAlchemyWatchlistRepository
from app.application.services import market_cache
from app.application.services.portfolio_service import PortfolioService
from app.application.services.performance_service import PerformanceService
from app.infrastructure.templates import templates, EXT_BIG_PCT, EXT_MIN_PCT

from app.application.services.alerts_service import scan_in_background

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Market Views"])

# Cache global simple para la página de inicio
# prices_update: timestamp del último fetch de precios (TTL corto)
# last_update: timestamp del último fetch de eventos (TTL largo)
INDEX_CACHE = {"data": {}, "last_update": 0, "prices_update": 0, "upcoming_events": []}

PRICE_TTL = 120   # precios: 2 minutos
EVENT_TTL = 600   # eventos: 10 minutos

def is_reload_request(request: Request) -> bool:
    """Detecta si la petición es un refresco de página (F5 o Ctrl+F5)"""
    cache_control = request.headers.get("cache-control", "").lower()
    pragma = request.headers.get("pragma", "").lower()
    return "no-cache" in cache_control or "max-age=0" in cache_control or "no-cache" in pragma

def get_currency_symbol(currency_code, ticker=""):
    symbols = {'USD': '$', 'EUR': '€', 'GBP': '£', 'GBp': 'p', 'JPY': '¥', 'CAD': 'C$', 'AUD': 'A$', 'CHF': 'Fr', 'CNY': '¥', 'HKD': 'HK$',
               'NZD': 'NZ$', 'SEK': 'kr', 'KRW': '₩', 'SGD': 'S$', 'NOK': 'kr', 'DKK': 'kr', 'MXN': '$', 'INR': '₹', 'PLN': 'zł',
               'CZK': 'Kč', 'HUF': 'Ft', 'BRL': 'R$', 'ZAR': 'R', 'TWD': 'NT$', 'ILS': '₪', 'TRY': '₺'}
    symbol = symbols.get(currency_code)
    if symbol: return symbol
    if ticker.endswith(('.MC', '.PA', '.AS', '.MI', '.DE', '.BR', '.LS', '.HE', '.VI', '.IR')): return '€'
    if ticker.endswith('.L'): return '£'
    if ticker.endswith('.WA'): return 'zł'
    if ticker.endswith(('.ST', '.OL', '.CO')): return 'kr'
    # una moneda sin símbolo conocido: su código (PLN, DKK…) mejor que un «$» que no es
    return currency_code if currency_code and currency_code != 'USD' else '$'

NO_CENTS = {"JPY", "KRW", "HUF", "CLP", "IDR", "ISK", "VND"}   # monedas que se cotizan sin decimales (81.230 ¥)


def price_decimals(currency_code) -> int:
    """Decimales con los que se enseña un precio: 0 en yenes, wones… (como Google); 2 en el resto."""
    return 0 if (currency_code or "").upper() in NO_CENTS else 2


def get_region_for_asset(ticker, country):
    country_lower = country.lower() if country else ""
    europe = ["united kingdom", "germany", "france", "italy", "spain", "netherlands", "switzerland", "sweden", "poland", "belgium", "austria", "denmark", "finland", "ireland", "norway", "portugal", "greece", "czech republic", "hungary"]
    
    # 1. Check ticker suffixes for Europe
    eur_suffixes = ('.MC', '.PA', '.AS', '.MI', '.WA', '.L', '.ST', '.DE', '.SW', '.AT', '.OL')
    if ticker.upper().endswith(eur_suffixes):
        return "Europa"
        
    # 2. Check country name
    if "united states" in country_lower or "usa" in country_lower:
        return "USA"
    elif any(c in country_lower for c in europe):
        return "Europa"
        
    # 3. Fallback for tickers without suffix (mostly USA)
    if country_lower in ("", "-"):
        if '.' not in ticker:
            return "USA"
            
    return "Otros"

_MARKET_COUNTRIES = {
    "nordicos": ("sweden", "norway", "denmark", "finland", "iceland"),
    "uk": ("united kingdom", "jersey", "guernsey", "isle of man"),
    "europa": ("germany", "france", "italy", "spain", "netherlands", "switzerland", "poland", "belgium",
               "austria", "ireland", "portugal", "greece", "czech republic", "hungary", "luxembourg", "cyprus", "malta",
               "monaco", "liechtenstein"),
    "america": ("canada", "mexico", "brazil", "argentina", "chile", "colombia", "peru", "uruguay", "panama",
                "bermuda", "cayman islands", "puerto rico", "bahamas"),
    "oceania": ("australia", "new zealand"),
    "asia": ("japan", "china", "hong kong", "taiwan", "singapore", "south korea", "korea", "india", "indonesia",
             "thailand", "malaysia", "philippines", "vietnam", "israel", "macau"),
}
_MARKET_SUFFIXES = {
    "nordicos": (".ST", ".OL", ".CO", ".HE", ".IC"),
    "uk": (".L", ".IL"),
    "europa": (".MC", ".PA", ".AS", ".MI", ".WA", ".DE", ".F", ".SW", ".AT", ".BR", ".LS", ".VI", ".IR", ".PR"),
    "america": (".TO", ".V", ".CN", ".NE", ".MX", ".SA", ".BA", ".SN"),
    "oceania": (".AX", ".NZ"),
    "asia": (".T", ".HK", ".SS", ".SZ", ".TW", ".TWO", ".SI", ".KS", ".KQ", ".NS", ".BO", ".JK", ".BK", ".KL", ".TA"),
}

def get_market_group(ticker, country):
    """Grupo de países del filtro «Actividad del día»: usa, europa, uk, nordicos, america, oceania, asia u otros.
    Manda el país de la empresa (TSM → Asia aunque cotice en EE.UU.); si falta, el sufijo del ticker."""
    c = (country or "").strip().lower()
    if c in ("united states", "usa", "us"):
        return "usa"
    for group, countries in _MARKET_COUNTRIES.items():
        if c in countries:
            return group
    t = (ticker or "").upper()
    for group, suffixes in _MARKET_SUFFIXES.items():
        if t.endswith(suffixes):
            return group
    if c in ("", "-") and "." not in t:
        return "usa"
    return "otros"

# País de la empresa para el filtro «Actividad del día»: yfinance da el nombre en inglés → (ISO 2, nombre en español)
_COUNTRIES = {
    "united states": ("US", "Estados Unidos"), "usa": ("US", "Estados Unidos"), "us": ("US", "Estados Unidos"),
    "sweden": ("SE", "Suecia"), "france": ("FR", "Francia"), "canada": ("CA", "Canadá"), "united kingdom": ("GB", "Reino Unido"),
    "spain": ("ES", "España"), "switzerland": ("CH", "Suiza"), "germany": ("DE", "Alemania"), "australia": ("AU", "Australia"),
    "netherlands": ("NL", "Países Bajos"), "italy": ("IT", "Italia"), "mexico": ("MX", "México"), "japan": ("JP", "Japón"),
    "poland": ("PL", "Polonia"), "norway": ("NO", "Noruega"), "luxembourg": ("LU", "Luxemburgo"), "ireland": ("IE", "Irlanda"),
    "greece": ("GR", "Grecia"), "uruguay": ("UY", "Uruguay"), "denmark": ("DK", "Dinamarca"), "china": ("CN", "China"),
    "singapore": ("SG", "Singapur"), "taiwan": ("TW", "Taiwán"), "finland": ("FI", "Finlandia"), "cyprus": ("CY", "Chipre"),
    "new zealand": ("NZ", "Nueva Zelanda"), "south korea": ("KR", "Corea del Sur"), "korea": ("KR", "Corea del Sur"),
    "hong kong": ("HK", "Hong Kong"), "belgium": ("BE", "Bélgica"), "austria": ("AT", "Austria"), "portugal": ("PT", "Portugal"),
    "czech republic": ("CZ", "Chequia"), "hungary": ("HU", "Hungría"), "brazil": ("BR", "Brasil"), "argentina": ("AR", "Argentina"),
    "chile": ("CL", "Chile"), "colombia": ("CO", "Colombia"), "peru": ("PE", "Perú"), "panama": ("PA", "Panamá"),
    "bermuda": ("BM", "Bermudas"), "cayman islands": ("KY", "Islas Caimán"), "india": ("IN", "India"), "indonesia": ("ID", "Indonesia"),
    "thailand": ("TH", "Tailandia"), "malaysia": ("MY", "Malasia"), "philippines": ("PH", "Filipinas"), "vietnam": ("VN", "Vietnam"),
    "israel": ("IL", "Israel"), "jersey": ("JE", "Jersey"), "guernsey": ("GG", "Guernsey"), "isle of man": ("IM", "Isla de Man"),
    "macau": ("MO", "Macao"), "iceland": ("IS", "Islandia"), "malta": ("MT", "Malta"), "monaco": ("MC", "Mónaco"),
    "liechtenstein": ("LI", "Liechtenstein"), "puerto rico": ("PR", "Puerto Rico"), "bahamas": ("BS", "Bahamas"),
}
_SUFFIX_COUNTRY = {
    ".MC": "spain", ".PA": "france", ".AS": "netherlands", ".MI": "italy", ".DE": "germany", ".F": "germany", ".SW": "switzerland",
    ".L": "united kingdom", ".IL": "united kingdom", ".ST": "sweden", ".OL": "norway", ".CO": "denmark", ".HE": "finland",
    ".IC": "iceland", ".WA": "poland", ".AT": "greece", ".BR": "belgium", ".LS": "portugal", ".VI": "austria", ".IR": "ireland",
    ".PR": "czech republic", ".TO": "canada", ".V": "canada", ".CN": "canada", ".NE": "canada", ".MX": "mexico", ".SA": "brazil",
    ".BA": "argentina", ".SN": "chile", ".AX": "australia", ".NZ": "new zealand", ".T": "japan", ".HK": "hong kong",
    ".SS": "china", ".SZ": "china", ".TW": "taiwan", ".TWO": "taiwan", ".SI": "singapore", ".KS": "south korea",
    ".KQ": "south korea", ".NS": "india", ".BO": "india", ".JK": "indonesia", ".BK": "thailand", ".KL": "malaysia", ".TA": "israel",
}
# Sesión de bolsa de cada grupo (los tres botones de «Actividad del día»; cada uno, un globo: 🌎 🌍 🌏)
MARKET_SESSION = {"usa": "america", "america": "america", "europa": "europa", "uk": "europa", "nordicos": "europa",
                  "asia": "asiapac", "oceania": "asiapac", "otros": "otros"}


def country_info(ticker, country):
    """(código ISO 2, nombre en español) del país de la empresa. Si falta, el del sufijo del ticker; sin sufijo, EE. UU."""
    c = (country or "").strip().lower()
    if c in _COUNTRIES:
        return _COUNTRIES[c]
    t = (ticker or "").upper()
    for suffix, name in sorted(_SUFFIX_COUNTRY.items(), key=lambda kv: -len(kv[0])):   # «.TWO» antes que «.T»
        if t.endswith(suffix):
            return _COUNTRIES[name]
    if "." not in t:
        return _COUNTRIES["united states"]
    return ("", "Sin país")


# Nombre de cada grupo para mostrarlo (filtro «Región» de la base de datos), en este orden
MARKET_GROUP_LABELS = {"usa": "EE. UU.", "europa": "Europa", "uk": "Reino Unido", "nordicos": "Nórdicos",
                       "america": "América (sin EE. UU.)", "asia": "Asia", "oceania": "Oceanía", "otros": "Otros"}

DAYS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def session_label(last_date, today) -> str:
    """Cómo se llama la última sesión de un mercado que aún no ha abierto hoy: «ayer», el día de la semana si es de esta
    semana o del fin de semana pasado («vie» un lunes), o la fecha."""
    if not last_date:
        return ""
    days = (today - last_date).days
    if days == 1:
        return "ayer"
    if days <= 6:
        return DAYS_ES[last_date.weekday()]
    return last_date.strftime("%d/%m")


MOVERS_TOP = 2   # cuántas suben / bajan más se enseñan en la tarjeta «Valor total»


def portfolio_day(active_portfolio, asset_repo, today: Optional[datetime.date] = None) -> Dict[str, Any]:
    """Cómo va hoy la cartera, con los precios en caché. La misma cuenta que Cartera (day_change): en € incluye lo que se
    ha movido la divisa desde ayer. La usan la tarjeta «Mi Cartera» de Mercado y la cifra del día de la barra de arriba.
    ext: el «hoy» ya sumado con el pre/post-market de EE. UU., como debajo del Valor actual de Cartera (no entra en eur).
    invested: lo pagado en € por las posiciones con precio (como Cartera: al cambio de cada compra), para la plusvalía.
    movers: las MOVERS_TOP que más suben y las que más bajan hoy, de las que ya han abierto."""
    from app.interfaces.views.portfolio_views import day_change, ext_day_eur
    today = today or datetime.date.today()
    now, prev, invested, missing, open_ = 0.0, 0.0, 0.0, [], False
    ext_eur, ext_kinds, moves = 0.0, set(), []
    for item in active_portfolio:
        d = INDEX_CACHE["data"].get(item.ticker)
        if not d or not d.get("price"):
            missing.append(item.ticker)
            continue
        cur = asset_repo.get_asset_data(item.ticker).get("currency", "USD")
        day = day_change(item.shares, d["price"], d["prev"], d.get("last_date"), cur, today)
        value = item.shares * d["price"] * day["rate"]
        now += value
        prev += value - day["eur"]
        invested += item.total_cost_eur if (cur or "EUR").upper() != "EUR" and item.total_cost_eur > 0 else item.shares * item.average_price * day["rate"]
        open_ = open_ or not day["closed"]
        if not day["closed"]:
            moves.append({"ticker": item.ticker, "pct": day["pct"]})
        x = ext_day_eur(item.shares, ext_day(item.ticker), day, day["rate"])
        if x:
            ext_eur += x["eur"]
            if abs(x["pct"]) >= EXT_MIN_PCT:   # sin movimiento relevante en ninguna posición, la línea del extendido no sale
                ext_kinds.add(x["kind"])
    ranked = sorted(moves, key=lambda m: m["pct"], reverse=True)
    up, down = [m for m in ranked if m["pct"] > 0][:MOVERS_TOP], [m for m in reversed(ranked) if m["pct"] < 0][:MOVERS_TOP]
    return {"value": now, "eur": now - prev, "pct": ((now / prev) - 1) * 100 if prev > 0 else 0.0,
            "any_open": open_, "missing": missing, "invested": invested,
            "movers": {"up": up, "down": down},
            "ext": {"total": now - prev + ext_eur, "eur": ext_eur, "kinds": sorted(ext_kinds)} if ext_kinds else None}


def portfolio_weights(active_portfolio, asset_repo) -> Dict[str, float]:
    """Peso de cada posición (% del valor en €) con los precios en caché; las que no tienen precio, fuera."""
    from app.interfaces.views.portfolio_views import day_change
    values = {}
    for item in active_portfolio:
        d = INDEX_CACHE["data"].get(item.ticker)
        if d and d.get("price"):
            day = day_change(item.shares, d["price"], d["prev"], d.get("last_date"), asset_repo.get_asset_data(item.ticker).get("currency", "USD"))
            values[item.ticker] = item.shares * d["price"] * day["rate"]
    total = sum(values.values())
    return {t: 100 * v / total for t, v in values.items()} if total > 0 else {}


def ensure_prices_cached(tickers: list, asset_repo, wait: bool = False) -> None:
    """Asegura que los tickers provistos tengan su precio y variación en INDEX_CACHE.
    Si faltan, se descargan (y se espera); si solo están viejos, se muestran y se actualizan en segundo plano.
    wait=True (F5): se descargan ya y se espera, para que la página salga con los nuevos sin recargarse después."""
    tickers = list(set([t for t in tickers if t and not t.startswith('^')]))
    if not tickers:
        return
    if not INDEX_CACHE["data"]:
        _load_price_snapshot()   # tras un reinicio: lo último guardado, mientras se actualiza
    currencies = set()
    for t in tickers:
        try:
            currencies.add(asset_repo.get_asset_data(t).get("currency", "USD"))
        except Exception:
            currencies.add("USD")
    symbols = tickers + [f"{c}EUR=X" for c in currencies if c != "EUR"]
    missing = [t for t in symbols if t not in INDEX_CACHE["data"] and t not in INDEX_CACHE.get("unavailable", ())]
    try:
        if missing or wait:
            refresh_index_prices(symbols, [])
        elif time.time() - INDEX_CACHE.get("prices_update", 0) > 300:
            start_price_refresh(symbols, [])
    except Exception as e:
        print(f"Error fetching prices in ensure_prices_cached: {e}")


_price_refresh_lock = threading.Lock()


def _load_price_snapshot() -> None:
    snap = market_cache.load_snapshot()
    if not snap:
        return
    INDEX_CACHE["data"].update({t: {**d, "last_date": datetime.date.fromisoformat(d["last_date"]) if d.get("last_date") else None}
                                for t, d in snap.get("data", {}).items() if t not in INDEX_CACHE["data"]})
    INDEX_CACHE["prices_update"] = snap.get("updated", 0)


def filled_previous_session(data: pd.DataFrame) -> list:
    """Valores cuya sesión de hoy tiene volumen pero la anterior no (Yahoo la ha rellenado con un cierre viejo). Los índices
    y las divisas no traen volumen: no entran."""
    if "Volume" not in data:
        return []
    vols = data["Volume"]
    if isinstance(vols, pd.Series):
        return []
    out = []
    for t in vols.columns:
        v = vols[t].dropna()
        if len(v) > 1 and v.iloc[-1] > 0 and v.iloc[-2] == 0:
            out.append(t)
    return out


def previous_close_for(tickers: list) -> dict:
    """Cierre anterior según Yahoo (info.regularMarketPreviousClose), en paralelo; solo para los pocos que lo necesitan."""
    if not tickers:
        return {}
    from concurrent.futures import ThreadPoolExecutor

    def one(t):
        try:
            info = yf.Ticker(t).info or {}
            v = info.get("regularMarketPreviousClose") or info.get("previousClose")
            return t, float(v) if v else None
        except Exception:
            return t, None
    with ThreadPoolExecutor(max_workers=8) as pool:
        return {t: v for t, v in pool.map(one, tickers) if v}


def refresh_index_prices(symbols: list, alert_tickers: list) -> None:
    """Precio y cierre anterior de cada valor (una sola descarga de 5 sesiones) → INDEX_CACHE y foto en disco."""
    data = yf.download(sorted(set(symbols)), period="5d", progress=False)
    if data.empty or "Close" not in data:
        return
    closes = data["Close"]
    if isinstance(closes, pd.Series):
        closes = closes.to_frame(symbols[0])
    # cierre de hoy vacío en Yahoo para bolsas que ya han cotizado hoy (p. ej. Tokio): se completa con el intradía
    from app.application.services.session_fill import fill_today
    closes = fill_today(closes)
    # sesiones que Yahoo rellena repitiendo el último cierre con volumen 0 (le pasa a Varsovia): ese «cierre anterior» es
    # de hace días y la variación del día sale falsa (+8,7 % en vez de +0,8 %). Para esos, el cierre anterior de verdad.
    real_prev = previous_close_for(filled_previous_session(data))
    fresh = {}
    for t in closes.columns:
        col_close = closes[t].dropna()
        if col_close.empty:
            continue
        last_date = col_close.index[-1].date()
        price = float(col_close.iloc[-1])
        prev = float(col_close.iloc[-2]) if len(col_close) > 1 else price
        if len(col_close) > 1:
            # a veces Yahoo no trae la sesión anterior: si hay un hueco raro, cierre anterior de fast_info
            gap = (last_date - col_close.index[-2].date()).days
            if gap > (3 if last_date.weekday() == 0 else 1):
                try:
                    prev = float(yf.Ticker(t).fast_info["previous_close"])
                except Exception:
                    pass
        if real_prev.get(t):
            prev = real_prev[t]
        fresh[t] = {"price": price, "prev": prev, "last_date": last_date}
        old = INDEX_CACHE["data"].get(t) or {}
        if "ext" in old and old.get("last_date") == last_date:
            fresh[t]["ext"], fresh[t]["ext_asked"] = old["ext"], old.get("ext_asked", 0)   # el pre/post-market se actualiza aparte (start_extended_refresh)
    INDEX_CACHE["data"].update(fresh)
    INDEX_CACHE["unavailable"] = (set(INDEX_CACHE.get("unavailable", ())) - set(fresh)) | (set(symbols) - set(fresh))
    INDEX_CACHE["prices_update"] = time.time()
    market_cache.save_snapshot({"updated": INDEX_CACHE["prices_update"], "data": {
        t: {**d, "last_date": d["last_date"].isoformat() if d.get("last_date") else None} for t, d in INDEX_CACHE["data"].items()}})
    start_extended_refresh()
    # alertas con los precios recién descargados (en segundo plano: descarga histórico)
    if alert_tickers:
        scan_in_background({t: INDEX_CACHE["data"][t]["price"] for t in alert_tickers if t in INDEX_CACHE["data"]})


EXT_REFRESH_SECONDS = 240   # cada cuánto, como mucho, se vuelve a pedir el pre/post-market
from zoneinfo import ZoneInfo
_NY, _MADRID = ZoneInfo("America/New_York"), ZoneInfo("Europe/Madrid")
_ext_lock = threading.Lock()


def is_us_listing(ticker: str) -> bool:
    """Cotiza en EE. UU. (sin sufijo de bolsa): los únicos con pre-market y post-market en Yahoo."""
    return bool(ticker) and not any(c in ticker for c in ".^=-")


templates.env.globals["is_us_listing"] = is_us_listing


def results_icon(m: dict) -> Optional[dict]:
    """Icono «presentó resultados» de una fila de Actividad del día: {tip} si el movimiento que enseña es la reacción a ellos.
    La fila de hoy (también la del pre-market) es la de hoy; la de «sin abrir», la de su última sesión."""
    from app.application.services import results_reaction_service
    today = datetime.date.today()
    day = today if (not m.get("not_open") or m.get("lead")) else (INDEX_CACHE["data"].get(m.get("name")) or {}).get("last_date")
    try:
        return results_reaction_service.icon(m["name"], day, today) if day else None
    except Exception:   # un extra: si falla, la fila sale igual
        return None


templates.env.globals["results_icon"] = results_icon


def extended_from_bars(closes: pd.DataFrame, data: dict) -> dict:
    """Último precio fuera de horario (pre-market antes de las 9:30 o post-market desde las 16:00, hora de Nueva York) de
    cada valor, frente a su último cierre: {ticker: {price, pct, kind 'pre'|'post', time 'HH:MM' en hora de aquí}}.
    El post-market cuenta si es de su última sesión; el pre-market, si es de después (el de hoy)."""
    out = {}
    for t in closes.columns:
        d, col = data.get(t) or {}, closes[t].dropna()
        if col.empty or not d.get("price") or not d.get("last_date"):
            continue
        ts = col.index[-1]
        ts = (ts.tz_localize("UTC") if ts.tzinfo is None else ts).tz_convert("America/New_York")
        minutes = ts.hour * 60 + ts.minute
        kind = "pre" if minutes < 570 else ("post" if minutes >= 960 else None)
        if not kind or ts.date() < d["last_date"] or (kind == "pre" and ts.date() == d["last_date"]):
            continue
        px = float(col.iloc[-1])
        out[t] = {"price": px, "chg": px - d["price"],
                  "pct": round((px / d["price"] - 1) * 100, 2) + 0.0, "kind": kind,   # + 0.0: sin «−0,00 %»
                  "time": ts.tz_convert("Europe/Madrid").strftime("%H:%M"), "date": ts.date().isoformat()}   # día en Nueva York
    return out


_STARTED = time.time()


def _wants_ext(d: dict, now: datetime.datetime) -> bool:
    """Si toca pedir el horario extendido de un valor: en el pre-market (4:00–9:30 en Nueva York) o el post-market
    (16:00–20:00) de un día laborable, salvo si ya ha abierto hoy y está en sesión; fuera de esas horas, solo si no se ha
    pedido desde que acabó el post-market de su última sesión o desde el arranque (la foto en disco puede ser vieja)."""
    ny = now.astimezone(_NY)
    minutes = ny.hour * 60 + ny.minute
    if ny.weekday() < 5 and (240 <= minutes < 570 or 960 <= minutes < 1200):
        return True
    if ny.weekday() < 5 and 570 <= minutes < 960 and d["last_date"] == ny.date():
        return False
    post_end = datetime.datetime.combine(d["last_date"], datetime.time(20, 0), _NY).timestamp()
    return d.get("ext_asked", 0) < max(_STARTED, min(post_end, now.timestamp()))


def refresh_extended_prices(now: Optional[datetime.datetime] = None) -> None:
    """Pre-market / post-market de los valores de EE. UU. (una descarga de barras de 5 min con horario extendido)
    → INDEX_CACHE[t]['ext']: el pre-market y el post-market de su última sesión cuando aún no ha abierto hoy (se enseña
    junto a la variación de su última sesión) y el post-market de hoy (corrige la variación del día de la cartera)."""
    now = now or datetime.datetime.now(_MADRID)
    data = INDEX_CACHE["data"]
    tickers = sorted(t for t, d in data.items() if is_us_listing(t) and d.get("price") and d.get("last_date")
                     and _wants_ext(d, now))
    INDEX_CACHE["ext_update"] = time.time()
    if not tickers:
        return
    # valor a valor con Ticker.history: yf.download no aguanta dos descargas a la vez (comparten un almacén interno) y
    # esta, en segundo plano, se cruzaba con la del histórico (las posiciones se quedaban sin precio al inicio del periodo)
    def bars(t):
        try:
            h = yf.Ticker(t).history(period="2d", interval="5m", prepost=True)
            return t, h["Close"] if not h.empty else None
        except Exception:
            return t, None
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        series = {t: c for t, c in pool.map(bars, tickers) if c is not None}
    if not series:
        return
    closes = pd.DataFrame({t: c.tz_convert("UTC") if c.index.tz is not None else c for t, c in series.items()})
    quotes = extended_from_bars(closes, data)
    asked = time.time()
    for t in tickers:
        if t in data:
            data[t]["ext"], data[t]["ext_asked"] = quotes.get(t), asked
    market_cache.save_snapshot({"updated": INDEX_CACHE.get("prices_update", 0), "data": {
        t: {**d, "last_date": d["last_date"].isoformat() if d.get("last_date") else None} for t, d in data.items()}})


def start_extended_refresh() -> None:
    """refresh_extended_prices en segundo plano, como mucho cada EXT_REFRESH_SECONDS (no retrasa la carga de precios)."""
    if time.time() - INDEX_CACHE.get("ext_update", 0) < EXT_REFRESH_SECONDS or not _ext_lock.acquire(blocking=False):
        return

    def run():
        try:
            refresh_extended_prices()
        except Exception as e:
            logging.warning("Mercado: fallo al pedir el pre/post-market: %s", e)
        finally:
            _ext_lock.release()
    threading.Thread(target=run, daemon=True, name="ext-refresh").start()


def next_premarket(session: datetime.date) -> datetime.datetime:
    """El inicio del pre-market (4:00 en Nueva York) del siguiente día laborable tras una sesión: ahí deja de valer su
    post-market."""
    day = session + datetime.timedelta(days=1)
    while day.weekday() >= 5:
        day += datetime.timedelta(days=1)
    return datetime.datetime.combine(day, datetime.time(4, 0), _NY)


def ext_live(ticker: str, now: Optional[datetime.datetime] = None) -> Optional[dict]:
    """El pre/post-market vigente de un valor de EE. UU., o None. Una sola regla para todas las pantallas:
    · «pre»: el de hoy (Nueva York), mientras su mercado no abre;
    · «post»: el de su última sesión, desde el cierre hasta el pre-market siguiente (también el fin de semana)."""
    now = now or datetime.datetime.now(_MADRID)
    d = INDEX_CACHE["data"].get(ticker) or {}
    ext, last = d.get("ext"), d.get("last_date")
    if not ext or not ext.get("pct") or not last:
        return None
    if ext["kind"] == "pre":
        ny_today = now.astimezone(_NY).date().isoformat()
        return ext if ext.get("date") == ny_today and last.isoformat() < ny_today else None
    return ext if ext.get("date") == last.isoformat() and now < next_premarket(last) else None


def ext_quote(ticker: str, now: Optional[datetime.datetime] = None) -> Optional[dict]:
    """El pre/post-market (ext_live) de un valor cuyo mercado aún no ha abierto hoy, o None: va junto a su última sesión
    (stale_pill)."""
    now = now or datetime.datetime.now(_MADRID)
    last = (INDEX_CACHE["data"].get(ticker) or {}).get("last_date")
    return ext_live(ticker, now) if last and last != now.astimezone(_MADRID).date() else None


def post_today(ticker: str, now: Optional[datetime.datetime] = None) -> Optional[dict]:
    """El post-market de la sesión de hoy (EE. UU., tras el cierre) de un valor que ya ha cotizado hoy, o None. En la
    Actividad del día va como dato secundario de la fila (icono y valor), sin cambiarla de lista ni de orden."""
    now = now or datetime.datetime.now(_MADRID)
    ext = ext_live(ticker, now)
    return ext if ext and ext["kind"] == "post" and ext.get("date") == now.astimezone(_MADRID).date().isoformat() else None


def lead_copy(m: dict) -> Optional[dict]:
    """La fila «de hoy» de un valor de EE. UU. que aún no ha abierto y tiene pre-market de EXT_BIG_PCT o más: enseña el
    último cierre (precio y sesión) y el pre-market va a la derecha, junto al icono (como el post-market); `pct` es el del
    pre-market, que decide el orden y la lista. Su otra fila, con la última sesión, solo sale con el ojo «sin abrir»."""
    ext = m.get("ext") or {}
    if not (m.get("not_open") and ext.get("kind") == "pre" and ext.get("price") and ext.get("pct")
            and abs(ext["pct"]) >= EXT_BIG_PCT):
        return None
    row = {k: v for k, v in m.items() if k != "total_change_eur"}   # el € del día de la cartera es solo de la sesión
    return {**row, "not_open": False, "lead": True, "pct": ext["pct"], "session_pct": m["pct"]}


def activity_key(m: dict, descending: bool = True) -> tuple:
    """Orden de «Actividad del día»: lo que ya ha abierto hoy, debajo el pre-market grande (lead_copy) y, en el modo «sin
    abrir», la última sesión de lo que aún no ha abierto; cada grupo, por su variación."""
    sign = -1 if descending else 1
    return (2 if m["not_open"] else (1 if m.get("lead") else 0), sign * m["pct"])


def activity_move(m: dict) -> float:
    """Lo que decide si va a Ganadores o a Perdedores: la variación de la fila (la de hoy, la del pre-market o la de su
    última sesión, según la fila)."""
    return m["pct"]


def ext_day(ticker: str, now: Optional[datetime.datetime] = None) -> Optional[dict]:
    """Lo que mueve el horario extendido la variación del día de una posición (Var. día € de Contable), o None. La misma
    ventana que las tablas (ext_live):
    · «pre»: su mercado aún no ha abierto hoy y hay pre-market (lo que llevas ganado antes de abrir);
    · «post»: post-market de su última sesión, que corrige la variación de esa sesión hasta el pre-market siguiente.
    {kind, chg (por acción, en su moneda), pct, price, time, today (la sesión corregida es la de hoy)}"""
    now = now or datetime.datetime.now(_MADRID)
    ext = ext_live(ticker, now)
    if not ext:
        return None
    last = INDEX_CACHE["data"][ticker]["last_date"]
    today = ext["kind"] == "post" and last == now.astimezone(_MADRID).date()
    if not today and abs(ext["pct"]) < EXT_MIN_PCT:
        return None   # solo ruido: la cifra sería lo que mueve el extendido; la sesión corregida de hoy sí se queda (lleva la sesión)
    return {**ext, "today": today}


MARKET_INDICES = {"^GSPC": "S&P 500", "^IXIC": "NASDAQ", "URTH": "MSCI World", "^IBEX": "IBEX 35", "^STOXX50E": "Eurostoxx 50", "BTC-USD": "Bitcoin"}


def price_symbols(asset_repo, portfolio_tickers: list) -> tuple:
    """Todo lo que la app cotiza (valores conocidos + cartera, índices y FX a EUR) y, aparte, los valores (para alertas)."""
    involved = list(set(asset_repo.get_all_tickers() + list(portfolio_tickers)))
    currencies = {asset_repo.get_asset_data(t).get("currency", "USD") for t in involved}
    return involved + list(MARKET_INDICES) + [f"{c}EUR=X" for c in currencies if c != "EUR"], involved


def refresh_prices_locked(symbols: list, alert_tickers: list) -> None:
    """Descarga ya (bloqueando), salvo que otra descarga esté en curso: para el actualizador programado."""
    if not _price_refresh_lock.acquire(blocking=False):
        return
    INDEX_CACHE["refreshing"] = True
    try:
        refresh_index_prices(symbols, alert_tickers)
    finally:
        INDEX_CACHE["refreshing"] = False
        _price_refresh_lock.release()


def start_price_refresh(symbols: list, alert_tickers: list) -> None:
    if not _price_refresh_lock.acquire(blocking=False):
        return
    INDEX_CACHE["refreshing"] = True

    def run():
        try:
            refresh_index_prices(symbols, alert_tickers)
        except Exception as e:
            logging.warning("Mercado: fallo al actualizar precios: %s", e)
        finally:
            INDEX_CACHE["refreshing"] = False
            _price_refresh_lock.release()
    threading.Thread(target=run, daemon=True, name="price-refresh").start()


def event_raw(ticker: str) -> dict:
    """Fechas de dividendo y resultados de yfinance, en la caché en disco (12 h): son lentas de pedir."""
    def download():
        stock = yf.Ticker(ticker)
        info, cal = stock.info or {}, stock.calendar
        to_iso = lambda v: (v.date() if hasattr(v, "date") else v).isoformat() if v else None
        out = {"ex_div": None, "div_amount": None, "pay_date": None, "earnings": None}
        dts = info.get("exDividendDate") or info.get("dividendExDate")
        if dts:
            out["ex_div"] = datetime.date.fromtimestamp(dts).isoformat()
            out["div_amount"] = info.get("lastDividendValue") or ((info.get("dividendRate") or 0) / 4.0)
            pay_ts = info.get("dividendDate") or info.get("dividendPaymentDate")
            if pay_ts:
                out["pay_date"] = datetime.date.fromtimestamp(pay_ts).isoformat()
            elif isinstance(cal, dict) and cal.get("Dividend Date"):
                out["pay_date"] = to_iso(cal.get("Dividend Date"))
            elif isinstance(cal, pd.DataFrame) and "Dividend Date" in cal.index:
                out["pay_date"] = to_iso(cal.loc["Dividend Date"].iloc[0])
        ed = None
        if isinstance(cal, dict):
            ed = cal.get("Earnings Date")
        elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
            ed = cal.loc["Earnings Date"].iloc[0]
        if isinstance(ed, list):
            ed = ed[0] if ed else None
        out["earnings"] = to_iso(ed)
        return out
    try:
        return market_cache.cached("event_raw", ticker, download)
    except Exception:
        return {}


def prices_banner_context() -> dict:
    """Variables de _prices_banner.html."""
    updated = INDEX_CACHE.get("prices_update", 0)
    return {"prices_updated": updated, "prices_refreshing": bool(INDEX_CACHE.get("refreshing")), "now_ts": time.time(),
            "prices_time": datetime.datetime.fromtimestamp(updated or time.time()).strftime("%H:%M")}


@router.get("/api/mercado/prices-status")
def prices_status():
    return {"updated": INDEX_CACHE.get("prices_update", 0), "refreshing": bool(INDEX_CACHE.get("refreshing"))}


@router.get("/api/portfolio/day")
def portfolio_day_api(portfolio_service: PortfolioService = Depends(get_portfolio_service),
                      asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository)):
    """La cifra del día de la cartera para la barra de arriba (todas las páginas). Precios en caché; si faltan, se piden
    en segundo plano y la siguiente consulta ya los tiene."""
    active = [i for i in portfolio_service.get_active_portfolio() if i.shares > 0]
    ensure_prices_cached([i.ticker for i in active], asset_repo)
    day = portfolio_day(active, asset_repo)
    return {**day, "updated": INDEX_CACHE.get("prices_update", 0)}


@router.get("/")
def home():
    # La portada es Mercado (índices, actividad del día, eventos)
    return RedirectResponse("/mercado")


def refresh_upcoming_events(db_session: Session, active_portfolio) -> None:
    """Próximos resultados y dividendos de la cartera, las favoritas y las de seguimiento → INDEX_CACHE["upcoming_events"]
    (lo usan el calendario y Mercado). Lento: refresca cada EVENT_TTL segundos."""
    now = time.time()
    if now - INDEX_CACHE["last_update"] <= EVENT_TTL:
        return
    try:
        _asset_meta = {
            a.ticker: {"is_fav": bool(a.is_favorite), "status": (a.data or {}).get("status")}
            for a in db_session.query(DBAsset).all()
        }
        event_items = []
        _ev_seen = set()
        for p in active_portfolio:
            event_items.append({"ticker": p.ticker, "shares": p.shares, "is_portfolio": True, "is_favorite": _asset_meta.get(p.ticker, {}).get("is_fav", False)})
            _ev_seen.add(p.ticker)
        for t, meta in _asset_meta.items():
            if t in _ev_seen:
                continue
            if meta.get("is_fav") or meta.get("status") == "ACCEPTED":
                event_items.append({"ticker": t, "shares": 0, "is_portfolio": False, "is_favorite": meta.get("is_fav", False)})
                _ev_seen.add(t)

        # Histórico de transacciones (BUY/SELL/SPLIT) de los tickers en cartera,
        # para saber cuántas acciones teníamos realmente en la fecha ex-dividendo
        # (no las que tenemos ahora, que pueden haber cambiado desde entonces).
        _portfolio_tickers = [p.ticker for p in active_portfolio]
        _tx_by_ticker = {}
        if _portfolio_tickers:
            _tx_rows = (
                db_session.query(DBTransaction)
                .filter(DBTransaction.ticker.in_(_portfolio_tickers))
                .all()
            )
            for tx in _tx_rows:
                try:
                    tx_date = datetime.datetime.strptime(tx.date[:10], "%Y-%m-%d").date()
                except Exception:
                    continue
                _tx_by_ticker.setdefault(tx.ticker, []).append((tx_date, tx.type, tx.shares))
            for t in _tx_by_ticker:
                _tx_by_ticker[t].sort(key=lambda x: x[0])

        def shares_as_of(ticker, as_of_date):
            total = 0.0
            for tx_date, tx_type, tx_shares in _tx_by_ticker.get(ticker, []):
                if tx_date > as_of_date:
                    break
                if tx_type == TransactionType.SPLIT:
                    if tx_shares > 0:
                        total *= tx_shares
                elif tx_type == TransactionType.BUY:
                    total += tx_shares
                elif tx_type == TransactionType.SELL:
                    total -= tx_shares
            return total

        def fetch_event(item):
            ticker = item["ticker"]
            evs = []
            try:
                raw = event_raw(ticker)
                today = datetime.date.today()
                as_date = lambda v: datetime.date.fromisoformat(v) if v else None
                d = as_date(raw.get("ex_div"))
                if d:
                    pay_date_obj = as_date(raw.get("pay_date"))
                    # "Próximo a cobrar": mientras el pago no se haya realizado, sigue siendo
                    # relevante aunque la fecha ex-dividendo ya haya pasado (fallback a ex-div
                    # si no conocemos la fecha de pago).
                    pending = (pay_date_obj >= today) if pay_date_obj else (d >= today)

                    # Acciones que teníamos en la fecha ex-dividendo (no las actuales):
                    # si compramos después del ex-div, ese dividendo concreto no nos corresponde.
                    shares_at_exdiv = shares_as_of(ticker, d) if item["is_portfolio"] else 0

                    if pending and (not item["is_portfolio"] or shares_at_exdiv > 0.0001):
                        evs.append({"ticker": ticker, "type": "Dividendo", "date": d, "pay_date": pay_date_obj, "amount": (raw.get("div_amount") or 0) * shares_at_exdiv, "is_portfolio": item["is_portfolio"], "is_favorite": item["is_favorite"]})

                ed = as_date(raw.get("earnings"))
                if ed and ed >= today:
                    evs.append({"ticker": ticker, "type": "Resultados", "date": ed, "is_portfolio": item["is_portfolio"], "is_favorite": item["is_favorite"]})
                return evs
            except Exception:
                return []

        print(f"[events] fetching for {len(event_items)} items: {[x['ticker'] for x in event_items]}")
        all_evs = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for res in ex.map(fetch_event, event_items): all_evs.extend(res)
        print(f"[events] found {len(all_evs)} raw events: {[(e['ticker'], e['type']) for e in all_evs]}")

        unique_evs = []
        seen = set()
        for e in all_evs:
            k = (e['ticker'], e['type'], e['date'])
            if k not in seen: unique_evs.append(e); seen.add(k)
        unique_evs.sort(key=lambda x: x["date"])
        INDEX_CACHE["upcoming_events"] = unique_evs
        INDEX_CACHE["last_update"] = now

    except Exception as e:
        print(f"Event fetch error: {e}")


@router.get("/mercado", response_class=HTMLResponse)
def index(
    request: Request,
    asset_repo: SqlAlchemyAssetRepository = Depends(get_asset_repository),
    portfolio_service: PortfolioService = Depends(get_portfolio_service),
    performance_service: PerformanceService = Depends(get_performance_service),
    watchlist_repo: SqlAlchemyWatchlistRepository = Depends(get_watchlist_repository),
    db_session: Session = Depends(get_db)
):
    settings = get_settings_from_db(db_session)
    active_portfolio = portfolio_service.get_active_portfolio()
    indices_to_fetch = MARKET_INDICES

    now = time.time()

    # Forzar refresco si los eventos cacheados son del formato antiguo (sin is_portfolio)
    cached_evs = INDEX_CACHE.get("upcoming_events", [])
    if cached_evs and "is_portfolio" not in cached_evs[0]:
        INDEX_CACHE["last_update"] = 0

    # ── PRECIOS: se muestra al instante lo último que hay y se actualiza en segundo plano ──
    symbols, all_involved = price_symbols(asset_repo, [p.ticker for p in active_portfolio])
    if not INDEX_CACHE["data"]:
        _load_price_snapshot()
    # los que Yahoo no devolvió en la última descarga no fuerzan otra (si no, se actualizaría en cada visita)
    missing = [t for t in symbols if t not in INDEX_CACHE["data"] and t not in INDEX_CACHE.get("unavailable", ())]
    age = now - INDEX_CACHE.get("prices_update", 0)
    if not INDEX_CACHE["data"] or len(missing) > len(symbols) / 2 or (is_reload_request(request) and age > 30):
        refresh_index_prices(symbols, all_involved)        # primera vez o F5: se espera (~6 s) y sale ya con los nuevos
    elif age > PRICE_TTL or missing:
        start_price_refresh(symbols, all_involved)         # precios viejos: se actualizan sin esperar (aviso para recargar)

    refresh_upcoming_events(db_session, active_portfolio)

    # 3. Portfolio Performance
    today = datetime.date.today()
    session_indices = ["^GSPC", "^IXIC", "^IBEX", "^STOXX50E", "URTH"]
    dates_found = [INDEX_CACHE["data"][idx]["last_date"] for idx in session_indices if idx in INDEX_CACHE["data"]]
    latest_market_date = max(dates_found) if dates_found else today

    is_weekday = today.weekday() < 5
    pday = portfolio_day(active_portfolio, asset_repo, today)
    market_indices = [{"name": "MI CARTERA", "price": pday["value"], "change": pday["eur"], "pct": pday["pct"], "is_portfolio": True, "ext": pday["ext"],
                       "invested": pday["invested"], "movers": pday["movers"]}]
    from app.application.services import cash_service
    try:
        cash = cash_service.status(db_session)
        cash = cash["balance"] if cash.get("configured") else None
    except Exception:
        cash = None
    for sym, name in indices_to_fetch.items():
        if sym in INDEX_CACHE["data"]:
            d = INDEX_CACHE["data"][sym]
            p_price = d["price"]
            p_prev = d["prev"]
            p_last_date = d.get("last_date")
            if is_weekday and p_last_date and p_last_date != today:
                p_prev = p_price
            change = p_price - p_prev
            pct = (change / p_prev) * 100 if p_prev > 0 else 0
            market_indices.append({"name": name, "price": p_price, "change": change, "pct": pct, "is_portfolio": False})

    # 4. Movers y mapa de calor
    all_daily_movers, fav_movers = [], []
    port_daily_movers, port_fav_movers, port_leads = [], [], []
    portfolio_tickers = {p.ticker for p in active_portfolio}
    portfolio_shares = {p.ticker: p.shares for p in active_portfolio}

    for t in all_involved:
        db_d = asset_repo.get_asset_data(t)
        asset_obj = db_session.query(DBAsset).filter(DBAsset.ticker == t).first()
        is_fav = asset_obj.is_favorite if asset_obj else False

        if t in INDEX_CACHE["data"]:
            d = INDEX_CACHE["data"][t]
            p_price = d["price"]
            p_prev = d["prev"]
            p_last_date = d.get("last_date")
            not_open = bool(is_weekday and p_last_date and p_last_date != today)
            # su mercado aún no ha abierto hoy: en «Actividad del día» sale su última sesión (atenuada, «ayer»); el mapa de
            # calor y las cifras del día siguen siendo solo de hoy (0)
            change = p_price - p_prev
            pct = ((p_price / p_prev) - 1) * 100 if p_prev > 0 else 0
            ext = ext_live(t)   # EE. UU.: su pre/post-market, como dato secundario

            mover_item = {
                "name": t, "company_name": db_d.get("company_name", "-"),
                "pct": pct, "price": p_price, "change_abs": change,
                "symbol": get_currency_symbol(db_d.get("currency", "USD"), t), "dec": price_decimals(db_d.get("currency")),
                "region": get_region_for_asset(t, db_d.get("country", "-")),
                "market": get_market_group(t, db_d.get("country", "-")), "not_open": not_open,
                "session": MARKET_SESSION[get_market_group(t, db_d.get("country", "-"))],
                "country": country_info(t, db_d.get("country", "-"))[0], "country_name": country_info(t, db_d.get("country", "-"))[1],
                "session_label": session_label(p_last_date, today) if not_open else None,
                "ext": ext,
                # para el filtro de «Actividad del día»: Tier 1 y Tier 2 aparte; el resto, su estado (Seguimiento = ACCEPTED)
                "status": "T1" if is_fav else ("T2" if str(db_d.get("watch_tier") or "") == "2" else (db_d.get("status") or "NONE"))
            }

            if db_session:
                asset_obj = db_session.query(DBAsset).filter(DBAsset.ticker == t).first()
                if asset_obj:
                    # Incluimos también si el activo es favorito
                    mover_item["is_favorite"] = asset_obj.is_favorite

            all_daily_movers.append(mover_item)
            
            if is_fav and pct != 0.0:
                fav_movers.append(mover_item)
                if t in portfolio_tickers:
                    port_fav_movers.append(mover_item)
            
            if t in portfolio_tickers:
                shares = portfolio_shares.get(t, 0)
                curr = db_d.get("currency", "USD")
                fx = INDEX_CACHE["data"].get(f"{curr}EUR=X", {}).get("price", 1.0) if curr != "EUR" else 1.0
                mover_item["total_change_eur"] = change * shares * fx
                port_daily_movers.append(mover_item)

            # pre-market grande: además, su fila «de hoy» (la de arriba, con la última sesión, es la del modo «sin abrir»)
            lead = lead_copy(mover_item)
            if lead:
                all_daily_movers.append(lead)
                if is_fav:
                    fav_movers.append(lead)
                if t in portfolio_tickers:
                    port_leads.append(lead)
            

    # Sort ALL valid daily movers by PCT Descending
    # primero lo de hoy y, debajo, lo de los mercados que aún no han abierto (su sesión anterior)
    # (los que ya tienen pre/post-market grande van a la lista según el signo de ese movimiento, no el de su última sesión)
    top_gainers = sorted([m for m in all_daily_movers if activity_move(m) >= 0], key=activity_key)
    top_losers = sorted([m for m in all_daily_movers if activity_move(m) < 0], key=lambda x: activity_key(x, descending=False))
    
    # Portfolio Specific Movers
    sorted_port_movers = sorted(port_daily_movers, key=activity_key)   # una fila por posición (recuento y ventana)
    port_movers = sorted(port_daily_movers + port_leads, key=activity_key)   # Mi Cartera de la Actividad del día
    
    fav_movers = sorted(fav_movers, key=lambda x: activity_key(x, descending=False))
    port_fav_movers = sorted(port_fav_movers, key=lambda x: activity_key(x, descending=False))

    # 5. Listas personalizadas para el Dashboard
    custom_lists_movers = []
    try:
        for clist in asset_repo.get_company_lists():
            clist_movers = []
            for asset in clist.assets:
                if asset.ticker in INDEX_CACHE["data"]:
                    d = INDEX_CACHE["data"][asset.ticker]
                    p_price = d["price"]
                    p_prev = d["prev"]
                    p_last_date = d.get("last_date")
                    not_open = bool(is_weekday and p_last_date and p_last_date != today)   # su sesión anterior, atenuada
                    change = p_price - p_prev
                    pct = ((p_price / p_prev) - 1) * 100 if p_prev > 0 else 0
                    ext = ext_live(asset.ticker)

                    db_d = asset_repo.get_asset_data(asset.ticker)
                    
                    mover_item = {
                        "name": asset.ticker,
                        "company_name": db_d.get("company_name", asset.company_name or "-"),
                        "pct": pct, "price": p_price, "change_abs": change,
                        "symbol": get_currency_symbol(db_d.get("currency", "USD"), asset.ticker),
                        "dec": price_decimals(db_d.get("currency")),
                        "region": get_region_for_asset(asset.ticker, db_d.get("country", "-")),
                        "market": get_market_group(asset.ticker, db_d.get("country", "-")), "not_open": not_open,
                        "session": MARKET_SESSION[get_market_group(asset.ticker, db_d.get("country", "-"))],
                        "country": country_info(asset.ticker, db_d.get("country", "-"))[0],
                        "country_name": country_info(asset.ticker, db_d.get("country", "-"))[1],
                        "session_label": session_label(p_last_date, today) if not_open else None,
                "ext": ext,
                        "status": db_d.get("status") or "NONE",
                        "is_favorite": asset.is_favorite
                    }
                    clist_movers.append(mover_item)
                    lead = lead_copy(mover_item)
                    if lead:
                        clist_movers.append(lead)
                    
            # Ordenar de menor a mayor pct (igual que favoritos)
            clist_movers = sorted(clist_movers, key=lambda x: activity_key(x, descending=False))
            
            custom_lists_movers.append({
                "id": clist.id,
                "name": clist.name,
                "movers": clist_movers
            })
    except Exception as e:
        logging.error(f"Error calculating custom lists movers: {e}")

    mira = mira_movers(all_daily_movers, asset_repo, portfolio_tickers)

    return templates.TemplateResponse("index.html", {
        "request": request,
        "top_gainers": top_gainers, "top_losers": top_losers, "fav_movers": fav_movers, "mira": mira,
        "custom_lists": custom_lists_movers,
        "port_all": sorted_port_movers, "port_movers": port_movers,
        "market_indices": market_indices,
        "latest_market_date": latest_market_date,   # «sesión» en la tarjeta Mi Cartera (antes salía vacío)
        "cash_balance": cash,   # liquidez del bróker, en la tarjeta Mi Cartera (None si no se lleva)
        "settings": settings,
        **prices_banner_context(),
    })

def mira_movers(movers, asset_repo, held: set = frozenset()) -> list:
    """Pestaña «Objetivo»: las que tienen «Mi precio» vigente (las mismas que el bloque de arriba de la Watchlist, también
    las de cartera para ampliar), de la más cercana a tu precio a la más lejana."""
    from app.interfaces.views.watchlist_views import my_price, NEAR_PCT
    rows = []
    for m in movers:
        mine = my_price(m["name"], asset_repo.get_asset_data(m["name"]), m["price"])
        if mine and not mine["expired"] and mine["drop"] is not None:
            drop = mine["drop"]
            rows.append({**m, "drop_pct": drop, "group": "zona" if drop <= 0 else ("cerca" if drop <= NEAR_PCT else "lejos"),
                         "mine_price": mine["price"], "held": m["name"] in held})
    return sorted(rows, key=lambda r: r["drop_pct"])


@router.get("/oportunidades")
def oportunidades_page():
    # Oportunidades se unificó con la Watchlist (valoración base, favoritas y añadidas a mano)
    return RedirectResponse("/watchlist")
