"""Lector sin IA de las cuentas pegadas de fiscal.ai (fiscal_paste_service)."""
from app.application.services import fiscal_paste_service as fp

# Como se copia de fiscal.ai: cada valor en su línea, separados por líneas en blanco
INCOME = """Income Statement\tLTM\tDec '25\tDec '24

Total Revenues

1,200.5

1,100

1,000


Total Revenues %Chg

9.1%

10%

—


Cost of Sales

400

380

350


Gross Profit

800.5

720

650


Operating Margin

40.9%

41.1%

40.5%


Net Income Attributable to Common Shareholders

300

280

250


Diluted EPS

3.00

2.80

2.50
"""
BALANCE = """Assets\tLTM\tDec '25\tDec '24
Total Assets\t2,000\t1,900\t1,800
Total Liabilities\t800\t760\t720
Total Shareholders' Equity\t1,200\t1,140\t1,080
"""
CASHFLOW = """Operating Activities\tLTM\tDec '25\tDec '24
Cash from Operating Activities\t500\t480\t450
Capital Expenditure\t-100\t-90\t-80
Free Cash Flow\t400\t390\t370
Other\tDec '25\tDec '24
Miscellaneous Cash Flow Adjustments\t0\t0
"""


def test_parse_pegado_y_tsv():
    s = fp.parse({"income": INCOME, "balance": BALANCE, "cashflow": CASHFLOW})
    assert s["years"] == ["2024", "2025", "LTM"]   # ascendente, «Dec '25» → «2025», LTM al final
    inc = s["income_statement"]
    assert inc["Total Revenues"] == [1_000_000_000, 1_100_000_000, 1_200_500_000]
    assert inc["Total Revenues %Chg"] == [None, 0.1, 0.091]   # porcentaje → fracción; «—» → vacío
    assert inc["Operating Margin"][0] == 0.405
    assert inc["Diluted EPS"] == [2.5, 2.8, 3.0]   # por acción, sin escalar
    assert s["balance_sheet"]["Total Assets"][-1] == 2_000_000_000
    assert "Miscellaneous Cash Flow Adjustments" not in s["cash_flow"]   # bloque con otras columnas: fuera
    assert s["chart_metrics"]["fcf"] == [370_000_000, 390_000_000, 400_000_000]
    assert s["chart_metrics"]["eps"] == [2.5, 2.8, 3.0]
    assert fp.checks(s) == []


def test_ejercicio_que_no_cierra_en_diciembre_y_presentacion_antigua():
    text = ("Income Statement\tLTM\tJan '26\tJan '25\n"
            "Total Revenues\t775.2\t729\t651\n"
            "Cost of Goods Sold, Total\t173.6\t167.1\t158.6\n"
            "Gross Profit\t601.6\t561.9\t492.4\n"
            "Net Income\t188\t163.8\t143.3\n"
            "EPS Diluted\t2.15\t1.87\t1.64\n")
    s = fp.parse({"income": text})
    assert s["years"] == ["Jan '25", "Jan '26", "LTM"]
    assert s["chart_metrics"]["net_income"][-1] == 188_000_000
    assert s["chart_metrics"]["eps"][-1] == 2.15
    assert s["chart_metrics"]["fcf"] == [None, None, None]


def test_estimaciones_fuera_y_estados_con_columnas_distintas():
    inc = ("Income Statement\tDec '26 (E)\tLTM\tDec '25\tDec '24\n"
           "Total Revenues\t1,300\t1,200\t1,100\t1,000\n")
    bal = "Assets\tDec '25\tDec '24\nTotal Assets\t1,900\t1,800\n"   # el balance sin LTM
    s = fp.parse({"income": inc, "balance": bal})
    assert s["years"] == ["2024", "2025", "LTM"]
    assert s["income_statement"]["Total Revenues"] == [1_000_000_000, 1_100_000_000, 1_200_000_000]
    assert s["balance_sheet"]["Total Assets"] == [1_800_000_000, 1_900_000_000, None]


def test_cero_perdido_se_ve_en_los_cuadres():
    s = fp.parse({"income": INCOME, "balance": BALANCE, "cashflow": CASHFLOW.replace("390", "39")})
    assert fp.checks(s) == ["FCF 2025"]
    assert fp.checks(s, ["LTM"]) == []   # solo los años pedidos


def test_texto_que_no_se_entiende_va_a_gemini():
    assert fp.parse({"income": "", "balance": "", "cashflow": ""}) is None
    assert fp.parse({"income": "Revenue 2025 1200"}) is None
    # una fila con menos valores que columnas: fuera (no se sabe qué año falta) y apuntada
    s = fp.parse({"income": INCOME.replace("Diluted EPS\n\n3.00\n\n", "Diluted EPS\n\n")})
    assert "Diluted EPS" not in s["income_statement"] and s["skipped_rows"] == [("income_statement", "Diluted EPS")]
    assert s["income_statement"]["Total Revenues"][-1] == 1_200_500_000


