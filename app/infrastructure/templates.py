import re
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="templates")


def clean_ticker(ticker: str) -> str:
    if not ticker or not isinstance(ticker, str):
        return ticker
    if "." in ticker:
        # Remove the last part after the dot (exchange suffix)
        return ticker.rsplit(".", 1)[0]
    return ticker


def format_euro(value, decimals=2):
    if value is None:
        return "-"
    try:
        s = f"{value:,.{decimals}f}"
        return s.replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(value)


def num(value, decimals=2, sign=False):
    """Número en formato español (1.234,56); sign=True antepone «+» a los positivos. Sin dato: «–»."""
    from utils.number_format import es
    return es(value, decimals, sign)


templates.env.globals["format_euro"] = format_euro
templates.env.globals["num"] = num
templates.env.globals["clean_ticker"] = clean_ticker


def logo_claro(ticker) -> bool:
    """Logo blanco sobre transparente (p. ej. Uber): necesita fondo oscuro."""
    from app.application.services import logo_service
    return bool(ticker) and logo_service.is_light(ticker)


templates.env.globals["logo_claro"] = logo_claro
templates.env.tests["logo_claro"] = logo_claro

_LEGAL_SUFFIX = re.compile(
    r"[\s,]+(?:inc|incorporated|corp|corporation|co|company|limited|ltd|llc|plc|sa|s\.?\s*a|ag|n\.?\s*v|nv|s\.?\s*e|se|ab|as|a/s|asa|"
    r"oyj|s\.?\s*p\.?\s*a|gmbh|kgaa|aktiengesellschaft|s\.?\s*a\.?\s*b\.?\s*de\s*c\.?\s*v|\(publ\.?\)|"
    r"holdings?|soci[eé]t[eé]\s.+)\.?$", re.I)

# Excepciones de la Actividad del día, por ticker, para nombres que aun sin forma jurídica siguen largos (vacío: bastan las reglas)
NOMBRES_CORTOS: dict[str, str] = {}


def short_name(name: str, ticker: str = "") -> str:
    """Nombre de empresa para la Actividad del día: el de `NOMBRES_CORTOS` si el ticker está, y si no, el suyo sin el «The»
    inicial ni la forma jurídica del final («Mader Group Limited» → «Mader Group»)."""
    if ticker in NOMBRES_CORTOS:
        return NOMBRES_CORTOS[ticker]
    if not name or not isinstance(name, str):
        return name
    out = name.strip()
    if out[:4].lower() == "the " and len(out) > 4:
        out = out[4:]
    while True:
        cut = re.sub(r"(?:[\s,&]+|\s+and)$", "", _LEGAL_SUFFIX.sub("", out), flags=re.I)   # y lo que queda colgando («AG & Co. KGaA» → «AG &»; «Eli Lilly and Company» → «Eli Lilly and»)
        if cut == out or not cut:
            return out
        out = cut


templates.env.globals["short_name"] = short_name


def session_label(last_date) -> str:
    """Nombre corto de la última sesión de un mercado que aún no ha abierto hoy («ayer», «vie», «10/10»)."""
    import datetime
    from app.interfaces.views.market_views import session_label as label
    if isinstance(last_date, str):
        try:
            last_date = datetime.date.fromisoformat(last_date[:10])
        except ValueError:
            return ""
    if isinstance(last_date, datetime.datetime):
        last_date = last_date.date()
    return label(last_date, datetime.date.today()) if last_date else ""


templates.env.globals["session_label"] = session_label


def fecha_es(d) -> str:
    """'2026-10-23…' → '23/10/26' (vacío si no hay fecha)."""
    d = str(d or "")
    return f"{d[8:10]}/{d[5:7]}/{d[2:4]}" if len(d) >= 10 and d[4] == "-" else d


def hoy_iso() -> str:
    import datetime
    return datetime.date.today().isoformat()


templates.env.filters["fecha"] = fecha_es
templates.env.globals["hoy_iso"] = hoy_iso

from utils.parsers import SITUATION_LABELS  # noqa: E402

templates.env.globals["situation_labels"] = SITUATION_LABELS   # situación especial del Pilar 2 (ficha)


def ext_quote(ticker):
    """Pre-market / post-market de un valor de EE. UU. que aún no ha abierto hoy (o None): para stale_pill(ext=…)."""
    from app.interfaces.views.market_views import ext_quote as quote
    return quote(ticker)


