"""GLiNER. The tests with the real model only run where it has been downloaded."""
import subprocess
import sys

import pytest

from offline_anonymizer import Dictionary, Prefilter
from offline_anonymizer.names import FILES, NameFinder, _is_name, model_dir

downloaded = pytest.mark.skipif(not all((model_dir() / f).is_file() for f in FILES),
                                reason="run `offline-anonymizer download-model`")


def test_without_the_model_it_does_not_start(tmp_path):
    with pytest.raises(FileNotFoundError, match="download-model"):
        NameFinder(tmp_path)


@pytest.mark.parametrize("before, found, is_name", [
    ("", "El trabajador", False), ("", "Mi madre", False), ("llama al ", "proveedor", False),
    ("", "Doctor", False), ("", "el abogado del vecino", False), ("", "the tenant", False),
    ("", "Estimado cliente", False), ("", "Querida Ximena", True),
    ("con ", "gervasio", True), ("los ", "Villaescusa", True), ("", "la doctora Mondragón", True),
    ("", "Las hermanas Baroja", True), ("", "señor Zurbarán", True),
    ("dile a ", "nekane urrutikoetxea", True),
])
def test_what_the_model_finds_has_to_look_like_a_name(before, found, is_name):
    assert _is_name(before + found, len(before), len(before + found)) is is_name


@downloaded
def test_names_in_lower_case_also_in_long_texts():
    filler = "El informe va bien. " * 80
    text = f"he quedado con pablo gutierrez en la oficina. {filler}avisa a marta ruiz."
    hidden = Prefilter(Dictionary(), names=True).hide(text)
    assert "pablo" not in hidden.data and "marta" not in hidden.data
    assert hidden.restore(hidden.data) == text


# Invented people, with names that are in no list of rules.yaml: only the model can find them
UNLISTED = [
    ("Mañana viene Zuriñe Etxeandia a firmar el contrato.", ["Zuriñe", "Etxeandia"]),
    ("El informe lo ha preparado Oihane Goikoetxea.", ["Oihane", "Goikoetxea"]),
    ("Habla con Priyanka Raghunathan sobre la factura.", ["Priyanka", "Raghunathan"]),
    ("La reunión con Bartosz Wiśniewski es el lunes.", ["Bartosz", "Wiśniewski"]),
    ("Le he pedido a Chidinma Okonkwo que lo revise.", ["Chidinma", "Okonkwo"]),
    ("El paciente Eleuterio Zabalbeascoa pide cita.", ["Eleuterio", "Zabalbeascoa"]),
    ("he quedado con zuriñe etxeandia en la oficina", ["zuriñe", "etxeandia"]),
    ("dile a oihane goikoetxea que me llame", ["oihane", "goikoetxea"]),
    ("me llamo laura martinez y tengo una duda", ["laura", "martinez"]),
    ("ayer hablé con paco y con nuria del pedido", ["paco", "nuria"]),
]
NOBODY = [
    "El informe de ventas del trimestre está listo para revisar.",
    "Necesito un resumen de la reunión con los puntos más importantes.",
    "La base de datos tarda mucho en responder cuando hay muchas consultas.",
    "Escribe una función en Python que ordene una lista de números.",
]


@pytest.fixture(scope="module")
def with_names():
    return Prefilter(Dictionary(), names=True)


@downloaded
def test_names_that_are_in_no_list(with_names):
    """The model does not find them all: this fails if it gets worse, not if it misses one."""
    left = [w for text, words in UNLISTED for w in words if w in with_names.hide(text).data]
    total = sum(len(words) for _, words in UNLISTED)
    print(f"\nnames hidden: {total - len(left)} of {total}; left: {left}")
    assert len(left) <= 2


@downloaded
def test_a_text_without_names_is_almost_always_left_alone(with_names):
    """It can take "La base de datos" for a company: this fails if it gets worse."""
    changed = [with_names.hide(text).data for text in NOBODY if with_names.hide(text).data != text]
    print(f"\ntexts changed without a reason: {changed}")
    assert len(changed) <= 1


@downloaded
def test_documents_with_names(tmp_path):
    (tmp_path / "input").mkdir()
    text = "El informe lo ha preparado Oihane Goikoetxea."
    (tmp_path / "input" / "a.txt").write_text(text, encoding="utf-8")
    result = subprocess.run([sys.executable, "-X", "utf8", "-m", "offline_anonymizer", "pipeline", "--names",
                             "-i", "input", "-s", "staging", "-o", "out", "--log", "errors.log"],
                            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Goikoetxea" not in (tmp_path / "out" / "a.txt").read_text(encoding="utf-8")
