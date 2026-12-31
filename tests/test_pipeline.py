"""End-to-end tests: generate samples -> anonymize -> verify, in a temp folder."""
import shutil
import subprocess
import sys

import pymupdf
import pytest

from offline_anonymizer import pii
from offline_anonymizer.documents import anonymize, verify
from offline_anonymizer.documents import samples as generator
from offline_anonymizer.documents.formats import output_name

RULES = pii.load_rules()


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    """Generate every sample document into a temporary input folder."""
    base = tmp_path_factory.mktemp("pipeline")
    input_dir = base / "input"
    original = generator.INPUT_DIR
    try:
        generator.main(["-o", str(input_dir)])
    finally:
        generator.INPUT_DIR = original
    return base, input_dir


def test_every_sample_is_anonymized_and_verified(samples):
    base, input_dir = samples
    staging = base / "staging"
    staging.mkdir()
    sources = sorted(input_dir.iterdir())
    assert len(sources) == len(generator.GENERATORS)
    for src in sources:
        dst = staging / output_name(src.name)
        summary, _ = anonymize.anonymize_file(src, dst, RULES)
        assert sum(summary.values()) > 0, f"nothing detected in {src.name}"
        errors = verify.verify_file(dst, src, RULES)
        assert errors == [], f"{src.name}: {errors}"


@pytest.mark.parametrize("name", ["acuerdo_laboral.pdf", "plantilla_empleados.xlsx",
                                  "fichajes.csv", "nota_interna.txt", "nomina_octubre_2026.pdf",
                                  "proveedores.xlsx", "certificado_empresa.txt"])
def test_verify_rejects_original_files(samples, name):
    """A file that was not anonymized must never pass verification."""
    _, input_dir = samples
    errors = verify.verify_file(input_dir / name, None, RULES)
    assert errors, f"{name} passed verification without being anonymized"


def test_cli_moves_clean_files_and_logs_failures(samples, tmp_path):
    _, input_dir = samples
    staging, out, log = tmp_path / "staging", tmp_path / "anonymized", tmp_path / "errors.log"
    run = [sys.executable, "-X", "utf8"]
    subprocess.run(run + ["-m", "offline_anonymizer", "anonymize", "-i", str(input_dir), "-o", str(staging)],
                   check=True, capture_output=True)
    # Put one original (not anonymized) file into staging: it must be rejected.
    shutil.copy(input_dir / "nota_interna.txt", staging / "nota_interna.txt")
    result = subprocess.run(run + ["-m", "offline_anonymizer", "verify", "-s", str(staging), "-o", str(out),
                                   "--source", str(input_dir), "--log", str(log)], capture_output=True)
    assert result.returncode == 1
    assert sorted(p.name for p in staging.iterdir()) == ["nota_interna.txt"]
    assert len(list(out.iterdir())) == len(list(input_dir.iterdir())) - 1
    report = log.read_text(encoding="utf-8")
    assert "nota_interna.txt" in report
    assert "12345678Z" not in report and "laura.martinez91@example.com" not in report  # values masked


def _run_pipeline(tmp_path, *extra):
    dirs = {name: tmp_path / name for name in ("input", "staging", "anonymized")}
    cmd = [sys.executable, "-X", "utf8", "-m", "offline_anonymizer", "pipeline", "-i", str(dirs["input"]),
           "-s", str(dirs["staging"]), "-o", str(dirs["anonymized"]),
           "--log", str(tmp_path / "errors.log"), *extra]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8"), dirs


