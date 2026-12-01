"""Repara las cuentas que extrajo Gemini releyendo, sin IA, el texto de fiscal.ai que guardó Finanzas (manual_audit_raw).

    uv run python scripts/maintenance/reparar_cuentas.py                 # en seco: qué cambiaría en cada empresa
    uv run python scripts/maintenance/reparar_cuentas.py MSFT NVDA       # solo esas
    uv run python scripts/maintenance/reparar_cuentas.py --save          # guarda

Para cada empresa con cuentas y texto pegado:
- lee el texto con `fiscal_paste_service.parse` y lo compara, celda a celda, con lo guardado en los años que trae;
- si difiere, lo fusiona con `fiscal_paste_service.merge_paste` (lo leído manda; los años antiguos que no trae el texto
  se conservan; las filas incompletas del pegado, también; etiquetas «Dec '25» → «2025»; porcentajes guardados como
  37,9 en esos años antiguos, a fracción);
- no toca las que no se entienden ni las de presentación distinta (filas con otros nombres y años antiguos que se
  partirían): esas, a pegar de nuevo;
- al final, los cuadres que siguen fallando (años antiguos que el texto no trae).
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from sqlalchemy.orm.attributes import flag_modified  # noqa: E402

from app.application.services import fiscal_paste_service as fp  # noqa: E402
from app.application.services.financials_update_service import _year_of  # noqa: E402
from app.infrastructure.db.database import SessionLocal  # noqa: E402
from app.infrastructure.db.models import DBAsset  # noqa: E402

SECTIONS = ("income_statement", "balance_sheet", "cash_flow")


def same(a, b) -> bool:
    if a in (None, 0) and b in (None, 0):
        return True
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):   # Gemini guardó a veces texto
        return False
    return abs(a - b) <= max(0.006 * max(abs(a), abs(b)), 0.6e6 if abs(b) > 100 else 0.006)


def diffs(old, new):
    """Celdas distintas en los años que trae el texto: [(sección, fila, año, guardado, leído)]."""
    oy = [str(y) for y in old.get("years") or []]
    by_year = {_year_of(y): y for y in oy if _year_of(y)}
    out, missing = [], 0
    for sec in SECTIONS:
        for k, vals in (new.get(sec) or {}).items():
            o = (old.get(sec) or {}).get(k)
            if o is None:
                missing += 1
                continue
            for j, y in enumerate(new["years"]):
                oyl = y if y in oy else by_year.get(_year_of(y))
                if oyl is None or oy.index(oyl) >= len(o):
                    continue
                a, b = o[oy.index(oyl)], vals[j]
                if not same(a, b):
                    out.append((sec, k, oyl, a, b))
    return out, missing


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    save = "--save" in sys.argv
    db = SessionLocal()
    q = db.query(DBAsset)
    if args:
        q = q.filter(DBAsset.ticker.in_(args))
    fixed, repaste, unreadable, ok = [], [], [], 0
    for a in q.all():
        data = a.data or {}
        old = data.get("full_audit_structure") or {}
        raw = data.get("manual_audit_raw") or {}
        if not old.get("years") or not isinstance(raw, dict) or not any(raw.get(k) for k in ("income", "balance", "cashflow")):
            continue
        new = fp.parse(raw)
        if not new:
            unreadable.append(a.ticker)
            continue
        skipped = [n for _, n in new.get("skipped_rows", [])]
        closed = [y for y in new["years"] if y.upper() != "LTM"]
        if len({_year_of(y) for y in closed}) < len(closed):   # cambio de cierre del ejercicio: dos columnas el mismo año
            repaste.append((a.ticker, f"dos columnas del mismo año (cambio de cierre): {closed[:3]}…"))
            continue
        d, missing = diffs(old, new)
        extra = [y for y in old["years"] if str(y).upper() != "LTM" and _year_of(str(y)) not in {_year_of(x) for x in new["years"]}]
        rows_new = sum(len(new.get(s) or {}) for s in SECTIONS)
        if extra and missing > 0.3 * rows_new:
            repaste.append((a.ticker, f"{missing} de {rows_new} filas con otro nombre; años antiguos {extra}"))
            continue
        pasted = list(new["years"])
        merged = fp.merge_paste(json.loads(json.dumps(old)), new)
        merged.pop("fixes", None)
        changed = [s for s in ("years",) + SECTIONS if json.dumps(merged.get(s)) != json.dumps(old.get(s))]
        if not changed:
            ok += 1
            continue
        left = fp.checks(merged, [y for y in merged["years"] if y not in pasted])
        fixed.append(a.ticker)
        print(f"\n{a.ticker}: {len(d)} celdas corregidas; cambia {', '.join(changed)}; años del texto {pasted[0]}…{pasted[-1]}")
        for sec, k, y, va, vb in d[:8]:
            print(f"   {y} · {k}: {va} → {vb}")
        if len(d) > 8:
            print(f"   … y {len(d) - 8} más")
        if left:
            print("   sigue sin cuadrar (años que el texto no trae):", ", ".join(left[:6]))
        if skipped:
            print("   filas del pegado sin todas las cifras (se conserva lo guardado):", ", ".join(skipped))
        if save:
            chart = dict(merged.get("chart_metrics") or {})
            chart["years"] = merged["years"]
            a.data = {**data, "full_audit_structure": merged, "financials_hist_manual": chart}
            flag_modified(a, "data")
            db.commit()
    print(f"\nCorregidas: {len(fixed)} · ya bien: {ok} · texto que no se entiende: {len(unreadable)} · a pegar de nuevo: {len(repaste)}")
    if unreadable:
        print("No se entiende el texto guardado:", ", ".join(unreadable))
    for t, why in repaste:
        print(f"Pegar de nuevo {t}: {why}")
    print("GUARDADO" if save else "(en seco: añade --save para guardar)")
    db.close()


if __name__ == "__main__":
    main()
