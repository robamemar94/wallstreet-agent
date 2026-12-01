"""Informes de IA de la ficha hechos por Claude (Claude Code) en lugar de Gemini: no gasta saldo de la API.

Monta el prompt exacto que recibiría cada agente de Gemini (mismo contexto, metodología y formato de salida), sin
llamar a la IA, y guarda la respuesta de Claude igual que la app (texto, nota, pros, contras, descarte, fecha).

    uv run python scripts/maintenance/claude_reports.py prompt TICKER TIPO [SALIDA.md]   # el prompt (por agentes)
    uv run python scripts/maintenance/claude_reports.py save TICKER TIPO INFORME.md       # guarda la respuesta
    uv run python scripts/maintenance/claude_reports.py synth-prompt TICKER              # prompt de la síntesis de normas
    uv run python scripts/maintenance/claude_reports.py synth-save TICKER SINTESIS.json  # guarda la síntesis
    uv run python scripts/maintenance/claude_reports.py headline-dump TICKER [SALIDA.md [todos]]  # informes sin titular, con su texto
    uv run python scripts/maintenance/claude_reports.py headline-save TICKER TITULARES.json  # {"tipo": "titular", …}
    uv run python scripts/maintenance/claude_reports.py status TICKER                    # qué informes tiene
    uv run python scripts/maintenance/claude_reports.py cola [N]                         # siguientes por rehacer con Claude
    uv run python scripts/maintenance/claude_reports.py tool TICKER NOMBRE ['{"arg": 1}'] # herramienta de la app (Yahoo/TIR)

TIPO: audit, franchise, mgmt_alloc, rules_pilar1..5, thesis_destroyer, verdict (y el resto de la ficha).

Formato de INFORME.md (lo mismo que devuelve el agente de la app):
- empieza por el bloque <resumen>…</resumen> (nota sobre 10; en los pilares, sobre 2.0);
- audit: las cuatro partes con sus separadores ---AUDIT_INCOME---, ---AUDIT_BALANCE---, ---AUDIT_CASHFLOW---,
  ---AUDIT_SYNTHESIS--- (cada analista acaba con su propio resumen, como piden sus tareas); el <resumen> va en la síntesis;
- franchise y mgmt_alloc: un solo informe con el título del segundo agente y, tras él, la sección del primero;
- rules_pilar2: dos agentes independientes, cada uno con su prompt y su archivo: `prompt T rules_pilar2` (trayectoria,
  da la nota) y `prompt T rules_pilar2_pista` (pista: en <score> el tope), hechos por subagentes distintos para que la
  pista no vea la nota de la trayectoria. Se guardan juntos: `save T rules_pilar2 TRAYECTORIA.md PISTA.md`; la nota del
  pilar la calcula `save` (la de la trayectoria, como mucho el tope).
"""
import argparse
import json
import os
import sys
import uuid
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))   # raíz del proyecto
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()
os.environ.setdefault("CREWAI_TELEMETRY_OPT_OUT", "true")

CLAUDE_MODEL = "claude (Claude Code)"


# --- Capturar los prompts sin llamar a Gemini ------------------------------------------------------------------------
class _Out:
    def __init__(self, raw):
        self.raw = raw


class _FakeCrew:
    """Sustituye a crewai.Crew: apunta cada tarea (agente + descripción + salida esperada) y devuelve un hueco."""
    captured: list = []

    def __init__(self, agents=None, tasks=None, **_):
        self.tasks = tasks or []

    def kickoff(self, *_, **__):
        outs = []
        for t in self.tasks:
            _FakeCrew.captured.append(t)
            outs.append(_Out(f"<<AQUÍ VA TU PROPIA SALIDA COMO «{t.agent.role}» (paso {len(_FakeCrew.captured)})>>"))
        res = type("R", (), {})()
        res.tasks_output = outs
        res.__class__.__str__ = lambda self: outs[-1].raw
        return res


class _NoRepo:
    def __init__(self, *_a, **_k):
        pass

    def save_asset_data(self, *_a, **_k):
        pass


class _NoSession:
    def close(self):
        pass


class _NoTracker:
    def summary(self, *_a, **_k):
        return {}


def _asset(ticker):
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBAsset
    db = SessionLocal()
    try:
        a = db.query(DBAsset).filter(DBAsset.ticker == ticker).first()
        if not a:
            sys.exit(f"No existe {ticker} en la base de datos")
        return dict(a.data or {}), a.company_name or ticker
    finally:
        db.close()


