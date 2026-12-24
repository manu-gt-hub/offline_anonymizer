"""End-to-end tests: generate samples -> anonymize -> verify, in a temp folder."""
import shutil
import subprocess
import sys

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