def test_run_pipeline_generates_anonymizes_and_verifies(tmp_path):
    result, dirs = _run_pipeline(tmp_path, "--generate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Result: OK" in result.stdout
    assert f"Passed verification:   {len(generator.GENERATORS)} file(s)" in result.stdout
    assert len(list(dirs["anonymized"].iterdir())) == len(generator.GENERATORS)
    assert not list(dirs["staging"].iterdir())


def test_run_pipeline_reports_failures_with_masked_values(samples, tmp_path):
    _, input_dir = samples
    result, dirs = _run_pipeline(tmp_path)  # empty input: nothing to do
    assert result.returncode == 1 and "nothing was anonymized" in result.stdout
    # An original file left in staging (e.g. copied by hand) must be reported.
    shutil.copytree(input_dir, dirs["input"], dirs_exist_ok=True)
    dirs["staging"].mkdir(exist_ok=True)
    shutil.copy(input_dir / "nota_interna.txt", dirs["staging"] / "extra_copy.txt")
    result, _ = _run_pipeline(tmp_path)
    assert result.returncode == 1
    assert "FAIL  extra_copy.txt" in result.stdout and "Result: FAILED" in result.stdout
    assert "12345678Z" not in result.stdout and "laura.martinez91@example.com" not in result.stdout


def test_metadata_is_removed(samples, tmp_path):
    import openpyxl
    import pymupdf

    _, input_dir = samples
    pdf = tmp_path / "a.pdf"
    anonymize.anonymize_file(input_dir / "acuerdo_laboral.pdf", pdf, RULES)
    with pymupdf.open(pdf) as doc:
        assert not any(v for k, v in doc.metadata.items() if k not in ("format", "encryption"))
        assert not doc.get_xml_metadata()
    xlsx = tmp_path / "a.xlsx"
    anonymize.anonymize_file(input_dir / "plantilla_empleados.xlsx", xlsx, RULES)
    props = openpyxl.load_workbook(xlsx).properties
    assert props.title is None and props.lastModifiedBy is None and props.keywords is None


@pytest.mark.parametrize("name, released", [
    ("Contrato Laura Martínez.pdf", "Contrato PERSONA_1.pdf"),
    ("nomina_laura_martinez_12345678Z.pdf", "PERSONA"),
    ("contrato_laura_martinez.pdf", "PERSONA"),
    ("acuerdo_laboral.pdf", "acuerdo_laboral.pdf"),
    ("nomina_octubre_2026.pdf", "nomina_octubre_2026.pdf"),
])
def test_names_in_file_names(tmp_path, name, released):
    out = verify.released_name(name, RULES, tmp_path)
    if released == "PERSONA":
        assert "laura" not in out and "martinez" not in out
    else:
        assert out == released


def test_two_files_do_not_become_the_same(tmp_path):
    (tmp_path / "Contrato PERSONA_1.pdf").touch()
    assert verify.released_name("Contrato Pedro Sánchez.pdf", RULES, tmp_path) == "Contrato PERSONA_1 (2).pdf"


def test_one_file_with_spaces_in_its_path(samples, tmp_path):
    _, input_dir = samples
    folder = tmp_path / "mis documentos"
    folder.mkdir()
    source = folder / "Contrato Laura Martínez.pdf"
    shutil.copy(input_dir / "acuerdo_laboral.pdf", source)
    (folder / "otro.txt").write_text("no se toca", encoding="utf-8")
    before = source.read_bytes()
    command = [sys.executable, "-X", "utf8", "-m", "offline_anonymizer", "pipeline", "-i", str(source)]
    r = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [p.name for p in (tmp_path / "data" / "anonymized").iterdir()] == ["Contrato PERSONA_1.pdf"]
    assert source.read_bytes() == before


NAME = "Laura Martínez Gómez"


def _chart(wb, ws):
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.data_source import AxDataSource, StrData, StrRef, StrVal
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    cache = StrData(ptCount=1, pt=[StrVal(idx=0, v=NAME)])
    chart.series[0].cat = AxDataSource(strRef=StrRef(f="Turnos!$A$2", strCache=cache))
    ws.add_chart(chart, "D2")


def _drop_down(wb, ws):
    from openpyxl.worksheet.datavalidation import DataValidation
    ws.add_data_validation(DataValidation(type="list", formula1=f'"{NAME}"', sqref="C2"))


def _defined_name(wb, ws):
    from openpyxl.workbook.defined_name import DefinedName
    wb.defined_names["jefa"] = DefinedName("jefa", attr_text=f'"{NAME}"')


def _filter(wb, ws):
    ws.auto_filter.ref = "A1:B3"
    ws.auto_filter.add_filter_column(0, [NAME])


def _conditional_format(wb, ws):
    from openpyxl.formatting.rule import CellIsRule
    ws.conditional_formatting.add("A2:A9", CellIsRule(operator="equal", formula=[f'"{NAME}"']))


def _number_format(wb, ws):
    ws["B2"].number_format = f'0" h de {NAME}"'


def _array_formula(wb, ws):
    from openpyxl.worksheet.formula import ArrayFormula
    ws["C2"] = ArrayFormula("C2:C3", f'=IF(A2:A3="{NAME}",1,0)')


def _header(wb, ws):
    ws["C1"] = NAME


def _comment(wb, ws):
    from openpyxl.comments import Comment
    ws["B2"].comment = Comment(NAME, NAME)


@pytest.mark.parametrize("hide_in", [_chart, _drop_down, _defined_name, _filter, _conditional_format,
                                     _number_format, _array_formula, _header, _comment])
def test_no_name_is_left_anywhere_in_a_workbook(tmp_path, hide_in):
    import zipfile

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Turnos"
    for row in (["Empleado", "Horas"], [NAME, 5], ["Carlos Fernández López", 7]):
        ws.append(row)
    hide_in(wb, ws)
    src, dst = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    wb.save(src)
    assert verify.verify_file(src, None, RULES)
    # Without the names in the cells, what hides elsewhere must be seen on its own
    ws["A2"], ws["A3"] = "[PERSONA_1]", "[PERSONA_2]"
    only_hidden = tmp_path / "c.xlsx"
    wb.save(only_hidden)
    assert verify.verify_file(only_hidden, None, RULES)

    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    with zipfile.ZipFile(dst) as package:
        assert not [n for n in package.namelist() if "Laura" in package.read(n).decode("utf-8", "replace")]


def test_layout_is_kept_and_macros_are_not(tmp_path):
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Empleado", "Horas"])
    ws.append([NAME, 5.5])
    ws["B2"].font, ws["B2"].number_format = Font(bold=True), "0.00"
    ws.column_dimensions["A"].width = 40
    ws.freeze_panes = "A2"
    ws.merge_cells("A4:B4")
    src = tmp_path / "a.xlsx"
    wb.save(src)
    dst = tmp_path / output_name("a.xlsm")
    assert dst.suffix == ".xlsx"
    anonymize.anonymize_file(src, dst, RULES)
    out = openpyxl.load_workbook(dst).active
    assert out["B2"].value == 5.5 and out["B2"].font.bold and out["B2"].number_format == "0.00"
    assert out.column_dimensions["A"].width == 40 and out.freeze_panes == "A2"
    assert [r.coord for r in out.merged_cells.ranges] == ["A4:B4"]


def test_no_name_is_left_in_the_hidden_text_of_a_pdf(tmp_path):
    import pymupdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 80), "Turno de tarde")
        text = page.get_contents()[0]
        doc.update_stream(text, b"/Span <</Lang (es)/ActualText (Laura \\(jefa\\))>> BDC\n"
                          + doc.xref_stream(text) + b"\nEMC")
        element, root = doc.get_new_xref(), doc.get_new_xref()
        doc.update_object(element, "<</Type/StructElem/S/P/Alt(Laura)/ActualText(Laura)>>")
        doc.update_object(root, f"<</Type/StructTreeRoot/K {element} 0 R>>")
        doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", f"{root} 0 R")
        doc.xref_set_key(page.xref, "PieceInfo", "<</App<</Private(Laura)>>>>")
        doc.add_ocg("Laura")
        doc.save(src)
    assert len([e for e in verify.verify_file(src, None, RULES) if "hidden" in e or "layer" in e]) == 2

    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    with pymupdf.open(dst) as doc:
        assert "de tarde" in doc[0].get_text()
        for xref in range(1, doc.xref_length()):
            assert "Laura" not in doc.xref_object(xref)
            assert b"Laura" not in (doc.xref_stream(xref) or b"")