def build_prompt(ticker: str, report_type: str) -> str:
    import agents.utils as au
    import agents.franchise_crew as fc
    import agents.management_crew as mc
    from app.interfaces.api import analysis_api as api

    au.Crew = fc.Crew = mc.Crew = _FakeCrew
    api.SqlAlchemyAssetRepository = _NoRepo
    api.SessionLocal = _NoSession
    api.update_task_db = lambda *a, **k: None
    _FakeCrew.captured = []

    part = None
    if report_type in ("rules_pilar2", "rules_pilar2_pista"):   # dos agentes: cada prompt lleva solo el suyo
        part, report_type = report_type == "rules_pilar2_pista", "rules_pilar2"
    data, company = _asset(ticker)
    if report_type == "verdict" and not data.get("thesis_destroyer"):
        sys.exit("Haz antes el abogado del diablo (thesis_destroyer): el veredicto lo usa")
    api._run_agent_task("claude", ticker, report_type, company, data, "", _NoTracker())
    if not _FakeCrew.captured:
        sys.exit(f"No se pudo montar el prompt de {report_type} (¿faltan datos?)")
    if part is not None:
        _FakeCrew.captured = [t for t in _FakeCrew.captured if ("SOLO la parte B" in t.description) == part]

    parts = [f"# Prompt de «{report_type}» para {company} ({ticker})",
             f"{len(_FakeCrew.captured)} agente(s), en este orden. Cada uno escribe su salida; "
             "donde un prompt diga «<<AQUÍ VA TU PROPIA SALIDA…>>», pon la que escribiste en ese paso.\n"
             "No hay herramientas de la app: para buscar en internet usa las tuyas (búsqueda web).\n"]
    for i, t in enumerate(_FakeCrew.captured, 1):
        a = t.agent
        parts.append(f"\n\n{'=' * 100}\n## PASO {i} — AGENTE: {a.role}\n{'=' * 100}\n"
                     f"### Objetivo\n{a.goal}\n\n### Contexto del agente\n{a.backstory}\n\n"
                     f"### TAREA\n{t.description}\n\n### SALIDA ESPERADA\n{t.expected_output}")
    return "\n".join(parts)


# --- Guardar la respuesta igual que la app --------------------------------------------------------------------------
def save(ticker: str, report_type: str, text: str, runway: str = "") -> dict:
    import markdown
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBTask
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.interfaces.api.analysis_api import combine_growth_pillar, pillar_score
    from utils.parsers import parse_headline, parse_summary, parse_sub_report

    db = SessionLocal()
    repo = SqlAlchemyAssetRepository(db)
    try:
        out = {}
        if report_type == "audit":
            if "---AUDIT_SYNTHESIS---" not in text:
                sys.exit("Al informe de auditoría le faltan los separadores ---AUDIT_…---")
            sections = {}
            for part in text.split("---AUDIT_"):
                if part.strip():
                    name, content = part.split("---\n", 1)
                    sections[name.strip().lower()] = content
            for sub in ("income", "balance", "cashflow"):
                sub_text = sections.get(sub, "")
                s, p, c = parse_sub_report(sub_text)
                for k, v in ((f"audit_{sub}", sub_text), (f"audit_{sub}_score", s), (f"audit_{sub}_pros", p),
                             (f"audit_{sub}_cons", c)):
                    repo.save_asset_data(ticker, k, v)
                out[sub] = s
            text = sections["synthesis"]

        if report_type == "rules_pilar2":
            if not runway.strip():
                sys.exit("El Pilar 2 se guarda con dos archivos: save TICKER rules_pilar2 TRAYECTORIA.md PISTA.md")
            main_text, score, pros, cons, rejection, situation, parts = combine_growth_pillar(text, runway)
            out["situacion"] = situation
        else:
            main_text, score, pros, cons, rejection = parse_summary(text)
        headline = parse_headline(text)
        if score == "N/A":
            sys.exit("No se encontró la nota en el <resumen>: revisa el formato")
        if report_type.startswith("rules_pilar"):
            score = pillar_score(score)
        if report_type == "rules_pilar2":
            repo.save_asset_data(ticker, "rules_pilar2_situation", out["situacion"])
            repo.save_asset_data(ticker, "rules_pilar2_parts", parts)
        repo.save_asset_data(ticker, report_type, main_text)
        repo.save_asset_data(ticker, f"{report_type}_score", score)
        repo.save_asset_data(ticker, f"{report_type}_pros", pros)
        repo.save_asset_data(ticker, f"{report_type}_cons", cons)
        repo.save_asset_data(ticker, f"{report_type}_headline", headline)
        data = repo.get_asset_data(ticker) or {}
        if rejection:
            repo.save_asset_data(ticker, f"{report_type}_rejection", rejection)
        elif data.get(f"{report_type}_rejection"):
            repo.save_asset_data(ticker, f"{report_type}_rejection", None)
        repo.save_asset_data(ticker, f"{report_type}_usage", {
            "label": f"{ticker}/{report_type}", "calls": 0, "models": [CLAUDE_MODEL], "input_tokens": 0,
            "cached_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "total_tokens": 0, "search_queries": 0,
            "search_queries_month": 0, "free_calls": 0, "free_search_queries": 0, "token_cost_usd": 0,
            "search_cost_usd": 0, "cost_usd": 0, "unpriced_models": []})

        html_result = markdown.markdown(main_text, extensions=["tables", "fenced_code"])
        if report_type == "rules_pilar2":   # trayectoria y pista en sub-pestañas, como en la app
            from app.application.services import growth_pillar_view
            html_result = growth_pillar_view.render_html(parts) or html_result
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.add(DBTask(task_id=f"{ticker}_{report_type}_claude_{uuid.uuid4().hex[:8]}", ticker=ticker,
                      report_type=report_type, status="success", is_legacy=False, created_at=now, updated_at=now,
                      result_html=html_result))
        db.commit()
        return {"score": score, "pros": len(pros), "cons": len(cons), "rejection": rejection, **out}
    finally:
        db.close()


