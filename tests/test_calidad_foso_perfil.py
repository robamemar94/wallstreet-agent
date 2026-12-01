"""Tarjeta de Calidad de la ficha: el foso (tipo y tendencia) del informe de franquicia y el perfil del veredicto."""
from app.interfaces.views.ticker_views import investment_profile, moat_summary


def _fr(rating, trend=None):
    return {"franchise": "## ⭐ PUNTUACIÓN DE FRANQUICIA: 7.5 / 10\n**Moat Rating:** " + rating + "\n"
            + (f"**Tendencia del foso:** {trend}\n" if trend else "") + "**Justificación:** x"}


def test_foso_con_tendencia_dicha():
    m = moat_summary(_fr("Wide Moat", "Ensanchándose — márgenes al alza"))
    assert m["kind"] == "ancho" and m["trend"] == "ensanchándose"
    assert m["why"] == "márgenes al alza"


def test_foso_estrecho_saca_la_tendencia_del_propio_rating():
    assert moat_summary(_fr("Narrow Moat Stable"))["trend"] == "estable"
    assert moat_summary(_fr("Narrow Moat Eroding"))["trend"] == "erosionándose"
    assert moat_summary(_fr("Narrow Moat en Deterioro"))["trend"] == "erosionándose"


def test_foso_ancho_sin_tendencia_no_se_inventa():
    m = moat_summary(_fr("Wide Moat Sólido"))
    assert m == {"kind": "ancho", "trend": None, "why": None}


def test_foso_sin_informe_o_sin_rating():
    assert moat_summary({}) is None
    assert moat_summary({"franchise": "texto sin cierre"}) is None


def test_la_tendencia_dicha_manda_sobre_el_rating():
    assert moat_summary(_fr("Wide Moat (en proceso de erosión)", "Estable — sin cambios"))["trend"] == "estable"


def _vd(arq, why):
    return f"- **Arquetipo de Inversión:** {arq}\n- **Justificación del Arquetipo:** {why}\n"


def test_perfiles_en_cuatro_ideas():
    assert investment_profile(_vd("💎 COMPOUNDER CLÁSICO", "x"))["name"] == "Compounder"
    assert investment_profile(_vd("🧠 COMPOUNDER \"OUTSIDER\"", "x"))["name"] == "Compounder"
    assert investment_profile(_vd("👑 MONOPOLIO INEXPUGNABLE", "x"))["name"] == "Compounder"
    assert investment_profile(_vd("🐄 VACA LECHERA", "madura y estable"))["name"] == "Madura"
    assert investment_profile(_vd("🏰 CASTILLO DORMIDO", "x"))["name"] == "Madura"
    assert investment_profile(_vd("📉 FRANQUICIA MALGESTIONADA", "x"))["name"] == "Gestión por mejorar"
    assert investment_profile(_vd("🛠️ GESTIÓN POR MEJORAR", "x"))["name"] == "Gestión por mejorar"
    assert investment_profile(_vd("🪤 TRAMPA DE VALOR", "x"))["name"] == "Riesgo de valor"
    assert investment_profile(_vd("⚠️ RIESGO DE VALOR", "x"))["name"] == "Riesgo de valor"


def test_sin_perfil_si_el_veredicto_admite_que_ningun_arquetipo_encaja():
    # Uber: «ningún arquetipo encaja de lleno… vaca lechera atípica»: sin etiqueta, no una forzada
    assert investment_profile(_vd("🐄 VACA LECHERA (Cash Cow) — con matices", "ningún arquetipo encaja de lleno. Es una vaca lechera atípica")) is None
    assert investment_profile(_vd("🔀 MIXTO", "x")) is None
    # «con matices» a secas no basta
    assert investment_profile(_vd("💎 COMPOUNDER CLÁSICO — con matices", "crece y reinvierte"))["name"] == "Compounder"


def test_sin_linea_de_arquetipo_no_se_busca_en_todo_el_texto():
    assert investment_profile("Hay un riesgo alto y un compounder en el texto, pero ninguna línea de arquetipo.") is None
    assert investment_profile(None) is None


def test_la_primera_palabra_manda_en_la_tendencia():
    # «Estable, con riesgo de erosión» (Shelly) y «Estable con señales de erosión» (Classys) son estables
    assert moat_summary(_fr("Narrow Moat Stable", "Estable, con riesgo de erosión — a favor: cuota"))["trend"] == "estable"
    assert moat_summary(_fr("Narrow Moat Stable", "Estable con señales de erosión — margen"))["trend"] == "estable"
    assert moat_summary(_fr("Wide Moat", "Erosionándose ligeramente — ventas planas"))["trend"] == "erosionándose"