def _own_logo(doc, page, logo):
    page.insert_image(pymupdf.Rect(50, 100, 150, 140), stream=logo)


def _same_logo_twice(doc, page, logo):
    xref = page.insert_image(pymupdf.Rect(50, 100, 150, 140), stream=logo)
    page.insert_image(pymupdf.Rect(50, 200, 150, 240), xref=xref)
    doc.new_page().insert_image(pymupdf.Rect(50, 100, 150, 140), xref=xref)


def _logo_in_a_form(doc, page, logo):
    letterhead = pymupdf.open()
    letterhead.new_page().insert_image(pymupdf.Rect(50, 100, 150, 140), stream=logo)
    page.show_pdf_page(page.rect, letterhead, 0)


def _inherited_resources(doc, page, logo):
    _own_logo(doc, page, logo)
    parent = int(doc.xref_get_key(page.xref, "Parent")[1].split()[0])
    doc.xref_set_key(parent, "Resources", doc.xref_get_key(page.xref, "Resources")[1])
    doc.xref_set_key(page.xref, "Resources", "null")


@pytest.mark.parametrize("add", [_own_logo, _same_logo_twice, _logo_in_a_form, _inherited_resources])
def test_images_are_removed_and_the_file_is_released(tmp_path, add):
    pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 30), False)
    pixels.clear_with(90)
    src, dst = tmp_path / "logo.pdf", tmp_path / "out.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 60), "Contrato de Laura Martínez Gómez")
        add(doc, page, pixels.tobytes("png"))
        doc.save(src)
    with pymupdf.open(src) as doc:
        assert doc[0].get_images(full=True)
    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    with pymupdf.open(dst) as doc:
        assert "Contrato de" in doc[0].get_text()
        images = [x for x in range(1, doc.xref_length()) if doc.xref_get_key(x, "Subtype")[1] == "/Image"]
        # At most the pixel that takes the place of an image, when no page uses it
        assert all(doc.xref_get_key(x, "Width")[1] == doc.xref_get_key(x, "Height")[1] == "1" for x in images)


