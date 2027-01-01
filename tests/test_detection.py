"""Unit tests for the rule-based detection in pii.py (rules.yaml)."""
import pytest

from offline_anonymizer import pii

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
    ("escribe a laura@example.com", "EMAIL", "laura@example.com"),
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
    ("Referencia: AB-2026-00123", "REFERENCIA", "AB-2026-00123"),
    ("REFERENCIA AB-2026-00123 Vigo", "REFERENCIA", "AB-2026-00123"),
    ("Ref.: A/123.45", "REFERENCIA", "A/123.45"),
    ("Referencia catastral: 1234567AB1234C0001DE", "CATASTRO", "1234567AB1234C0001DE"),
    ("el expediente 2026/0123 sigue abierto", "REFERENCIA", "2026/0123"),
    ("Expediente nº 417.", "REFERENCIA", "417"),
    ("Expte. EXP-12-10-2026", "REFERENCIA", "EXP-12-10-2026"),
    ("Nº de cliente: 4471", "REFERENCIA", "4471"),
    ("Número de cliente 612345678", "REFERENCIA", "612345678"),
    ("cliente nº 4471-B", "REFERENCIA", "4471-B"),
    ("código de contrato C0098", "REFERENCIA", "C0098"),
    ("Contrato de suministro: ES 0098 1234", "REFERENCIA", "ES 0098 1234"),
    ("Asunto n.º AB/26-0098/C", "REFERENCIA", "AB/26-0098/C"),
    ("según los autos n.º 417/2026 del juzgado", "REFERENCIA", "417/2026"),
    ("en el procedimiento ordinario 417/2026", "REFERENCIA", "417/2026"),
    ("Diligencias previas nº 98/26", "REFERENCIA", "98/26"),
    ("historia NHC 4400123", "REFERENCIA", "4400123"),
    ("N.I.G.: 99999 00 4 2026 0001234", "REFERENCIA", "99999 00 4 2026 0001234"),
    ("AB/26-0098/C · Página 1", "REFERENCIA", "AB/26-0098/C"),
    ("conforme a XYZ-2026/00417.", "REFERENCIA", "XYZ-2026/00417"),
    ("Santiago, 31 de diciembre de 2026", "LUGAR", "Santiago"),
    ("REF-1. Villainventada del Río, a 3 de mayo de 2026", "LUGAR", "Villainventada del Río"),
    ("nº de empleado EMP-0042", "ID_EMPLEADO", "EMP-0042"),
    ("domicilio en Calle Mayor 10, 3º A, 28013 Madrid", "DOMICILIO", "Calle Mayor 10, 3º A"),
    ("Soluciones Digitales Iberia S.L., con CIF", "EMPRESA", "Soluciones Digitales Iberia S.L."),
    ("salario de 34.500 euros", "IMPORTE", "34.500"),
    ("como Director de Recursos Humanos", "CARGO", "Director de Recursos Humanos"),
])
def test_identifiers(text, kind, value):
    assert (kind, value) in kinds(text)


@pytest.mark.parametrize("text, value", [
    ("domicilio en C/ Mayor, 10, 2º izq.", "C/ Mayor, 10, 2º izq."),                 # comma + floor
    ("domicilio en Calle Real s/n, Toledo", "Calle Real s/n"),                       # no number
    ("vive en c/ de la Paz nº 14, bajo", "c/ de la Paz nº 14, bajo"),                # lower-case c/
    ("Avda. de América, 33 - 5º D", "Avda. de América, 33 - 5º D"),
    ("en Polígono Industrial Las Fuentes, nave 7", "Polígono Industrial Las Fuentes, nave 7"),
    ("en Calle Gran Vía 28, Esc. 2, 4º Dcha.", "Calle Gran Vía 28, Esc. 2, 4º Dcha."),  # staircase
    ("Rambla de Catalunya 45", "Rambla de Catalunya 45"),
    ("con domicilio en Calle Mayor, de esta ciudad", "Calle Mayor"),                # context only
    ("Centro de trabajo: Paseo Marítimo Pablo Ruiz Picasso Grupo de cotización: 10",
     "Paseo Marítimo Pablo Ruiz Picasso"),                                           # PDF columns
])
def test_addresses(text, value):
    assert ("DOMICILIO", value) in kinds(text)