def test_fusion_conserva_fila_incompleta_etiquetas_y_porcentajes():
    old = {"years": ["Dec '23", "Dec '24", "Dec '25"],   # etiquetas de una extracción antigua
           "income_statement": {"Total Revenues": [900e6, 1000e6, 1100e6], "Diluted EPS": [2.2, 2.5, 2.8],
                                "Operating Margin": [39.0, 40.5, 41.1]},   # % sin pasar a fracción
           "chart_metrics": {"eps": [2.2, 2.5, 2.8]}}
    new = fp.parse({"income": INCOME.replace("Diluted EPS\n\n3.00\n\n", "Diluted EPS\n\n")})
    m = fp.merge_paste(old, new)
    assert m["years"] == ["2023", "2024", "2025", "LTM"]
    assert m["income_statement"]["Diluted EPS"] == [2.2, 2.5, 2.8, None]   # la fila incompleta: lo guardado
    assert m["chart_metrics"]["eps"][:3] == [2.2, 2.5, 2.8]
    assert m["income_statement"]["Operating Margin"] == [0.39, 0.405, 0.411, 0.409]   # solo el año viejo, a fracción
    assert "skipped_rows" not in m


def test_porcentaje_alto_pegado_no_se_toca():
    old = {"years": ["2024"], "income_statement": {"Total Revenues": [1e9], "Effective Tax Rate": [0.2]}}
    text = "Income Statement\tLTM\tDec '25\nTotal Revenues\t1,200\t1,100\nEffective Tax Rate\t224.5%\t30%\n"
    m = fp.merge_paste(old, fp.parse({"income": text}))
    assert m["income_statement"]["Effective Tax Rate"] == [0.2, 0.3, 2.245]


def test_celdas_raras_y_bancos():
    assert fp.value("Net Income", "(12.3)") == -12_300_000
    assert fp.value("Net Income", "$1.2") == 1_200_000
    assert fp.value("Net Income", "abc") is None
    bank = "Income Statement\tLTM\tDec '25\nTotal Revenues Before Provision for Credit Loss\t500\t480\n"
    assert fp.parse({"income": bank})["chart_metrics"]["revenue"] == [480_000_000, 500_000_000]


def test_activo_frente_al_total_de_pasivo_y_patrimonio():
    bal = ("Assets\tLTM\tDec '25\nTotal Assets\t2,000\t1,900\nTotal Liabilities\t800\t760\n"
           "Total Shareholders' Equity\t1,500\t1,140\nTotal Liabilities and Shareholders' Equity\t2,000\t1,900\n")
    s = fp.parse({"income": INCOME, "balance": bal})
    assert [c for c in fp.checks(s) if c.startswith("activo")] == []   # fiscal.ai descuadra sus subtotales: no avisa


def test_pct_sin_simbolo_y_nombres_que_no_son_porcentaje():
    assert fp.value("Effective Tax Rate", "32.7") == 0.327
    assert fp.value("Corporate Expenses", "12") == 12_000_000   # «rate» dentro de otra palabra no es porcentaje


def test_errores_conocidos_de_fiscal_ai():
    # LAGR-B.ST: deuda a largo mayor que todo el pasivo a largo (solo aviso: la causa cambia según la empresa);
    # EBITDA igual al EBIT con amortizaciones en la caja (se corrige)
    s = {"years": ["2025", "2026"],
         "income_statement": {"Operating Profit": [1439e6, 1694e6], "EBITDA": [1439e6, 2283e6]},
         "balance_sheet": {"Total Long-Term Liabilities": [4576e6, 5174e6], "Long-Term Debt": [6417e6, 2203e6]},
         "cash_flow": {"Depreciation & Amortization": [528e6, 589e6]}}
    notes = fp.known_errors(s)
    assert s["balance_sheet"]["Long-Term Debt"] == [6417e6, 2203e6]   # no se toca
    assert s["income_statement"]["EBITDA"] == [1967e6, 2283e6]
    assert notes[0].startswith("EBITDA 2025 corregido") and "2025 6,417 frente a 4,576" in notes[1]
    assert len(fp.known_errors(s)) == 1   # la segunda pasada solo repite el aviso de la deuda


def test_bpa_redondeado_se_rehace():
    # XRF.AX: fiscal.ai da 0,07 (2 decimales); el CAGR del BPA necesita 0,0736. Un BPA grande o que no cuadra, no se toca
    s = {"years": ["2025", "2026"],
         "income_statement": {"Net Income": [10.4e6, 10.5e6], "EPS Diluted": [0.07, 0.07],
                              "Weighted Avg. Shares Outstanding Dil": [140.1e6, 144.5e6]}}
    notes = fp.known_errors(s)
    assert s["income_statement"]["EPS Diluted"] == [0.0742, 0.0727] and "2 años" in notes[0]
    assert fp.known_errors(s) == []   # la segunda pasada ya no cambia nada
    t = {"years": ["2026"], "income_statement": {"Net Income": [10e6], "EPS Diluted": [0.05],
                                                  "Weighted Avg. Shares Outstanding Dil": [100e6]}}
    assert fp.known_errors(t) == [] and t["income_statement"]["EPS Diluted"] == [0.05]   # 0,10 calculado: otro BPA


def test_ebitda_con_amortizacion_minima_no_se_toca():
    s = {"years": ["2018"], "income_statement": {"Operating Profit": [50e6], "EBITDA": [50e6]},
         "cash_flow": {"Depreciation & Amortization": [0.3e6]}}
    assert fp.known_errors(s) == [] and s["income_statement"]["EBITDA"] == [50e6]