def test_the_number_of_a_label_is_not_a_value_left(tmp_path):
    src, dst = tmp_path / "clientes.csv", tmp_path / "out.csv"
    rows = [f"Ana,{612000000 + i},{1000 + i % 9}" for i in range(1005)]
    src.write_text("\n".join(["Nombre,Teléfono,Importe", *rows]), encoding="utf-8")
    anonymize.anonymize_file(src, dst, RULES)
    assert "[TELEFONO_1000]" in dst.read_text(encoding="utf-8")
    assert verify.verify_file(dst, src, RULES) == []
    dst.write_text(dst.read_text(encoding="utf-8") + "\n[PERSONA_1],1000", encoding="utf-8")
    assert verify.verify_file(dst, src, RULES)


def _outside_the_page(doc, page):
    page.insert_text((50, 2000), NAME)


def _cropped(doc, page):
    page.insert_text((50, 400), NAME)
    page.set_cropbox((0, 0, 500, 200))


def _layer_turned_off(doc, page):
    page.insert_text((50, 120), NAME, oc=doc.add_ocg("Notas", on=False))


def _page_label(doc, page):
    doc.set_page_labels([{"startpage": 0, "prefix": "Laura ", "style": "D", "firstpagenum": 1}])


def _destination(doc, page):
    names = doc.get_new_xref()
    doc.update_object(names, f"<</Laura#20Ruiz [{page.xref} 0 R /Fit]>>")
    doc.xref_set_key(doc.pdf_catalog(), "Dests", f"{names} 0 R")


def _own_entries(doc, page):
    doc.xref_set_key(doc.pdf_catalog(), "Nota", "(Laura)")
    doc.xref_set_key(page.xref, "Autora", "(Laura)")


@pytest.mark.parametrize("hide_in", [_outside_the_page, _cropped, _layer_turned_off, _page_label,
                                     _destination, _own_entries])
def test_nothing_is_left_where_a_pdf_does_not_show_it(tmp_path, hide_in):
    import pymupdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 80), "Turno de tarde")
        hide_in(doc, page)
        size = tuple(page.rect)
        doc.save(src)
    assert verify.verify_file(src, None, RULES)

    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    with pymupdf.open(dst) as doc:
        assert tuple(doc[0].rect) == size and "de tarde" in doc[0].get_text()
        everything = [doc.xref_object(x) for x in range(1, doc.xref_length())]
        everything += [(doc.xref_stream(x) or b"").decode("latin-1") for x in range(1, doc.xref_length())]
        everything.append(doc[0].get_text(clip=pymupdf.INFINITE_RECT()))
    assert not [text for text in everything if "Laura" in text or "4c61757261" in text.lower()]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-32", "utf-8-sig", "cp1252"])
@pytest.mark.parametrize("name, text", [("a.txt", f"Firma Dña. {NAME}, DNI 12345678Z\n"),
                                        ("a.csv", f"Empleado;Horas\n{NAME};5\nPedro Ruiz;7\n")])
