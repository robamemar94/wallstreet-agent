"""
Las cuentas pegadas de fiscal.ai (Finanzas) a la estructura de la app, sin IA. Antes las leía Gemini Flash, que a veces se
comía un cero (MSFT: patrimonio de 2019 10.233 en vez de 102.330; 55 empresas con descuadres, 10/11/2026).

Entiende el texto tal cual se copia (cada valor en su línea, separados por líneas en blanco) y el TSV («Fila<TAB>v1…»).
- Cabeceras de bloque: «Income Statement<TAB>LTM<TAB>Dec '25…». Un bloque con otras columnas (el «Other» del flujo de
  caja de algunas empresas) se deja fuera, igual que las columnas de estimación («Dec '26 (E)»).
- Cada estado puede traer columnas distintas (el balance sin LTM…): se juntan por columna.
- Cifras en millones → absolutas; porcentajes → fracción; BPA y dividendo por acción, tal cual.
- Años: «Dec '25» → «2025» (como los demás ejercicios de diciembre guardados); los que no cierran en diciembre, «Jan '26».
- Una fila con una cifra de más o de menos (no se sabe qué año falta) se deja fuera y, al fusionar, se conserva la guardada.
`parse` devuelve None si el texto no se entiende: entonces la extracción sigue con Gemini (p. ej. solo imágenes).
`merge_paste` fusiona con lo guardado y repasa los errores conocidos de fiscal.ai (`known_errors`: deuda a largo
mayor que el pasivo a largo, aviso; EBITDA = EBIT, corregido); `checks`, los cuadres de los años pegados.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

SECTIONS = (("income", "income_statement"), ("balance", "balance_sheet"), ("cashflow", "cash_flow"))
STATEMENTS = tuple(s for _, s in SECTIONS)
COLUMN = re.compile(r"^(LTM|[A-Z][a-z]{2} '\d{2}(?: \(E\))?)$")
MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}
VALUE = re.compile(r"^(?:—|-|–|NM|n/a|\(?-?\$?(?:\d[\d,]*(?:\.\d+)?|\.\d+)[%x]?\)?)$")
EMPTY = ("—", "-", "–", "", "NM", "n/a")

# nombres de fiscal.ai: presentación nueva primero, la antigua después (y la de bancos y aseguradoras)
REVENUE = ("Total Revenues", "Revenue", "Revenues", "Total Revenues Before Provision for Credit Losses",
           "Total Revenues Before Provision for Credit Loss", "Total Revenue")
COST = ("Cost of Sales", "Cost of Goods Sold, Total")
GROSS = ("Gross Profit",)
NET_INCOME = ("Net Income Attributable to Common Shareholders", "Net Income to Common Incl Extra Items", "Net Income")
EPS = ("Diluted EPS", "EPS Diluted")
FCF = ("Free Cash Flow",)
CFO = ("Cash from Operating Activities", "Cash from Operations")
TOTAL_LE = ("Total Liabilities and Shareholders' Equity", "Total Liabilities And Equity")
PCT = re.compile(r"%|\bmargin\b|\btax rate\b", re.I)


def year_label(col: str) -> str:
    """«Dec '25» → «2025»; «Jan '26» y «LTM», tal cual."""
    return "20" + col[-2:] if col.startswith("Dec '") else col


def is_pct(name: str) -> bool:
    return bool(PCT.search(name))


def is_per_share(name: str) -> bool:
    n = name.lower()
    return "eps" in n or "per share" in n


def value(name: str, s: str) -> Optional[float]:
    """Una celda: «1,234.5» (millones), «12.3%», «(12.3)» negativo; lo que no sea un número, vacío."""
    s = s.replace(" ", "").strip()
    if s in EMPTY:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace("$", "").replace(",", "")
    pct = s.endswith("%") or is_pct(name)   # alguna fila de porcentaje llega sin «%»
    s = s.rstrip("%x")
    try:
        v = -float(s) if neg else float(s)
    except ValueError:
        return None
    if pct:
        return round(v / 100, 6)
    return v if is_per_share(name) else round(v * 1_000_000)


def _header(line: str) -> Optional[Tuple[str, List[str]]]:
    parts = [p.strip() for p in line.split("\t")]
    cols = [p for p in parts[1:] if p]
    if len(parts) > 1 and cols and all(COLUMN.match(c) for c in cols):
        return parts[0], cols
    if parts and COLUMN.match(parts[0]) and all(COLUMN.match(c) for c in parts if c):   # «LTM<TAB>Dec '25…» sin título
        return "", [p for p in parts if p]
    return None


class _Statement:
    """Lee un estado línea a línea."""

    def __init__(self, skipped: List[str]):
        self.cols: Optional[List[str]] = None
        self.rows: Dict[str, List[Optional[float]]] = {}
        self.skipped = skipped
        self.skip, self.name, self.vals = False, None, []

    def flush(self) -> None:
        name, vals = self.name, self.vals
        self.name, self.vals = None, []
        if name is None or self.skip:
            return
        if len(vals) != len(self.cols):
            self.skipped.append(name)
            return
        key = name if name not in self.rows else f"{name} (2)"   # dos filas con el mismo nombre: no se pierde ninguna
        self.rows[key] = [value(name, v) for v in vals]

    def line(self, line: str) -> None:
        head = _header(line)
        if head:
            self.flush()
            if self.cols is None:
                self.cols = head[1]
            self.skip = head[1] != self.cols
            return
        if self.cols is None:
            return
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) > 1:   # fila en TSV
            self.flush()
            self.name, self.vals = parts[0], list(parts[1:])
            self.flush()
        elif self.name is not None and VALUE.match(parts[0].replace(" ", "")):
            self.vals.append(parts[0])
        else:   # etiqueta
            self.flush()
            self.name = parts[0]


def parse_statement(text: str, skipped: Optional[List[str]] = None
                    ) -> Optional[Tuple[List[str], Dict[str, List[Optional[float]]]]]:
    """Un estado: (columnas tal cual, {fila: valores}). None si no hay cabecera. Una fila con más o menos valores que
    columnas (le falta una cifra en el pegado) se deja fuera y se apunta en `skipped`: no se sabe qué año falta."""
    st = _Statement(skipped if skipped is not None else [])
    for line in (text or "").splitlines():
        if line.strip():
            st.line(line)
    st.flush()
    return (st.cols, st.rows) if st.cols and st.rows else None


def pick(rows: Dict[str, Any], names) -> Optional[List[Optional[float]]]:
    return next((rows[n] for n in names if n in rows), None)


def _col_key(col: str) -> Tuple[int, int]:
    """Orden cronológico de las columnas, con el LTM al final."""
    if col == "LTM":
        return (9999, 99)
    return (2000 + int(col[-2:]), MONTHS.get(col[:3], 12))


def chart_metrics(struct: Dict[str, Any]) -> Dict[str, List[Optional[float]]]:
    inc, cf = struct.get("income_statement") or {}, struct.get("cash_flow") or {}
    n = len(struct.get("years") or [])
    return {k: list(v) if v else [None] * n for k, v in (
        ("revenue", pick(inc, REVENUE)), ("net_income", pick(inc, NET_INCOME)), ("eps", pick(inc, EPS)), ("fcf", pick(cf, FCF)))}


def parse(texts: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """{income, balance, cashflow} (texto de Finanzas) → full_audit_structure, o None si no se entiende.
    `skipped_rows`: [(estado, fila)] que se dejaron fuera (quien lo guarde lo saca con pop)."""
    parsed: Dict[str, Tuple[List[str], Dict[str, List[Optional[float]]]]] = {}
    skipped: List[Tuple[str, str]] = []
    for key, section in SECTIONS:
        text = texts.get(key) or ""
        if not text.strip():
            continue
        names: List[str] = []
        st = parse_statement(text, names)
        if st is None:
            return None
        parsed[section] = st
        skipped += [(section, n) for n in names]
    if "income_statement" not in parsed or not pick(parsed["income_statement"][1], REVENUE):
        return None
    cols = sorted({c for cs, _ in parsed.values() for c in cs if not c.endswith("(E)")}, key=_col_key)
    out: Dict[str, Any] = {}
    for section, (cs, rows) in parsed.items():
        idx = {c: i for i, c in enumerate(cs)}
        out[section] = {k: [v[idx[c]] if c in idx else None for c in cols] for k, v in rows.items()}
    out["years"] = [year_label(c) for c in cols]
    out["chart_metrics"] = chart_metrics(out)
    out["skipped_rows"] = skipped
    return out


def _realign(old: Dict[str, Any], row: List[Any], years: List[str]) -> List[Any]:
    """Una fila guardada, en los años de otra estructura (por año, aunque la etiqueta cambie)."""
    from app.application.services.financials_update_service import _year_of
    pos = {(_year_of(str(y)) if str(y).upper() != "LTM" else "LTM"): i for i, y in enumerate(old.get("years") or [])}
    out = []
    for y in years:
        i = pos.get(_year_of(y) if y.upper() != "LTM" else "LTM")
        out.append(row[i] if i is not None and i < len(row) else None)
    return out


def merge_paste(old: Optional[Dict[str, Any]], new: Dict[str, Any]) -> Dict[str, Any]:
    """Lo leído del pegado con lo guardado (`financials_update_service.merge`: lo nuevo manda, los años antiguos que no
    vienen se conservan) y además:
    - las etiquetas guardadas «Dec '25» pasan a «2025» (una extracción antigua las dejó así);
    - las filas que el pegado traía incompletas se quedan con lo guardado;
    - los porcentajes guardados como 37,9 (no 0,379) en los años antiguos que no trae el pegado, a fracción."""
    from app.application.services.financials_update_service import merge
    skipped = new.pop("skipped_rows", [])
    if old and old.get("years"):
        old = {**old, "years": [year_label(str(y)) for y in old["years"]]}
    out = merge(old, new)
    years = [str(y) for y in out["years"]]
    for sec, name in skipped:
        row = ((old or {}).get(sec) or {}).get(name)
        if row:
            out.setdefault(sec, {})[name] = _realign(old, row, years)
    pasted = set(new.get("years") or [])
    for sec in STATEMENTS:
        for k, vals in (out.get(sec) or {}).items():
            if is_pct(k):
                for i, v in enumerate(vals):
                    if years[i] not in pasted and isinstance(v, (int, float)) and abs(v) > 1.5:
                        vals[i] = round(v / 100, 6)
    out["fixes"] = known_errors(out)   # quien lo guarde lo saca con pop (va a los hechos de las cuentas)
    cm = chart_metrics(out)
    out["chart_metrics"] = {k: [a if a is not None else b for a, b in zip(cm[k], (out.get("chart_metrics") or {}).get(k) or [None] * len(years))]
                            for k in cm}
    return out


def known_errors(struct: Dict[str, Any]) -> List[str]:
    """Errores conocidos de fiscal.ai: corrige en el sitio lo que tiene una sola explicación y avisa de lo que no.
    Devuelve textos cortos para los hechos de las cuentas (`accounts_notes`, los leen los informes de la IA).
    - EBITDA igual al EBIT habiendo amortizaciones relevantes en el flujo de caja: se corrige (EBIT + amortizaciones).
    - Deuda a largo mayor que todo el pasivo a largo: solo aviso. La causa cambia (16/11/2026): LAGR-B.ST, deuda inflada
      (deuda neta/EBITDA 3,8x en vez de 1,5x); NEE, deuda fuera del pasivo total (el balance no cuadra); VACN.SW, un bono
      que vence en el año; ERF.PA, probablemente los híbridos. Se contrasta con la deuda neta que publica la empresa.
    El resultado no operativo que no cuadra con «antes de impuestos − EBIT» no se toca: fiscal.ai pone partidas entre
    medias en muchas empresas (DGE.L, OMAB) y no es un error."""
    inc, bs, cf = (struct.get(s) or {} for s in STATEMENTS)
    years = [str(y) for y in struct.get("years") or []]
    return _fix_ebitda(inc, cf, years) + _fix_eps(inc, years) + _warn_debt(bs, years)


# BPA y las acciones con las que se calcula (presentación nueva y antigua)
EPS_SHARES = (("Diluted EPS", "Diluted Weighted Average Shares Outstanding"),
              ("Basic EPS", "Basic Weighted Average Shares Outstanding"),
              ("EPS Diluted", "Weighted Avg. Shares Outstanding Dil"),
              ("EPS", "Weighted Avg. Shares Outstanding"))


def _fix_eps(inc: Dict[str, Any], years: List[str]) -> List[str]:
    """BPA de céntimos redondeado a 2 decimales (XRF.AX: 0,07 en vez de 0,0736): el CAGR del BPA sale mal. Se rehace con
    beneficio / acciones si redondea a lo mismo (así no se toca un BPA que de verdad es otro, por minoritarios o clases)."""
    ni, fixed = pick(inc, NET_INCOME), []
    for eps_name, sh_name in EPS_SHARES:
        eps, sh = inc.get(eps_name), inc.get(sh_name)
        if not (eps and sh and ni):
            continue
        n = 0
        for i in range(len(years)):
            e, s, b = _at(eps, i), _at(sh, i), _at(ni, i)
            if None in (e, s, b) or not s or abs(e) >= 1:
                continue
            calc = b / s
            if abs(calc - e) > 1e-4 and abs(calc - e) <= 0.0051 and round(e, 2) == e:
                eps[i] = round(calc, 4)
                n += 1
        if n:
            fixed.append(f"{eps_name} rehecho con beneficio / acciones en {n} años: fiscal.ai lo da redondeado a 2 decimales")
    return fixed


def _at(row: Optional[List[Any]], i: int) -> Any:
    return row[i] if row and i < len(row) else None


def _warn_debt(bs: Dict[str, Any], years: List[str]) -> List[str]:
    tot, debt = bs.get("Total Long-Term Liabilities"), bs.get("Long-Term Debt")
    bad = [(y, _at(debt, i), _at(tot, i)) for i, y in enumerate(years)
           if None not in (_at(tot, i), _at(debt, i)) and _at(debt, i) > _at(tot, i) * 1.01]
    if not bad:
        return []
    detail = ", ".join(f"{y} {d / 1e6:,.0f} frente a {t / 1e6:,.0f} M" for y, d, t in bad[:4])
    return [f"deuda a largo de fiscal.ai mayor que todo el pasivo a largo ({detail}): cifra dudosa, contrastar con la "
            f"deuda neta que publica la empresa antes de juzgar solvencia y ROIC"]


def _fix_ebitda(inc: Dict[str, Any], cf: Dict[str, Any], years: List[str]) -> List[str]:
    fixed = []
    ebitda, ebit, da = inc.get("EBITDA"), inc.get("Operating Profit"), cf.get("Depreciation & Amortization")
    for i, y in enumerate(years):
        e, o, a = _at(ebitda, i), _at(ebit, i), _at(da, i)
        if None not in (e, o, a) and o and abs(e - o) < 1e5 and abs(a) >= 0.01 * abs(o):
            ebitda[i] = o + abs(a)
            fixed.append(f"EBITDA {y} corregido: era igual al EBIT; + amortizaciones {abs(a) / 1e6:,.0f} M")
    return fixed


def checks(struct: Dict[str, Any], years: Optional[List[str]] = None) -> List[str]:
    """Cuadres básicos (bruto, activo = pasivo + patrimonio total, FCF) en los años dados (de serie, todos).
    Textos cortos de lo que no cuadra."""
    bad = []
    inc, bs, cf = (struct.get(s) or {} for s in STATEMENTS)
    cost = pick(inc, COST)
    tests = ((pick(inc, REVENUE), [abs(c) if c is not None else None for c in cost] if cost else None, -1, pick(inc, GROSS), "bruto"),
             (pick(bs, TOTAL_LE), [0] * len(struct.get("years") or []), 1, bs.get("Total Assets"), "activo"),
             (pick(cf, CFO), cf.get("Capital Expenditure"), 1, pick(cf, FCF), "FCF"))
    for a, b, sign, total, label in tests:
        if not (a and b and total):
            continue
        for i, y in enumerate(struct.get("years") or []):
            if (years is not None and y not in years) or None in (a[i], b[i], total[i]):
                continue
            if abs(a[i] + sign * b[i] - total[i]) > max(2e6, 0.005 * abs(total[i])):
                bad.append(f"{label} {y}")
    return bad