@pytest.mark.parametrize("text, value", [
    ("Tecnologías Avanzadas, S.L., con CIF", "Tecnologías Avanzadas, S.L."),       # comma
    ("Construcciones Pérez SL", "Construcciones Pérez SL"),                          # no dots
    ("Consultora Atlántica S.A.U.", "Consultora Atlántica S.A.U."),
    ("Hostelería del Sur S.L.L.", "Hostelería del Sur S.L.L."),
    ("Cooperativa Agrícola San Isidro S. Coop.", "Cooperativa Agrícola San Isidro S. Coop."),
    ("la empresa Transportes Hermanos García", "Transportes Hermanos García"),      # no legal form
    ("con la Fundación Esperanza Viva", "Fundación Esperanza Viva"),
    ("Asociación Cultural Río Verde", "Asociación Cultural Río Verde"),
    ("Razón social: Limpiezas Brillo Norte", "Limpiezas Brillo Norte"),
    ("Empresa: Hostelería del Sur, S.L.L. Trabajadora: Rocío", "Hostelería del Sur, S.L.L."),
    ("Antes trabajó en Iberdrola y en otra.", "Iberdrola"),                         # known list
    ("cliente de El Corte Inglés", "El Corte Inglés"),
    ("Trabaja en Logística Norte desde 2020.", "Logística Norte"),                 # employment verb
    ("presta servicios para Ebro Foods", "Ebro Foods"),
])
def test_companies(text, value):
    assert ("EMPRESA", value) in kinds(text)


@pytest.mark.parametrize("text, value", [
    ("categoría profesional: Oficial de primera", "Oficial de primera"),
    ("categoría: Peón especialista", "Peón especialista"),
    ("con la categoría de oficial de 2ª", "oficial de 2ª"),
    ("prestará servicios como camarero de sala", "camarero de sala"),
    ("puesto: Mozo de almacén", "Mozo de almacén"),
    ("Puesto: Mozo de almacén (sustituciones)", "Mozo de almacén"),
    ("nivel salarial 4, puesto de dependiente", "dependiente"),
    ("Categoría: Camarera de sala Centro de trabajo: X", "Camarera de sala"),     # next form label
    ("en calidad de gerente de Transportes Hermanos García", "gerente"),          # company wins the rest
    ("bajo la supervisión de la jefa de sala.", "jefa de sala"),                  # article, no context
    ("Habla con el conductor de reparto", "conductor de reparto"),
    ("puesto de trabajo: Analista de Datos", "Analista de Datos"),
    ("puesto de trabajo de camarero.", "camarero"),
    ("cargo: Director financiero", "Director financiero"),
])
def test_job_titles(text, value):
    assert ("CARGO", value) in kinds(text)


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
    "Publicado en el Boletín Oficial del Estado",
    "como consecuencia de la jornada",
    "La Empresa facilitará los medios",
    "Grupo profesional 2 y Grupo de Cotización 7",
    "las funciones propias de dicho puesto.",
    "Por la empresa Recibí Fdo.:",
    "presenta un certificado médico",
    "el responsable del tratamiento y el documento oficial",
    "la Trabajadora presta servicios para la Empresa desde",
    "trabaja en esta empresa",
    "los gastos corren a cargo del empleado.",                  # "cargo de" + "l empleado"
    "a cargo de la empresa.",
    "adaptación del puesto de trabajo.",                       # "puesto de" + "trabajo"
    "el puesto de trabajo de la Trabajadora",
    "CONTRATO DE TRABAJO",
    "la referencia 3 del anexo",
    "un contrato de 40 horas y un pedido de 300 unidades",
    "Presupuesto: 2026",
    "Contrato PERSONA_1 y expediente: DNI_1",
    "Referencia: [REFERENCIA_1]",
    "el expediente se cerrará en breve",
    "Su cliente: pendiente de asignar",
    "un recurso contra la ley 39/2015 y el artículo 22/3",
    "el recurso 3 del anexo y la parte 2 del acta",
    "según la norma ISO/27-0413 y la directiva UE/2016/679",
    "abierto 24/7, con una nota de 8/10 y una tensión de 120/80",
    "asunto: reunión del equipo",
])
def test_no_false_positives(text):
    assert kinds(text) == []


def test_employment_verb_does_not_turn_places_or_people_into_companies():
    assert kinds("trabaja en Madrid") == [("LUGAR", "Madrid")]
    assert kinds("contratado por Pedro Sánchez") == [("PERSONA", "Pedro Sánchez")]


def test_a_code_keeps_dates_amounts_and_people_apart():
    assert kinds("Contrato: 14/03/2026") == [("FECHA", "14/03/2026")]
    assert kinds("Presupuesto: 1.200 euros") == [("IMPORTE", "1.200")]
    assert kinds("Referencia: 12345678Z") == [("DNI", "12345678Z")]
    assert kinds("Vino ayer. Lucía Martín, 3 de mayo de 2026")[0] == ("PERSONA", "Lucía Martín")


def test_a_code_is_hidden_also_without_its_label():
    text = "Referencia: AB-2026-00123. Al pagar indique AB-2026-00123."
    known = pii.build_known(pii.detect(text, RULES), RULES)
    out = pii.anonymize_text(text, RULES, known, pii.Labeler())
    assert out == "Referencia: [REFERENCIA_1]. Al pagar indique [REFERENCIA_1]."


def test_form_labels_are_not_part_of_names():
    found = kinds("Trabajadora: Rocío Herrera Campos Domicilio: C/ Larios, 7")
    assert ("PERSONA", "Rocío Herrera Campos") in found