def test_text_in_any_encoding(tmp_path, name, text, encoding):
    src, dst = tmp_path / name, tmp_path / f"out_{name}"
    src.write_bytes(text.encode(encoding))
    assert verify.verify_file(src, None, RULES)
    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    out = dst.read_text(encoding="utf-8")
    assert "[PERSONA_1]" in out and "Laura" not in out and "12345678Z" not in out


@pytest.mark.parametrize("content", ["DNI 12345678Z".encode("utf-16-le"), b"DNI\x00\x01\x02"])
def test_what_is_not_text_is_never_released(tmp_path, content):
    (tmp_path / "input").mkdir()
    (tmp_path / "input" / "a.txt").write_bytes(content)
    result, dirs = _run_pipeline(tmp_path)
    assert result.returncode == 1 and not list(dirs["anonymized"].glob("*"))
    with pytest.raises(ValueError):
        verify.verify_file(dirs["input"] / "a.txt", None, RULES)


def test_accents_written_apart(tmp_path):
    """As a Mac writes them: "í" is an "i" and an accent, two characters."""
    import unicodedata

    from openpyxl import Workbook
    apart = unicodedata.normalize("NFD", NAME)
    assert apart != NAME
    wb = Workbook()
    for row in (["Empleado", "Nota"], [apart, 5], ["Pedro Ruiz", "Avisar a Martínez"]):
        wb.active.append(row)
    wb.save(tmp_path / "a.xlsx")
    (tmp_path / "a.txt").write_text(f"Firma {apart}. Lo revisa Martínez.", encoding="utf-8")
    for name in ("a.xlsx", "a.txt"):
        src, dst = tmp_path / name, tmp_path / f"out_{name}"
        assert verify.verify_file(src, None, RULES)
        anonymize.anonymize_file(src, dst, RULES)
        assert verify.verify_file(dst, src, RULES) == []
    assert (tmp_path / "out_a.txt").read_text(encoding="utf-8") == "Firma [PERSONA_1]. Lo revisa [PERSONA_1]."
    for file in (f"Contrato {apart}.pdf", f"contrato_{apart.lower().replace(' ', '_')}.pdf"):
        out = unicodedata.normalize("NFC", verify.released_name(file, RULES, tmp_path)).lower()
        assert "persona" in out and "mart" not in out


@pytest.mark.parametrize("first, second", [
    ("La trabajadora Laura Mar-", "tínez Gómez cobra el lunes"),
    ("La trabajadora LAURA MAR-", "TÍNEZ GÓMEZ cobra el lunes"),
    ("La trabajadora Laura Mar\u00ad", "tínez Gómez cobra el lunes"),
    ("La trabajadora Laura Martínez-", "Gómez cobra el lunes"),
    ("Lo firma Pedro", "Sánchez-Gómez y cobra el lunes"),
])
def test_a_name_split_between_two_lines_of_a_pdf(tmp_path, first, second):
    import pymupdf
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 80), first)
        page.insert_text((50, 95), second)
        page.insert_text((50, 110), "Un acuerdo socio-")
        page.insert_text((50, 125), "laboral de la empresa.")
        doc.save(src)
    assert verify.verify_file(src, None, RULES)
    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    with pymupdf.open(dst) as doc:
        text = doc[0].get_text().lower()
    for word in ("laura", "pedro", "mar", "tínez", "sánchez", "gómez"):
        assert word not in text
    assert "cobra el lunes" in text and "socio" in text and "laboral de la empresa" in text


FIRST = [["Producto", "Unidades"], ["Tornillos", 5], ["Tuercas", 7]]


