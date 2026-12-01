import concurrent.futures
import contextvars

from agents.utils import get_current_date, create_agent_and_task
from file_manager import load_prompts_config

GROWTH_PILLAR = 1                              # índice del Pilar 2: trayectoria (A) + pista (B), dos agentes
RUNWAY_TASK = "rules_pilar2_pista_task"


def run_rules_auditor(ticker: str, company_name: str = "", feedback: str = "", audit_context: str = "", rule_index: int = None,
                      pillar_metrics: str = "", task_name: str = None):
    target_name = f"{company_name} ({ticker})" if company_name and company_name != ticker else ticker
    format_args = {
        'current_date': get_current_date(),
        'target_name': target_name,
        'ticker': ticker,
        'audit_context': audit_context,
        'rule_index': rule_index,
        'pillar_metrics': pillar_metrics or "(Sin cuentas estructuradas: no hay métricas calculadas.)",
        'rules_pillar_method': load_prompts_config()['rules_pillar_method'],
    }
    task_name = task_name or (f"rules_pilar{rule_index + 1}_task" if rule_index is not None else "rules_auditor_task")
    return create_agent_and_task('rules_auditor', task_name, format_args, feedback)


def run_growth_pillar(ticker: str, company_name: str = "", feedback: str = "", audit_context: str = "",
                      pillar_metrics: str = "") -> tuple:
    """Pilar 2 con dos agentes en paralelo y sin verse: trayectoria (da la nota) y pista (solo pone tope).
    Devuelve (salida de la trayectoria, salida de la pista); los junta `analysis_api.combine_growth_pillar`.
    Cada hilo lleva una copia del contexto (contextvars) para que el consumo cuente en la tarea, como en la auditoría."""
    args = (ticker, company_name, feedback, audit_context, GROWTH_PILLAR, pillar_metrics)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        past = executor.submit(contextvars.copy_context().run, run_rules_auditor, *args)
        runway = executor.submit(contextvars.copy_context().run, run_rules_auditor, *args, RUNWAY_TASK)
        return str(past.result()), str(runway.result())
