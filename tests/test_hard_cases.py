"""Data written in the ways that rules miss most: names without a clue, passwords, digits in words,
white text... All of it is invented."""
import pymupdf
import pytest

from offline_anonymizer import pii
from offline_anonymizer.documents import anonymize, verify
from offline_anonymizer.people import People

RULES = pii.load_rules()


def kinds(text):
    return [(m.kind, m.value) for m in pii.detect(text, RULES)]


def hidden(text):
    known = pii.build_known(pii.detect(text, RULES), RULES)
    return pii.anonymize_text(text, RULES, known, pii.Labeler())


@pytest.mark.parametrize("text, name", [
    ("La doctora Iturmendi no pasa consulta.", "Iturmendi"),                # after a title
    ("Please call Mr. Desmond Achterberg.", "Desmond Achterberg"),
    ("La senyora Remei Vilamajor viu sola.", "Remei Vilamajor"),
    ("el titular Eufrasio Mondéjar firma", "Eufrasio Mondéjar"),            # after what they are
    ("vino con su hija Shirin", "Shirin"),                                  # after a relative
    ("ayer hablé con amparo zabaleta en la obra", "amparo zabaleta"),       # lower case
    ("me llamo gervasio", "gervasio"),
    ("Asistieron Uxía Seoane Freire y otros.", "Uxía Seoane Freire"),       # not in Castilian
    ("Lo envía Oksana Kravchenko mañana.", "Oksana Kravchenko"),
    ("Llama a Tran Thi Linh.", "Tran Thi Linh"),
    ("BENGOETXEA GARMENDIA, ANE", "BENGOETXEA GARMENDIA, ANE"),             # as in a list
    ("Sanchis Pons, Empar", "Sanchis Pons, Empar"),
    ("Apodo: «el Rápido».", "el Rápido"),
    ("Firmado por P. Q. R. en Vigo", "P. Q. R."),
])
def test_names_with_few_clues(text, name):
    assert ("PERSONA", name) in kinds(text)


@pytest.mark.parametrize("text", [
    "La rosa del jardín se secó y el pilar central aguanta.",
    "Boletín Oficial del Estado y Estatuto de los Trabajadores.",
    "CLÁUSULA PRIMERA. OBJETO DEL CONTRATO.",
    "El campo de la izquierda y la torre blanca.",
    "En abril, sin cesar, se paga; en julio y agosto no.",
    "Doctor, me duele la cabeza; señor Juez, pase.",
    "Hizo tres series de 12 en la ronda 3 y le cuesta 40 minutos.",
    "La contraseña es obligatoria y la clave está en la planificación.",
    "El pedido tiene uno, dos o tres bultos.",
    "La versión 0.41.2 usa el puerto 5432 y ocupa 1024 MB.",
])
def test_ordinary_words_stay(text):
    assert hidden(text) == text


def test_two_people_in_a_list_are_two():
    names = [m.group() for m in People().finditer("Vienen Ane Bengoetxea y Oriol Sanchis.")]
    assert names == ["Ane Bengoetxea", "Oriol Sanchis"]


def test_once_found_a_person_is_hidden_everywhere():
    out = hidden("Titular: Eufrasio Mondéjar Tébar. Mondéjar no contesta; E u f r a s i o tampoco. "
                 "EUFRASIO firmó.")
    assert not any(w in out for w in ("Mond", "Tébar", "EUFRASIO", "E u f"))


@pytest.mark.parametrize("name", [
    "Mаrtа Zubeldia",             # the two first "a" are Cyrillic
    "Mar\u200bta Zubel\u2060dia",
])
def test_lookalike_and_invisible_letters(name):
    out = hidden(f"Paga {name} el lunes")
    assert out == "Paga [PERSONA_1] el lunes"


@pytest.mark.parametrize("text, secret", [
    ("contraseña: Verano-2026!", "Verano-2026!"),
    ("password=hunter2x", "hunter2x"),
    ("Clave: rio_LARGO_77", "rio_LARGO_77"),
    ("La contraseña del wifi es Gato#Azul9.", "Gato#Azul9"),
    ("El PIN es 7306.", "7306"),
    ("PIN 7306", "7306"),
    ("caduca 04/29, CVV 582", "582"),
    ("código de verificación: 904417", "904417"),
    ("postgres://app:S3creta!x@db.example.com:5432/clientes", "app:S3creta!x@db.example.com"),
    ("la contraseña es ana@example.com1!", "ana@example.com1!"),
])
def test_keys_are_hidden_whole(text, secret):
    assert ("CLAVE", secret) in kinds(text)
    assert secret not in hidden(text)


