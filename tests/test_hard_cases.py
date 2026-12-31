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


# -- Formats written loosely ---------------------------------------------------------
@pytest.mark.parametrize("text, kind, value", [
    ("con el 4177 2056 P en la mano", "DNI", "4177 2056 P"),              # any groups: its letter is right
    ("con el 41'772'056P en la mano", "DNI", "41'772'056P"),
    ("trajo el X/1234567/L ayer", "NIE", "X/1234567/L"),
    ("identity card AX12345BC", "DNI", "AX12345BC"),
    ("Pasaporte AAB 123 456, en vigor", "PASAPORTE", "AAB 123 456"),
    ("a gb82.west.1234.5698.7654.32 hoy", "IBAN", "gb82.west.1234.5698.7654.32"),
    ("la tarjeta **** **** **** 1881", "TARJETA", "**** **** **** 1881"),
    ("4111 1111 1111 1111 (09/29)", "TARJETA", "09/29"),
    ("llama al +34·611·00·04·22", "TELEFONO", "+34·611·00·04·22"),
    ("llama al (0034) 6 1 1 0 0 0 4 2 2", "TELEFONO", "(0034) 6 1 1 0 0 0 4 2 2"),
    ("llama al 611·000·422", "TELEFONO", "611·000·422"),
    ("llama al 61O OOO 422", "TELEFONO", "61O OOO 422"),
    ("seiscientos once, cero cero, cero cuatro, veintidós", "TELEFONO",
     "seiscientos once, cero cero, cero cuatro, veintidós"),
    ("el IMEI 49 01 54 20 32 37 51 8", "IMEI", "49 01 54 20 32 37 51 8"),
    ("ana.b @ mail . example", "EMAIL", "ana.b @ mail . example"),
    ("ana(at)mail(dot)example", "EMAIL", "ana(at)mail(dot)example"),
    ("ana arroba mail punto example", "EMAIL", "ana arroba mail punto example"),
    ("chat en wa.me/34611000422", "URL", "wa.me/34611000422"),
    ("sigue a @ana.beta hoy", "USUARIO", "@ana.beta"),
    ("la contraseña, Trigo-41-Mar", "CLAVE", "Trigo-41-Mar"),
    ("user abeta, pass Trigo41!x", "USUARIO", "abeta"),
    ("Authorization: Basic YWJldGE6dHJpZ28=", "CLAVE", "YWJldGE6dHJpZ28="),
    ("te llega el código 402 118 por SMS", "CLAVE", "402 118"),
    ("Avda. del Trigo 20-22, esc. dcha., 4.º B", "DOMICILIO", "Avda. del Trigo 20-22, esc. dcha., 4.º B"),
    ("en el km 12,5 de la carretera N-9340", "DOMICILIO", "km 12,5 de la carretera N-9340"),
    ("vive en el Cortijo de la Umbría", "DOMICILIO", "Cortijo de la Umbría"),
    ("Lindenallee 7, 10999 Berlin", "DOMICILIO", "Lindenallee 7, 10999 Berlin"),
    ("8 bis avenue des Tilleuls, 75000 Paris", "DOMICILIO", "8 bis avenue des Tilleuls, 75000 Paris"),
    ("Via dei Tigli 4, 00100 Roma", "DOMICILIO", "Via dei Tigli 4, 00100 Roma"),
    ("está en 41,1234 N, 2,1234 E", "COORDENADAS", "41,1234 N, 2,1234 E"),
])
def test_formats_written_loosely(text, kind, value):
    assert (kind, value) in kinds(text)
    assert value not in hidden(text)


@pytest.mark.parametrize("text", [
    "Los códigos 4177 2056 A y 41772056 no son de nadie.",                # the letter is not right
    "Pasó el 31.12.2026 y el 2026-12-31 y no volvió.",
    "El ISBN es 978-0-306-40615-7 y el código de barras, 8412345678905.",
    "El usuario debe leer el manual y cambiar la contraseña cada mes.",
    "La clave del éxito es la constancia.",
    "Son doscientos cuarenta y cinco, o trescientos veinte con el resto.",
    "Entre 2023 y 2026 hizo 700/800 series.",
    "Quedan a las 5 @ sitio. Luego se van.",
    "El código de acceso se pide en la puerta.",
    "Corrió 12 km de la carrera y paró.",
    "Va por la vía 4 y la rua 8.",
    "La versión v1.2/3 del 10-12 no arranca.",
])
def test_loose_formats_do_not_take_ordinary_text(text):
    out = hidden(text)
    assert out == text or set(pii.LABEL_ANYWHERE.findall(out)) <= {"[FECHA_1]", "[FECHA_2]"}, out


WATERMARK = pymupdf.Point(120, 420)


def _slanted(page, text, angle=50):
    page.insert_text(WATERMARK, text, fontsize=30, color=(0.8, 0.8, 0.8),
                     morph=(WATERMARK, pymupdf.Matrix(1, 1).prerotate(angle)))


@pytest.mark.parametrize("angle", [4, 30, 50, 70, 330])
def test_a_slanted_value_does_not_take_out_the_lines_that_it_crosses(tmp_path, angle):
    lines = [f"Esta frase número {n} cruza la marca de agua y tiene que seguir entera aquí"
             for n in range(24)]

    def draw(page):
        for n, line in enumerate(lines):
            page.insert_text((50, 180 + 15 * n), line, fontsize=10)
        _slanted(page, "Copia de Ane Bengoetxea", angle)
    out = _run(tmp_path, draw)
    assert all(line in out for line in lines)
    assert "Bengoetxea" not in out and "[PERSONA_1]" in out


def test_verify_sees_the_text_that_a_redaction_took_out(tmp_path):
    source, target = tmp_path / "in.pdf", tmp_path / "out.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 100), "Paga Ane Bengoetxea el lunes")
        page.insert_text((50, 130), "Esta frase no tiene datos")
        doc.save(source)
    anonymize.anonymize_pdf(source, target, RULES)
    with pymupdf.open(target) as doc:
        doc[0].add_redact_annot(pymupdf.Rect(50, 118, 110, 132))
        doc[0].apply_redactions()
        doc.saveIncr()
    assert any("missing" in e for e in verify.verify_file(target, source, RULES))


def test_a_value_split_between_two_lines_of_a_column(tmp_path):
    def draw(page):
        for y, left, right in ((100, "La vecina firma con su documento 41772",
                                "El otro cobra en su cuenta GB82 WEST"),
                               (113, "056P ante dos testigos de la casa.", "1234 5698 7654 32 cada mes.")):
            page.insert_text((50, y), left, fontsize=9)
            page.insert_text((300, y), right, fontsize=9)
    out = _run(tmp_path, draw)
    assert not any(part in out for part in ("41772", "056P", "WEST", "5698"))
    assert "ante dos testigos" in out and "cada mes" in out
