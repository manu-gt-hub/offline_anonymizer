"""Unit tests for the rule-based detection in pii.py (sensitive_fields.yaml)."""
import pytest

import pii

RULES = pii.load_rules()


def kinds(text, known=None):
    return [(m.kind, m.value) for m in pii.detect(text, RULES, known)]


@pytest.mark.parametrize("text, kind, value", [
    ("con DNI 12345678Z,", "DNI", "12345678Z"),
    ("DNI 12.345.678-Z", "DNI", "12.345.678-Z"),
    ("NIE Y2345678W", "NIE", "Y2345678W"),
    ("NIF K1234567L", "NIF", "K1234567L"),
    ("CIF B87654321", "CIF", "B87654321"),
    ("pasaporte nº PAB123456", "PASAPORTE", "PAB123456"),
    ("afiliación 28/12345678/90", "NSS", "28/12345678/90"),
    ("cotización 28/1234567/89", "CCC", "28/1234567/89"),
    ("IBAN ES91 2100 0418 4502 0005 1332", "IBAN", "ES91 2100 0418 4502 0005 1332"),
    ("BIC CAIXESBBXXX", "BIC", "CAIXESBBXXX"),
    ("tarjeta 4111 1111 1111 1111", "TARJETA", "4111 1111 1111 1111"),
    ("móvil 654 321 987", "TELEFONO", "654 321 987"),
    ("tel. +34 912 345 678", "TELEFONO", "+34 912 345 678"),
    ("escribe a laura@gmail.com", "EMAIL", "laura@gmail.com"),
    ("web www.ejemplo.es", "URL", "www.ejemplo.es"),
    ("perfil @cfernandez_dev", "USUARIO", "@cfernandez_dev"),
    ("IP 192.168.10.45", "IP", "192.168.10.45"),
    ("MAC 00:1A:2B:3C:4D:5E", "MAC", "00:1A:2B:3C:4D:5E"),
    ("en 40.4203, -3.6773 hoy", "COORDENADAS", "40.4203, -3.6773"),
    ("matrícula 4821 KLM", "MATRICULA", "4821 KLM"),
    ("matrícula M-4521-ZX", "MATRICULA", "M-4521-ZX"),
    ("fecha de nacimiento 14/03/1991", "NACIMIENTO", "14/03/1991"),
    ("el 3 de noviembre de 2026", "FECHA", "3 de noviembre de 2026"),
    ("de 35 años de edad", "EDAD", "35"),
    ("nacionalidad española", "NACIONALIDAD", "española"),
    ("estado civil soltera", "ESTADO_CIVIL", "soltera"),
    ("nº de empleado EMP-0042", "ID_EMPLEADO", "EMP-0042"),
    ("domicilio en Calle Mayor 10, 3º A, 28013 Madrid", "DOMICILIO", "Calle Mayor 10, 3º A"),
    ("Soluciones Digitales Iberia S.L., con CIF", "EMPRESA", "Soluciones Digitales Iberia S.L."),
    ("salario de 34.500 euros", "IMPORTE", "34.500"),
    ("como Director de Recursos Humanos", "CARGO", "Director de Recursos Humanos"),
])
def test_identifiers(text, kind, value):
    assert (kind, value) in kinds(text)


@pytest.mark.parametrize("text, value", [
    ("De otra parte, Dña. Laura Martínez Gómez, mayor", "Laura Martínez Gómez"),   # title
    ("Fdo.: Javier Ortega Ruiz", "Javier Ortega Ruiz"),                          # signature
    ("lo realizará Marta Ruiz Navarro, con", "Marta Ruiz Navarro"),              # first-name list
    ("contrato de LAURA MARTÍNEZ GÓMEZ", "LAURA MARTÍNEZ GÓMEZ"),                # upper case
    ("se comunicarán a Pedro Sánchez.", "Pedro Sánchez"),                        # surname list
    ("con el apoyo de J. Ortega, y", "J. Ortega"),                               # initials
    ("Avisa a Sonia por retraso", "Sonia"),                                      # first name alone
])
def test_person_names(text, value):
    assert ("PERSONA", value) in kinds(text)


def test_places():
    found = kinds("En Madrid, a 3 de noviembre. 41004 Sevilla. Santa Cruz de Tenerife")
    assert ("LUGAR", "Madrid") in found
    assert ("LUGAR", "Sevilla") in found
    assert ("CP", "41004") in found
    # A place name must not be taken for a person ("Cruz" is also a surname).
    assert ("LUGAR", "Santa Cruz de Tenerife") in found


@pytest.mark.parametrize("text", [
    "El Estatuto de los Trabajadores y el Real Decreto Legislativo",
    "Ambas partes se reconocen capacidad y legitimación suficientes",
    "La jornada será de 40 horas semanales entre las 8:00 y las 9:30 horas",
    "Reglamento (UE) 2016/679 y la Ley Orgánica 3/2018",
    "[PERSONA_1] firma con [DNI_1] en [LUGAR_1]",
])
def test_no_false_positives(text):
    assert kinds(text) == []


def test_propagation_keeps_one_label_per_person():
    seed = pii.Match("PERSONA", "Javier Ortega Ruiz", 0, 0, pii.normalize("Javier Ortega Ruiz"))
    known = pii.build_known([seed], RULES)
    labeler = pii.Labeler()
    out = pii.anonymize_text("D. Javier Ortega Ruiz; firmado J. Ortega; JAVIER", RULES, known, labeler)
    assert out == "D. [PERSONA_1]; firmado [PERSONA_1]; [PERSONA_1]"


def test_same_person():
    assert pii.same_person("J. Ortega", "JAVIER ORTEGA RUIZ")
    assert pii.same_person("M. J. Sánchez Pérez", "MARÍA JOSÉ SÁNCHEZ PÉREZ")
    assert not pii.same_person("Pedro Martínez Ruiz", "LAURA MARTÍNEZ GÓMEZ")
    assert not pii.same_person("P. Ortega", "JAVIER ORTEGA RUIZ")


@pytest.mark.parametrize("header, kind", [
    ("Nº Teléfono", "TELEFONO"),
    ("Fecha de nacimiento", "NACIMIENTO"),
    ("Fecha alta", "FECHA"),
    ("DNI/NIE", "DNI"),
    ("Salario bruto anual", "IMPORTE"),
    ("Departamento", None),
])
def test_header_classification(header, kind):
    assert pii.classify_header(header, RULES) == kind


def test_content_classification():
    assert pii.classify_by_content(["12345678Z", "87654321X", "Y2345678W"], RULES) in {"DNI", "NIE"}
    assert pii.classify_by_content(["Laura Martínez Gómez", "Carlos Fernández López"], RULES) == "PERSONA"
    assert pii.classify_by_content(["Cerrada", "Abierta", "Pendiente"], RULES) is None


def test_disabled_types(tmp_path):
    config = pii.CONFIG_PATH.read_text(encoding="utf-8").replace(
        "disabled_types: []", "disabled_types: [FECHA, IMPORTE]")
    path = tmp_path / "rules.yaml"
    path.write_text(config, encoding="utf-8")
    rules = pii.load_rules(path)
    found = [m.kind for m in pii.detect("el 3 de noviembre de 2026 cobra 40 euros", rules)]
    assert "FECHA" not in found and "IMPORTE" not in found


def test_mask_does_not_reveal_value():
    assert pii.mask("12345678Z") == "12*****8Z"
    assert pii.mask("35") == "**"