@pytest.mark.parametrize("text, kind, value", [
    ("DNI 4 | 1 | 7 | 7 | 2 | 0 | 5 | 6 | K", "DNI", "4 | 1 | 7 | 7 | 2 | 0 | 5 | 6 | K"),
    ("el DNI es cuatro uno siete siete dos cero cinco seis, letra K.", "DNI",
     "cuatro uno siete siete dos cero cinco seis, letra K"),
    ("bastidor VF1AB000812345678", "BASTIDOR", "VF1AB000812345678"),
    ("finca 9872023VH5797S0001WX", "CATASTRO", "9872023VH5797S0001WX"),
    ("passport 512345678", "PASAPORTE", "512345678"),
    ("P<ESPZUBELDIA<<ANE<<<<<<<<<<<<<<<<<<<<<<<<<<", "PASAPORTE",
     "P<ESPZUBELDIA<<ANE<<<<<<<<<<<<<<<<<<<<<<<<<<"),
    ("Tarjeta sanitaria BBBB910314QT0012", "TARJETA_SANITARIA", "BBBB910314QT0012"),
    ("llama al seis uno uno, cero cero, cuatro cuatro, dos dos", "TELEFONO",
     "seis uno uno, cero cero, cuatro cuatro, dos dos"),
    ("el diecisiete de marzo de mil novecientos ochenta y cuatro", "FECHA",
     "diecisiete de marzo de mil novecientos ochenta y cuatro"),
    ("born on March 3rd, 1979", "FECHA", "March 3rd, 1979"),
    ("el 3 de març de 2026", "FECHA", "3 de març de 2026"),
    ("tiene 42 años", "EDAD", "42"),
    ("está divorciada", "ESTADO_CIVIL", "divorciada"),
    ("vive en la Ronda de Segovia 12", "DOMICILIO", "Ronda de Segovia 12"),
    ("apartado de correos 4172", "DOMICILIO", "4172"),
    ("la cuenta termina en 1332", "CUENTA", "1332"),
])
def test_other_ways_of_writing_data(text, kind, value):
    assert (kind, value) in kinds(text)


# -- PDF -------------------------------------------------------------------------
def _run(tmp_path, draw):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    doc = pymupdf.open()
    draw(doc.new_page())
    doc.save(source)
    anonymize.anonymize_pdf(source, target, RULES)
    assert verify.verify_file(target, source, RULES) == []
    with pymupdf.open(target) as out:
        return out[0].get_text()


def test_text_of_the_colour_of_the_background_is_taken_out(tmp_path):
    def draw(page):
        page.draw_rect(pymupdf.Rect(40, 180, 400, 220), fill=(0, 0, 0), color=(0, 0, 0))
        page.insert_text((50, 100), "Texto que se lee")
        page.insert_text((50, 150), "nota oculta alfa", color=(1, 1, 1))
        page.insert_text((50, 200), "nota oculta beta", color=(0, 0, 0))
        page.insert_text((250, 200), "Blanco sobre negro", color=(1, 1, 1))
    out = _run(tmp_path, draw)
    assert "Texto que se lee" in out and "Blanco sobre negro" in out
    assert "alfa" not in out and "beta" not in out


def test_columns_of_a_table_are_not_joined(tmp_path):
    def draw(page):
        for y, row in ((100, ("Ane Bengoetxea", "611 000 422", "1.250,75")),
                       (116, ("Oriol Sanchis", "622 111 533", "89,90"))):
            for x, text in zip((50, 200, 290), row, strict=True):
                page.insert_text((x, y), text)
    out = _run(tmp_path, draw)
    assert "1.250,75" in out and "89,90" in out
    assert "[PERSONA_2]" in out and "Ane" not in out and "533" not in out


def test_vertical_text_is_read(tmp_path):
    out = _run(tmp_path, lambda page: page.insert_text((300, 400), "Tel. 611 000 422", rotate=90))
    assert "611" not in out and "TELEFONO" in out.replace("\n", "")


# -- Measure ----------------------------------------------------------------------
def test_the_benchmark_does_not_get_worse():
    import benchmark
    left, total, changed = benchmark.measure(RULES)
    assert total - len(left) >= 60, left
    assert len(changed) <= 4, changed