def test_propagation_keeps_one_label_per_person():
    seed = pii.Match("PERSONA", "Javier Ortega Ruiz", 0, 0, pii.normalize("Javier Ortega Ruiz"))
    known = pii.build_known([seed], RULES)
    labeler = pii.Labeler()
    out = pii.anonymize_text("D. Javier Ortega Ruiz; firmado J. Ortega; JAVIER", RULES, known, labeler)
    assert out == "D. [PERSONA_1]; firmado [PERSONA_1]; [PERSONA_1]"


def hide_with(name, text):
    """`text` in a file where `name` has been found, for example by the model."""
    known = pii.build_known([pii.Match("PERSONA", name, 0, 0, pii.normalize(name))], RULES)
    return pii.anonymize_text(text, RULES, known, pii.Labeler())


@pytest.mark.parametrize("name, text, out", [
    ("Breixo Ferrándiz Oubel", "habla breixo ferrandiz hoy", "habla [PERSONA_1] hoy"),
    ("Breixo Ferrándiz Oubel", "viene ferrandiz hoy", "viene [PERSONA_1] hoy"),
    ("Breixo Ferrándiz Oubel", "FERRANDIZ. Viene Ferrandiz", "[PERSONA_1]. Viene [PERSONA_1]"),
    ("Breixo Ferrandiz Oubel", "viene Ferrándiz hoy", "viene [PERSONA_1] hoy"),
    ("Ángel Prado Rubio", "vino angel prado rubio", "vino [PERSONA_1]"),
    ("Ana Muñoz-Echevarría", "firma echevarria hoy", "firma [PERSONA_1] hoy"),
])
def test_a_name_already_found_is_hidden_in_lower_case_and_without_accents(name, text, out):
    assert hide_with(name, text) == out


@pytest.mark.parametrize("name, text", [
    ("Nieves Blanco Cuesta", "las nieves de enero, el papel blanco y la cuesta"),
    ("Marcos Prado Fuentes", "los marcos de las puertas, un prado y las fuentes"),
    ("Tomás Rosa Bello", "Tomas la pastilla y pides las tomas de agua"),
    ("Breixo Claras Oubel", "las claras del huevo"),        # not on the lists: it may be a word
    ("Lucía Peña", "ella lucía un abrigo y le dio pena"),
])
def test_a_name_that_is_also_a_word_is_not_hidden_in_lower_case(name, text):
    assert hide_with(name, text) == text


def test_a_name_in_lower_case_does_not_split_an_email_or_an_address():
    for whole in ("breixo.ferrandiz@example.com", "https://example.com/ferrandiz/breixo"):
        out = hide_with("Breixo Ferrándiz Oubel", f"Escribe a {whole} hoy")
        assert out in ("Escribe a [EMAIL_1] hoy", "Escribe a [URL_1] hoy")


def test_same_person():
    assert pii.same_person("J. Ferrandiz", "JAVIER FERRÁNDIZ RUIZ")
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
    ("Referencia", "REFERENCIA"),
    ("Nº de cliente", "REFERENCIA"),
    ("Cliente", "EMPRESA"),
    ("Tipo contrato", None),
    ("Departamento", None),
])
def test_header_classification(header, kind):
    assert pii.classify_header(header, RULES) == kind


def test_content_classification():
    assert pii.classify_by_content(["12345678Z", "87654321A", "Y2345678W"], RULES) in {"DNI", "NIE"}
    assert pii.classify_by_content(["Laura Martínez Gómez", "Carlos Fernández López"], RULES) == "PERSONA"
    assert pii.classify_by_content(["Cerrada", "Abierta", "Pendiente"], RULES) is None


def test_disabled_types(tmp_path):
    config = pii.RULES_PATH.read_text(encoding="utf-8").replace(
        "disabled_types: []", "disabled_types: [FECHA, IMPORTE]")
    path = tmp_path / "rules.yaml"
    path.write_text(config, encoding="utf-8")
    rules = pii.load_rules(path)
    found = [m.kind for m in pii.detect("el 3 de noviembre de 2026 cobra 40 euros", rules)]
    assert "FECHA" not in found and "IMPORTE" not in found


def test_mask_does_not_reveal_value():
    assert pii.mask("12345678Z") == "12*****8Z"
    assert pii.mask("35") == "**"


@pytest.mark.parametrize("text", ["Lo firma Pedro Sánchez-Gómez hoy.", "Lo firma Arturo Pérez-Etxeandia hoy.",
                                  "Lo firma PEDRO SÁNCHEZ-GÓMEZ hoy.", "Lo firma J. Ortega-Etxeandia hoy.",
                                  "Lo firma Zuriñe Ortega-Etxeandia hoy."])
def test_surnames_joined_by_a_hyphen_are_hidden_whole(text):
    rules = pii.load_rules()
    assert pii.anonymize_text(text, rules, [], pii.Labeler()) == "Lo firma [PERSONA_1] hoy."
