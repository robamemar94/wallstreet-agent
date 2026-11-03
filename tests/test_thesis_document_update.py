import pytest

from app.application.services.thesis_changes_service import append_to_section, document_outline
from app.application.services.thesis_review_service import _document_updates

MD = "# T\n\n## 1. Negocio\n\nTexto.\n\n### 1.1 Moat\n\nMoat actual.\n\n## 2. Riesgos\n\nRiesgo.\n"


def test_outline_lists_h2_and_h3():
    assert document_outline(MD) == ["1. Negocio", "1.1 Moat", "2. Riesgos"]


def test_append_goes_to_end_of_section_keeping_text():
    out = append_to_section(MD, "1. Negocio", "Nuevo dato.", "Q3 2026")
    assert out.index("Texto.") < out.index("Moat actual.") < out.index("Actualización Q3 2026") < out.index("## 2. Riesgos")
    assert "Moat actual." in out and out.count("Riesgo.") == 1


def test_append_last_section_and_unknown_heading():
    assert append_to_section(MD, "2. Riesgos", "x").rstrip().endswith("> **Actualización " + __import__("datetime").datetime.now().strftime("%Y-%m-%d") + ".** x")
    with pytest.raises(ValueError):
        append_to_section(MD, "No existe", "x")


def test_document_updates_only_when_material():
    s = [{"section": "1. Negocio", "text": "Algo", "why": "porque"}]
    assert _document_updates({"material": False, "sections": s})["sections"] == []
    assert _document_updates({"material": True, "sections": []})["material"] is False
    assert _document_updates({"material": True, "sections": s})["material"] is True
    assert _document_updates(None) == {"material": False, "reason": "", "sections": []}