def synth_prompt(ticker: str) -> str:
    from app.application.services import rules_synthesis_service as rs
    data, company = _asset(ticker)
    items = rs.pillars(data)
    if len(items) < len(rs.PILLARS):
        sys.exit("Faltan pilares por hacer")
    return rs.build_prompt(company, items)


def synth_save(ticker: str, raw: str) -> dict:
    from app.application.services import rules_synthesis_service as rs
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    data, _ = _asset(ticker)
    items = rs.pillars(data)
    out = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    weakest = min(items, key=lambda p: p["score"] if p["score"] is not None else 99)
    syn = {"headline": (out.get("headline") or "").strip(),
           "strengths": [s for s in out.get("strengths") or [] if s][:3],
           "risks": [s for s in out.get("risks") or [] if s][:3],
           "total": round(sum(p["score"] or 0 for p in items), 2),
           "weakest": {"n": weakest["n"], "score": weakest["score"]},
           "signature": rs.signature(items), "created_at": datetime.now().isoformat(timespec="seconds")}
    db = SessionLocal()
    try:
        SqlAlchemyAssetRepository(db).save_asset_data(ticker, rs.KEY, syn)
    finally:
        db.close()
    return syn


# Herramientas de la app que no usan IA ni Serper (Yahoo y cálculo): las que piden los prompts de valoración y veredicto.
# Las de búsqueda no: Claude busca con las suyas.
TOOLS = ("get_analyst_estimates", "get_yfinance_metrics", "get_yfinance_financials", "calculate_irr_scenarios",
         "get_company_events")


def run_tool(name: str, args: dict) -> str:
    from tools import search_tool
    if name not in TOOLS:
        sys.exit(f"Herramienta no permitida: {name} (permitidas: {', '.join(TOOLS)})")
    return getattr(search_tool, name).run(**args)


def status(ticker: str) -> dict:
    data, _ = _asset(ticker)
    keys = ["audit", "franchise", "mgmt_alloc", "thesis_destroyer", "verdict",
            *[f"rules_pilar{i}" for i in range(1, 6)]]
    st = {k: data.get(f"{k}_score") if data.get(k) else None for k in keys}
    st["rules_synthesis"] = bool(data.get("rules_synthesis"))
    return st


# Los que llevan titular: auditoría, foso, dirección, abogado del diablo y veredicto. Las Normas no.
HEADLINE_KEYS = ["audit", "franchise", "mgmt_alloc", "thesis_destroyer", "verdict"]


