from utils.parsers import parse_headline, parse_summary


def test_titular_se_extrae_y_no_queda_en_el_texto():
    raw = ("<resumen><score>8.0</score><titular>Foso ancho\n y estable.</titular>"
           "<pros><item>a</item></pros><cons><item>b</item></cons></resumen>\n# Informe")
    assert parse_headline(raw) == "Foso ancho y estable."
    texto, score, pros, cons, _ = parse_summary(raw)
    assert "titular" not in texto.lower() and score == "8.0/10" and pros == ["a"]


def test_sin_titular_devuelve_vacio():
    assert parse_headline("<resumen><score>7</score></resumen>") == ""
    assert parse_headline(None) == ""