@pytest.mark.parametrize("ext", ["xlsx", "csv"])
@pytest.mark.parametrize("rows", [
    [*FIRST, [], ["Empleado", "Turno"], ["Zuriñe Etxeandia", "tarde"]],
    [*FIRST, [], ["Personal del almacén"], ["Persona afectada", "Turno"], ["Zuriñe Etxeandia", "tarde"]],
    [*FIRST, ["Nombre", "Puesto"], ["Zuriñe Etxeandia", "tarde"]],
    [*FIRST, [], ["Nombre", "Apellidos"], ["Zuriñe", "Etxeandia"]],
    # What the first table hides stays hidden, whatever comes after
    [["Empleado", "Turno"], ["Ana Ruiz", "tarde"], [], ["Zuriñe Etxeandia", "Cliente"],
     ["Oihane Goikoetxea", "x"]],
    [["Empleado", "Turno"], ["Ana Ruiz", "tarde"], [], ["Producto", "Contacto"],
     ["Tuercas", "Zuriñe Etxeandia"]],
], ids=["gap", "title", "no gap", "name in two columns", "a row like a header", "after a list of people"])
def test_several_tables_in_one_sheet(tmp_path, rows, ext):
    import csv

    import openpyxl
    src, dst = tmp_path / f"a.{ext}", tmp_path / f"b.{ext}"
    if ext == "csv":
        with src.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([r + [""] * (2 - len(r)) for r in rows])
    else:
        wb = openpyxl.Workbook()
        for row in rows:
            wb.active.append(row)
        wb.save(src)
    assert verify.verify_file(src, None, RULES)
    anonymize.anonymize_file(src, dst, RULES)
    assert verify.verify_file(dst, src, RULES) == []
    if ext == "csv":
        out = dst.read_text(encoding="utf-8")
    else:
        out = str(list(openpyxl.load_workbook(dst).active.values))
    for word in ("Zuriñe", "Etxeandia", "Oihane", "Goikoetxea", "Ana", "Ruiz"):
        assert word not in out
    if rows[0] == FIRST[0]:
        assert "Tornillos" in out and "Tuercas" in out


def _anonymized_page(tmp_path, draw):
    doc = pymupdf.open()
    draw(doc.new_page())
    source, out = tmp_path / "in.pdf", tmp_path / "out.pdf"
    before = {w[4]: w[:4] for w in doc[0].get_text("words")}
    doc.save(source)
    anonymize.anonymize_file(source, out, RULES)
    assert verify.verify_file(out, source, RULES) == []
    return before, pymupdf.open(out)[0]


def test_pdf_the_text_next_to_a_label_is_neither_moved_nor_covered(tmp_path):
    """PyMuPDF 2.0 to 2.3 moved it to the left, under the label."""
    text = "Vive en Vigo con Marta Ruiz Navarro y viaja a Lugo los lunes, 612345678 de día"
    before, page = _anonymized_page(tmp_path, lambda p: p.insert_text((50, 100), text, fontsize=10))
    boxes = [pymupdf.Rect(d["rect"]) for d in page.get_drawings()]
    kept = [w for w in page.get_text("words") if w[4] in before]
    assert [w[4] for w in kept if w[4] != ","] == "Vive en con y viaja a los lunes, de día".split()
    for x0, y0, x1, y1, word, *_ in kept:
        assert abs(x0 - before[word][0]) < 0.5
        assert not any(b.x0 < x1 - 0.5 and b.x1 > x0 + 0.5 and b.y0 < y1 and b.y1 > y0 for b in boxes)


def test_pdf_labels_have_the_same_size_of_letter(tmp_path):
    """A label used to shrink to the width of its value."""
    def draw(page):
        page.insert_text((50, 60), "Vigo", fontsize=10)
        page.insert_text((50, 90), "Marta Ruiz Navarro de Vigo a Lugo", fontsize=11)
        page.insert_text((50, 120), "Marta", fontsize=16)
        page.insert_text((565, 150), "Vigo", fontsize=10)                # at the edge of the page
        page.draw_rect((200, 170, 245, 190))                             # a narrow cell
        page.insert_text((204, 183), "Vigo", fontsize=10)

    _, page = _anonymized_page(tmp_path, draw)
    spans = [s for b in page.get_text("dict")["blocks"] for line in b.get("lines", [])
             for s in line["spans"] if s["text"].startswith("[")]
    assert len(spans) == 7
    assert all(s["bbox"][0] >= 0 and s["bbox"][2] <= page.rect.x1 for s in spans)
    cell = next(s for s in spans if 165 < s["bbox"][1] < 190)
    assert 200 <= cell["bbox"][0] and cell["bbox"][2] <= 245
    heights = {round(s["bbox"][3] - s["bbox"][1], 1) for s in spans}
    assert max(heights) - min(heights) < 0.5