templates.env.globals["ext_quote"] = ext_quote
EXT_BIG_PCT = 1.0
templates.env.globals["EXT_BIG_PCT"] = EXT_BIG_PCT
EXT_MIN_PCT, EXT_STRONG_PCT = 1.0, 3.0   # pre/post-market en las tablas: sale desde ±1 %; en gris y, desde ±3 %, en color y negrita
templates.env.globals["EXT_MIN_PCT"] = EXT_MIN_PCT
templates.env.globals["EXT_STRONG_PCT"] = EXT_STRONG_PCT
EXT_POST_NOTABLE_PCT = 2.5   # Actividad del día: el post-market de hoy enseña su % (no solo el icono) desde ±2,5 %
templates.env.globals["EXT_POST_NOTABLE_PCT"] = EXT_POST_NOTABLE_PCT


def ext_col(ticker):
    """El pre/post-market de la columna «Pre/Post» de las tablas (ext_live desde ±EXT_MIN_PCT), o None. Uno u otro según la
    hora: el pre-market hasta que abre, el post-market desde el cierre hasta el pre-market siguiente (también el de hoy)."""
    from app.interfaces.views.market_views import ext_live
    e = ext_live(ticker)
    return e if e and e.get("pct") and abs(e["pct"]) >= EXT_MIN_PCT else None


templates.env.globals["ext_col"] = ext_col


def _zone_cuts():
    from app.application.services import base_valuation_service as bv
    return {"ganga": bv.TARGET_RETURN_PCT, "barata": bv.BARATA_PCT, "justo": bv.JUSTO_PCT}


# cortes de las zonas de la valoración base (ganga/barata/justo/cara) para colorear el CAGR
templates.env.globals["ZONE"] = _zone_cuts()


def _portfolio_roles():
    from app.application.services.portfolio_roles_service import load_roles
    return load_roles()


# roles de cartera (CORE, GROWTH…) para los selectores y etiquetas de rol: portfolio_roles()
templates.env.globals["portfolio_roles"] = _portfolio_roles


# País (como lo da yfinance, en inglés) → código ISO de 2 letras y nombre en español, para las columnas estrechas
COUNTRIES = {
    "United States": ("US", "Estados Unidos"), "Sweden": ("SE", "Suecia"), "France": ("FR", "Francia"),
    "United Kingdom": ("GB", "Reino Unido"), "Canada": ("CA", "Canadá"), "Switzerland": ("CH", "Suiza"),
    "Spain": ("ES", "España"), "Germany": ("DE", "Alemania"), "Australia": ("AU", "Australia"),
    "Netherlands": ("NL", "Países Bajos"), "Italy": ("IT", "Italia"), "Mexico": ("MX", "México"), "Japan": ("JP", "Japón"),
    "Poland": ("PL", "Polonia"), "Norway": ("NO", "Noruega"), "Uruguay": ("UY", "Uruguay"), "Taiwan": ("TW", "Taiwán"),
    "Singapore": ("SG", "Singapur"), "New Zealand": ("NZ", "Nueva Zelanda"), "Luxembourg": ("LU", "Luxemburgo"),
    "Ireland": ("IE", "Irlanda"), "Greece": ("GR", "Grecia"), "Finland": ("FI", "Finlandia"), "Denmark": ("DK", "Dinamarca"),
    "Cyprus": ("CY", "Chipre"), "China": ("CN", "China"), "Belgium": ("BE", "Bélgica"), "Austria": ("AT", "Austria"),
    "Portugal": ("PT", "Portugal"), "Israel": ("IL", "Israel"), "Brazil": ("BR", "Brasil"), "India": ("IN", "India"),
    "South Korea": ("KR", "Corea del Sur"), "Hong Kong": ("HK", "Hong Kong"), "Bermuda": ("BM", "Bermudas"),
    "Cayman Islands": ("KY", "Islas Caimán"), "Jersey": ("JE", "Jersey"), "Argentina": ("AR", "Argentina"),
    "Chile": ("CL", "Chile"), "Colombia": ("CO", "Colombia"), "Peru": ("PE", "Perú"), "South Africa": ("ZA", "Sudáfrica"),
}


def country_iso(name):
    """(código, nombre en español) de un país; si no está en la lista, las 2 primeras letras y el nombre tal cual."""
    if not name or name == "-":
        return ("–", "Sin país")
    return COUNTRIES.get(name, (name[:2].upper(), name))


templates.env.globals["country_iso"] = country_iso


def _ready_to_accept_count():
    from app.application.services.tier_service import ready_to_accept_count
    from app.infrastructure.db.database import SessionLocal
    db = SessionLocal()
    try:
        return ready_to_accept_count(db)
    except Exception:
        return 0
    finally:
        db.close()


# empresas analizadas sin aceptar ni nivel: el número de «BBDD» en el menú
templates.env.globals["ready_to_accept_count"] = _ready_to_accept_count
templates.env.filters["clean_ticker"] = clean_ticker
