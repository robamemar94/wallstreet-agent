"""Guarda las cuentas pegadas de fiscal.ai SIN Gemini (el botón de Finanzas las extrae con Gemini Flash y a veces falla).

    uv run python scripts/maintenance/importar_cuentas.py ltm TICKER                 # LTM guardado frente a Yahoo
    uv run python scripts/maintenance/importar_cuentas.py TICKER PEGADO.txt            # prueba en seco: qué cambiaría
    uv run python scripts/maintenance/importar_cuentas.py TICKER PEGADO.txt --save     # guarda
    ... [--ps-scale=AÑO:N]   # años que se conservan de lo guardado, a la base por acción nueva (p. ej. 2016:8)

PEGADO.txt: el texto pegado de fiscal.ai tal cual (Income, Balance y Cash Flow, con todos los años), o el mismo en
TSV (una fila por línea: «Etiqueta<TAB>LTM<TAB>Dec '25…»). Las cifras vienen en millones.

Qué hace: pasa el texto a la estructura de la app (cifras absolutas, años en orden ascendente), comprueba que cuadra,
la fusiona con lo guardado con `financials_update_service.merge` (lo nuevo manda; los años antiguos que no vienen se
conservan) y guarda `full_audit_structure`, `financials_hist_manual` y `manual_audit_raw` (el texto de Finanzas).

Antes de guardar, mirar siempre la prueba en seco:
- LTM: que cuadre con Yahoo (`ltm TICKER`); Hermès y otras europeas publican por semestres.
- fiscal.ai cambia a veces la presentación (Evolution: sin «Cost of Sales»; OMAB: por ADS en vez de por acción
  ordinaria, ×8, e impuestos vacíos). Si el año 2025 pegado no casa con el guardado, hay una ruptura: avisar al usuario.
  Con base por acción nueva, `--ps-scale` reescala los años antiguos que se conservan.
- Filas vacías o erróneas en el pegado (OMAB: impuestos «—», beneficio consolidado = antes de impuestos): corregir el
  texto con las cifras guardadas o derivadas de las buenas, y decirlo en el resumen.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # raíz del proyecto
ARGS = [os.path.abspath(a) if i == 2 and not a.startswith("-") and sys.argv[1] != "ltm" else a
        for i, a in enumerate(sys.argv)]
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

HEADERS = {"Income Statement": "income_statement", "Assets": "balance_sheet", "Liabilities": "balance_sheet",
           "Equity": "balance_sheet", "Operating Activities": "cash_flow", "Investing Activities": "cash_flow",
           "Financing Activities": "cash_flow", "Free Cash Flow": "cash_flow"}
RAWKEY = {"income_statement": "income", "balance_sheet": "balance", "cash_flow": "cashflow"}
STATEMENTS = ("income_statement", "balance_sheet", "cash_flow", "chart_metrics")


def col_year(c):
    c = c.strip()
    return "LTM" if c.upper() == "LTM" else "20" + c.split("'")[1]


def is_pct(name):
    return "%Chg" in name or "Margin" in name or "Rate" in name


def is_ps(name):
    return "EPS" in name


def is_value(tok):
    return tok in ("—", "-") or tok.replace(",", "").replace(".", "").replace("%", "").lstrip("-").isdigit()


def val(name, s):
    s = s.strip()
    if s in ("—", "-", ""):
        return None
    if s.endswith("%"):
        return round(float(s[:-1].replace(",", "")) / 100, 6)
    x = float(s.replace(",", ""))
    return x if is_ps(name) else int(round(x * 1e6))


def parse(text):
    """Texto pegado (valores en líneas sueltas) o TSV → ({sección: {fila: [valores…]}}, columnas, [(sección, cabecera, filas)])."""
    new = {"income_statement": {}, "balance_sheet": {}, "cash_flow": {}}
    groups, cols, sec, label, vals, ncols = [], None, None, None, [], 0

    def flush():
        nonlocal label, vals
        if label is not None:
            assert len(vals) == ncols, f"«{label}»: {len(vals)} valores y {ncols} columnas"
            new[sec][label] = [val(label, v) for v in vals]
            groups[-1][2].append(label)
        label, vals = None, []

    for line in (x.strip() for x in text.splitlines()):
        if not line:
            continue
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) > 1 and (parts[0] == "LTM" or (parts[0] in HEADERS and not is_value(parts[1]))):   # cabecera de bloque (con o sin LTM; «Free Cash Flow» es también una fila)
            flush()
            if parts[0] == "LTM":
                parts = ["Income Statement"] + parts
            sec = HEADERS[parts[0]]
            c = [col_year(x) for x in parts[1:]]
            assert cols is None or c == cols, f"las columnas cambian entre bloques: {cols} / {c}"
            cols, ncols = c, len(c)
            groups.append((sec, parts[0], []))
        elif len(parts) > 1:                                                       # fila en TSV
            flush()
            label, vals = parts[0], parts[1:]
            flush()
        elif is_value(line) and label is not None and len(vals) < ncols:           # valor suelto
            vals.append(line)
        else:                                                                      # etiqueta
            flush()
            label = line
    flush()
    return new, cols, groups


def ltm_check(ticker):
    import yfinance as yf
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    db = SessionLocal()
    s = SqlAlchemyAssetRepository(db).get_asset_data(ticker).get("full_audit_structure") or {}
    db.close()
    rev = (s.get("income_statement") or {}).get("Total Revenues") or []
    print(ticker, "años guardados:", s.get("years", [])[-3:], "| último ingresos guardado (M):", rev and rev[-1] and round(rev[-1] / 1e6))
    try:
        q = yf.Ticker(ticker).quarterly_income_stmt.loc["Total Revenue"].dropna().sort_index(ascending=False)
        for i in range(3):
            if len(q.iloc[i:i + 4]) == 4:
                print("  Yahoo, 4 trimestres hasta", q.index[i].date(), "→", round(q.iloc[i:i + 4].sum() / 1e6))
    except Exception as e:
        print("  Yahoo no da trimestres (publica por semestres o no hay datos):", str(e)[:60])


def main():
    if ARGS[1] == "ltm":
        return ltm_check(ARGS[2])
    ticker, path, save = ARGS[1], ARGS[2], "--save" in ARGS
    from app.application.services.financials_update_service import merge
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository

    new, cols, groups = parse(open(path, encoding="utf-8").read())
    order = sorted(range(len(cols)), key=lambda i: (cols[i] == "LTM", cols[i]))    # años ascendentes, LTM al final
    years = [cols[i] for i in order]
    for s in new:
        for k in new[s]:
            new[s][k] = [new[s][k][i] for i in order]
    inc, cf, bs = new["income_statement"], new["cash_flow"], new["balance_sheet"]
    new["years"] = years
    def first(d, *keys):   # fiscal.ai usa dos plantillas de etiquetas (la «Capital IQ»: Mader…)
        return next((d[k] for k in keys if k in d), None)
    new["chart_metrics"] = {"revenue": inc["Total Revenues"],
                            "net_income": first(inc, "Net Income Attributable to Common Shareholders", "Net Income to Common Incl Extra Items"),
                            "eps": first(inc, "Diluted EPS", "EPS Diluted"), "fcf": cf["Free Cash Flow"]}

    bad = []   # cuadres (tolerancia 2 M por redondeos)
    for i, y in enumerate(years):
        def g(d, k):
            return (d.get(k) or [None] * len(years))[i] or 0
        for k, d in {"bruto": g(inc, "Total Revenues") - g(inc, "Cost of Sales") - g(inc, "Gross Profit") if inc.get("Cost of Sales") else 0,
                     "activo=pasivo+PN": g(bs, "Total Assets") - g(bs, "Total Liabilities") - g(bs, "Total Shareholders' Equity"),
                     "activo=total pasivo+PN": g(bs, "Total Assets") - g(bs, "Total Liabilities and Shareholders' Equity"),
                     "pasivo": g(bs, "Total Current Liabilities") + g(bs, "Total Long-Term Liabilities") - g(bs, "Total Liabilities"),
                     "FCF": g(cf, "Cash from Operating Activities") + g(cf, "Capital Expenditure") - g(cf, "Free Cash Flow")}.items():
            if abs(d) > 2e6:
                bad.append((y, k, round(d / 1e6, 1)))
    print("Cuadres que fallan:", bad or "ninguno")

    db = SessionLocal()
    repo = SqlAlchemyAssetRepository(db)
    data = repo.get_asset_data(ticker)
    old = data.get("full_audit_structure")
    if old:
        # columnas mal nombradas de una extracción antigua («Dec '25» junto a «2025»): fuera; lo nuevo trae ese año
        keep = [i for i, y in enumerate(old["years"]) if str(y).isdigit() or str(y).upper() == "LTM"]
        if len(keep) < len(old["years"]):
            print("Quito columnas:", [y for i, y in enumerate(old["years"]) if i not in keep])
            old = {**old, "years": [old["years"][i] for i in keep],
                   **{s: {k: [v[i] for i in keep] for k, v in old[s].items()} for s in STATEMENTS if isinstance(old.get(s), dict)}}
    merged = merge(old, new)
    for arg in ARGS:
        if arg.startswith("--ps-scale="):   # AÑO:N → los años conservados de lo guardado, a la base por acción nueva
            ps_year, ps_n = arg.split("=")[1].split(":")
            if ps_year in merged["years"] and ps_year not in new["years"]:
                i, n, m = merged["years"].index(ps_year), float(ps_n), merged["income_statement"]
                for k in ("Basic EPS", "Diluted EPS"):
                    if m.get(k) and m[k][i] is not None:
                        m[k][i] = round(m[k][i] * n, 2)
                for k in ("Basic Weighted Average Shares Outstanding", "Diluted Weighted Average Shares Outstanding", "Shares Outstanding"):
                    if m.get(k) and m[k][i] is not None:
                        m[k][i] = int(round(m[k][i] / n))
                if merged["chart_metrics"].get("eps") and merged["chart_metrics"]["eps"][i] is not None:
                    merged["chart_metrics"]["eps"][i] = round(merged["chart_metrics"]["eps"][i] * n, 2)
                print(f"Reescalado {ps_year} ×{ps_n}: BPA diluido", m["Diluted EPS"][i])
    from app.application.services.fiscal_paste_service import known_errors
    fixes = known_errors(merged)   # errores conocidos de fiscal.ai (corrige o avisa)
    print("Errores conocidos de fiscal.ai:", fixes or "ninguno")
    print("años antes:", old and old["years"], "\naños después:", merged["years"])
    for k in ("revenue", "net_income", "eps", "fcf"):
        print(f"  {k}: antes {old and old['chart_metrics'][k][-3:]}  →  ahora {merged['chart_metrics'][k][-3:]}")
    for s in STATEMENTS[:3]:
        print(f"  {s}: {len((old or {}).get(s, {}))} → {len(merged[s])} filas; perdidas: {[k for k in (old or {}).get(s, {}) if k not in merged[s]]}")

    def fmt(name, v):   # el texto pegado rehecho, con todos los años, en el formato de fiscal.ai
        if v is None:
            return "—"
        if is_pct(name):
            return f"{v * 100:.1f}".rstrip("0").rstrip(".") + "%"
        if is_ps(name):
            return f"{v:.2f}"
        mm = v / 1e6
        return f"{mm:,.0f}" if abs(mm - round(mm)) < 1e-6 else f"{mm:,.1f}"

    ys = merged["years"]
    desc = (["LTM"] if "LTM" in ys else []) + [y for y in reversed(ys) if y != "LTM"]   # sin LTM (Halma): solo años
    labels = [y if y == "LTM" else f"Dec '{y[2:]}" for y in desc]
    raw = dict(data.get("manual_audit_raw") or {})
    for s, rk in RAWKEY.items():
        sec_groups = [g for g in groups if g[0] == s]
        listed = {n for g in sec_groups for n in g[2]}
        extra = [k for k in merged[s] if k not in listed]
        blocks = []
        for gi, (_, head, names) in enumerate(sec_groups):
            names = names + (extra if gi == len(sec_groups) - 1 else [])
            lines = [head + "\t" + "\t".join(labels)]
            lines += [n + "\n\n" + "\n\n".join(fmt(n, merged[s][n][ys.index(y)]) for y in desc) for n in names]
            blocks.append("\n\n".join(lines))
        raw[rk] = "\n\n\n".join(blocks)

    if save:
        repo.save_asset_data(ticker, "manual_audit_raw", raw)
        repo.save_asset_data(ticker, "full_audit_structure", merged)
        chart = dict(merged["chart_metrics"])
        chart["years"] = merged["years"]
        repo.save_asset_data(ticker, "financials_hist_manual", chart)
        if fixes:   # a los hechos de las cuentas (los leen los pilares)
            notes = (data.get("accounts_notes") or "").strip()
            line = "Al pegar: " + "; ".join(fixes) + "."
            repo.save_asset_data(ticker, "accounts_notes", f"{notes} {line}".strip())
        print("\nGUARDADO", ticker)
    else:
        print("\n(prueba en seco: añade --save para guardar)")
    db.close()


main()