HEADLINE_RULES = (
    "INSTRUCCIONES: para cada informe de abajo («## TIPO: <tipo> (nota X)») escribe un titular en español, 1 o 2 frases y "
    "máximo 40 palabras.\n"
    "- Empieza por el juicio (qué concluye el informe: p. ej. foso estrecho o ancho, dirección buena o dudosa, resiste o no "
    "resiste) y sigue con la cifra que lo sostiene.\n"
    "- Veredicto: di también qué hacer (seguir con la valoración, esperar un precio o descartar) y qué vigilar.\n"
    "- Cifras con su unidad y su periodo (LTM, 2025…); nada de rangos sueltos sin explicar.\n"
    "- Solo lo que dice ese informe: no inventes cifras ni uses conocimiento externo. Sin emojis, sin markdown, sin "
    "repetir la nota. Tono sobrio.\n"
    "- Salida: JSON {\"<tipo>\": \"<titular>\", …} con los tipos tal cual aparecen.")


def headline_dump(ticker: str, todos: bool = False) -> str:
    """Los informes ya hechos que aún no tienen titular, con su texto: para que Claude escriba solo el titular."""
    data, company = _asset(ticker)
    out = [f"# Informes de {company} ({ticker}) sin titular\n\n{HEADLINE_RULES}"]
    for k in HEADLINE_KEYS:
        if data.get(k) and (todos or not data.get(f"{k}_headline")):
            out.append(f"\n\n{'=' * 80}\n## TIPO: {k} (nota {data.get(f'{k}_score')})\n{'=' * 80}\n{data[k]}")
    return "\n".join(out) if len(out) > 1 else ""


def headline_save(ticker: str, raw: str) -> list:
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    heads = json.loads(raw)
    db = SessionLocal()
    try:
        repo = SqlAlchemyAssetRepository(db)
        for k, v in heads.items():
            if k not in HEADLINE_KEYS or not str(v).strip():
                sys.exit(f"Tipo o titular no válido: {k}")
            repo.save_asset_data(ticker, f"{k}_headline", " ".join(str(v).split()))
    finally:
        db.close()
    return sorted(heads)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["prompt", "save", "synth-prompt", "synth-save", "status", "tool", "cola", "headline-dump", "headline-save"])
    ap.add_argument("ticker", nargs="?", default="")
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    t = a.ticker.upper()
    if a.cmd == "cola":   # cola [N]: las siguientes por rehacer con Claude (C = Claude, G = Gemini, – = sin hacer)
        from app.application.services import ai_review_service
        from app.infrastructure.db.database import SessionLocal
        db = SessionLocal()
        try:
            rows = ai_review_service.queue(db)
        finally:
            db.close()
        n = int(a.ticker) if a.ticker.isdigit() else 10
        print(f"Quedan {len(rows)} por rehacer. Siguientes {min(n, len(rows))}:")
        for r in rows[:n]:
            print(f"{r['tier']:8} {r['ticker']:12} estudio {r['study']}  normas {r['rules']}  "
                  f"{r['done']}/10  último análisis {r['date'] or '—'}  {r['name']}")
        return
    if a.cmd == "prompt":
        text = build_prompt(t, a.args[0])
        if len(a.args) > 1:
            with open(a.args[1], "w", encoding="utf-8") as f:
                f.write(text)
            print(f"Prompt en {a.args[1]} ({len(text):,} caracteres)")
        else:
            print(text)
    elif a.cmd == "save":
        with open(a.args[1], encoding="utf-8") as f:
            text = f.read()
        runway = ""
        if len(a.args) > 2:   # rules_pilar2: trayectoria y pista
            with open(a.args[2], encoding="utf-8") as f:
                runway = f.read()
        print(json.dumps(save(t, a.args[0], text, runway), ensure_ascii=False))
    elif a.cmd == "headline-dump":
        text = headline_dump(t, "todos" in a.args[1:])
        if a.args:
            with open(a.args[0], "w", encoding="utf-8") as f:
                f.write(text)
            print(f"{len(text):,} caracteres (~{len(text) // 3:,} tokens) en {a.args[0]}" if text else "Nada pendiente")
        else:
            print(text or "Nada pendiente")
    elif a.cmd == "headline-save":
        with open(a.args[0], encoding="utf-8") as f:
            print(json.dumps(headline_save(t, f.read()), ensure_ascii=False))
    elif a.cmd == "tool":
        # tool TICKER NOMBRE ['{"arg": valor}']: el ticker entra solo en los argumentos
        print(run_tool(a.args[0], {"ticker": t, **(json.loads(a.args[1]) if len(a.args) > 1 else {})}))
    elif a.cmd == "synth-prompt":
        print(synth_prompt(t))
    elif a.cmd == "synth-save":
        with open(a.args[0], encoding="utf-8") as f:
            print(json.dumps(synth_save(t, f.read()), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(status(t), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
