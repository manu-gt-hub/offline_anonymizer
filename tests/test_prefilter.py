"""What leaves towards an LLM, and what comes back."""
import json
import time

import pytest

from offline_anonymizer import Dictionary, Prefilter, UnsupportedContent
from offline_anonymizer.pii import detect, load_rules

DNI, IBAN = "12345678Z", "ES9121000418450200051332"


@pytest.fixture(scope="module")
def prefilter():
    return Prefilter(Dictionary())


def test_a_text_goes_out_clean_and_comes_back_whole(prefilter):
    text = (f"Soy Laura Martínez Gómez, DNI {DNI}, correo laura@example.com, teléfono 612 345 678, "
            f"cuenta {IBAN} y vivo en Calle Mayor 10.")
    hidden = prefilter.hide(text)
    for value in ("Laura", "Martínez", DNI, "laura@example.com", "612 345 678", IBAN, "Calle Mayor"):
        assert value not in hidden.data
    assert hidden.restore(hidden.data) == text
    assert hidden.count() == {"PERSONA": 1, "DNI": 1, "EMAIL": 1, "TELEFONO": 1, "IBAN": 1, "DOMICILIO": 1}


@pytest.mark.parametrize("text, value", [
    ("o'brien@example.com", "o'brien"),
    ("escribe a 'ana@example.com'", "ana@example.com"),
    ("mi dni es 12345678 z", "12345678 z"),                      # lower case, control letter checked
    ("llama al 91 234 56 78", "91 234 56 78"),
    ("paga con 3782 822463 10005", "3782 822463 10005"),           # 15-digit card
    ("el servidor es 2001:db8:85a3::8a2e:370:7334", "2001:db8:85a3::8a2e:370:7334"),
    ("usa la clave sk-" + "a1B2" * 8, "sk-" + "a1B2" * 8),
    ("contacta con el Director Javier Ortega Ruiz", "Javier Ortega Ruiz"),   # inside a kept type
    ("https://example.com/?u=ana@example.com", "ana@example.com"),
])
def test_what_the_rules_alone_would_miss(prefilter, text, value):
    assert value not in prefilter.hide(text).data


@pytest.mark.parametrize("text", [
    "Recomiéndame una película de ciencia ficción",
    "¿Qué tiempo hace en Sevilla el 3 de noviembre de 2026?",
    "Resume las funciones de un director financiero",
    "Matrix (1999), 136 min, 8.7",
    "def suma(a, b): return a + b",
])
def test_ordinary_questions_are_not_touched(prefilter, text):
    assert prefilter.hide(text).data == text


def test_two_people_with_the_same_surname_are_not_mixed_up(prefilter):
    text = "Laura Martínez Gómez y Pedro Martínez Ruiz. El contrato de Martínez Ruiz es el bueno."
    hidden = prefilter.hide(text)
    assert "Martínez" not in hidden.data and hidden.restore(hidden.data) == text


def test_a_name_found_once_is_hidden_in_every_message(prefilter):
    hidden = prefilter.hide(["Hoy viene Dña. Itxaro Zubeldia", "dile a Itxaro que sí"])
    assert "Itxaro" not in json.dumps(hidden.data, ensure_ascii=False)


def test_a_long_text_does_not_take_forever(prefilter):
    text = " ".join(f"El día {i} Laura Martínez Gómez llamó a Pedro Sánchez." for i in range(1500))
    start = time.perf_counter()
    assert "Laura" not in prefilter.hide(text).data
    assert time.perf_counter() - start < 30   # the time grows with the length, not with its square


@pytest.mark.parametrize("piece", ["1", "A", "a", "AB12", "a.", "1-", "aB3+/", "a'"])
def test_a_long_text_without_spaces_does_not_block_it(prefilter, piece):
    start = time.perf_counter()
    prefilter.hide(piece * (40_000 // len(piece)))   # such as a file in base64
    assert time.perf_counter() - start < 10


def test_a_label_written_by_the_user_is_not_confused_with_ours(prefilter):
    text = "En el ejemplo pone [EMAIL_1]. Escribe a ana@example.com"
    hidden = prefilter.hide(text)
    assert hidden.data == "En el ejemplo pone [EMAIL_1]. Escribe a [EMAIL_2]"
    assert hidden.restore(hidden.data) == text


def test_json_numbers_and_field_names(prefilter):
    data = {"ana@example.com": {"id": DNI, "phone": 654321987, "active": True, "age": None}}
    hidden = prefilter.hide(data)
    out = json.dumps(hidden.data)
    assert "ana@" not in out and DNI not in out and "654321987" not in out
    assert hidden.restore(hidden.data) == {
        "ana@example.com": {"id": DNI, "phone": "654321987", "active": True, "age": None}}


def test_names_joined_by_y_are_hidden_whole():
    # "Laura Martínez Gómez y Pedro" was taken for one name, and "Martínez Ruiz" was left visible
    rules = load_rules()
    text = "Laura Martínez Gómez y Pedro Martínez Ruiz"
    assert [m.value for m in detect(text, rules)] == ["Laura Martínez Gómez", "Pedro Martínez Ruiz"]
    assert [m.value for m in detect("José Ortega y Gasset", rules)] == ["José Ortega y Gasset"]


# ---------- Dictionary ----------
def test_dictionary():
    own = Dictionary([{"type": "EMPRESA", "words": ["Zuntek", "Zuntek Norte"]},
                      {"type": "PROYECTO", "words": ["Fénix"]}], ignore=["Sonia"])
    hidden = Prefilter(own).hide("ZUNTEK NORTE y zuntek hacen fenix con Sonia. Zuntekia. zuntek@example.com")
    assert hidden.data == "[EMPRESA_1] y [EMPRESA_1] hacen [PROYECTO_1] con Sonia. Zuntekia. [EMAIL_1]"
    assert hidden.restore("[EMPRESA_1], [PROYECTO_1]") == "Zuntek, Fénix"


def test_dictionary_file(tmp_path, monkeypatch):
    path = tmp_path / "d.yaml"
    path.write_text("hide:\n  - {type: PROYECTO, words: [Fénix]}\n", encoding="utf-8")
    monkeypatch.setenv("ANONYMIZER_DICTIONARY", str(path))
    assert Prefilter().hide("el proyecto Fénix").data == "el proyecto [PROYECTO_1]"
    # Without the file, or with a mistake in it, nothing starts: those words would go out
    path.write_text("hidden: []\n", encoding="utf-8")
    with pytest.raises(ValueError):
        Prefilter()
    path.unlink()
    with pytest.raises(FileNotFoundError):
        Prefilter()


def test_dictionary_also_works_in_documents():
    rules = load_rules(dictionary=Dictionary([{"type": "PROYECTO", "words": ["Fénix"]}]))
    assert [(m.kind, m.value) for m in detect("informe fénix", rules)] == [("PROYECTO", "fénix")]


# ---------- Whole requests ----------
def test_anthropic_request(prefilter):
    thinking = {"type": "thinking", "thinking": "piensa", "signature": "s"}
    request = {"model": "m", "max_tokens": 10, "system": f"El usuario tiene el DNI {DNI}", "messages": [
        {"role": "user", "content": "busca a ana@example.com"},
        {"role": "assistant", "content": [
            thinking, {"type": "tool_use", "id": "t1", "name": "find", "input": {"id": DNI}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": [
            {"type": "text", "text": "ana@example.com, 612 345 678"}]}]},
    ]}
    hidden = prefilter.hide_request(request)
    out = json.dumps(hidden.data)
    assert DNI not in out and "ana@example.com" not in out and "612 345 678" not in out
    assert hidden.data["messages"][1]["content"][0] == thinking
    assert hidden.data["system"][-1]["text"].startswith("Privacy:")
    answer = {"content": [thinking, {"type": "tool_use", "id": "t2", "input": {"to": ["[EMAIL_1]"]}},
                          {"type": "text", "text": '{"why": "[EMAIL_1]"}'}]}
    back = hidden.restore(answer)["content"]
    assert back[0] == thinking and back[1]["input"] == {"to": ["ana@example.com"]}
    assert json.loads(back[2]["text"]) == {"why": "ana@example.com"}


def test_openai_request(prefilter):
    arguments = '{"q": "Mart\\u00ednez, Laura", "id": "' + DNI + '"}'
    call = {"id": "c", "type": "function", "function": {"name": "find", "arguments": arguments}}
    hidden = prefilter.hide_request({"model": "m", "messages": [
        {"role": "system", "content": "Eres útil"},
        {"role": "user", "content": [{"type": "text", "text": "Es Laura Martínez"}]},
        {"role": "assistant", "content": None, "tool_calls": [call]}]}, openai=True)
    out = json.dumps(hidden.data, ensure_ascii=False)
    assert "Mart" not in out and "Laura" not in out and DNI not in out
    assert [m["role"] for m in hidden.data["messages"]] == ["system", "system", "user", "assistant"]
    call["function"]["arguments"] = '{"id": "[DNI_1]"}'
    back = hidden.restore({"choices": [{"message": {"content": None, "tool_calls": [call]}}]})
    assert json.loads(back["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]) == {"id": DNI}


@pytest.mark.parametrize("block", [
    {"type": "image", "source": {}}, {"type": "document", "source": {}}, {"type": "image_url"},
    {"type": "input_audio"}, {"type": "file"}, {"type": "tool_result", "content": [{"type": "image"}]},
    "text"])
def test_what_cannot_be_checked_is_rejected(prefilter, block):
    with pytest.raises(UnsupportedContent):
        prefilter.hide_request({"messages": [{"role": "user", "content": [block]}]})


def test_what_was_sent_does_not_change_as_the_conversation_grows(prefilter):
    one = [{"role": "user", "content": "escribe a ana@example.com"}]
    two = [*one, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "y a eva@example.com"}]
    a, b = (prefilter.hide_request({"messages": m, "system": "S"}).data for m in (one, two))
    assert a["messages"][0] == b["messages"][0] and a["system"] == b["system"]


def test_accents_written_apart_are_hidden_and_come_back_as_written(prefilter):
    """As a Mac writes them: "í" is an "i" and an accent, two characters."""
    import unicodedata
    text = unicodedata.normalize("NFD", f"Mañana viene Lucía Martínez Gómez, DNI {DNI}. Avisa a Lucía, ¿sí?")
    hidden = prefilter.hide(text)
    assert hidden.data == unicodedata.normalize(
        "NFD", "Mañana viene [PERSONA_1], DNI [DNI_1]. Avisa a [PERSONA_2], ¿sí?")
    assert hidden.restore(hidden.data) == text


def test_the_dictionary_with_accents_written_apart():
    import unicodedata
    apart = unicodedata.normalize("NFD", "Fénix")
    for word, text in ((apart, "Fénix"), ("Fénix", apart), (apart, apart)):
        entry = [{"type": "PROYECTO", "words": [word]}]
        assert Prefilter(Dictionary(entry)).hide(f"Sobre {text}").data == "Sobre [PROYECTO_1]"


@pytest.mark.parametrize("invisible", ["\u200b", "\u00ad", "\u2060", "\ufeff", "\u200e"])
def test_invisible_characters_do_not_hide_a_value(prefilter, invisible):
    text = (f"DNI 1234{invisible}5678Z, correo laura@exam{invisible}ple.com, "
            f"firma Laura Mar{invisible}tínez y la revisa Pedro{invisible}Sánchez.")
    hidden = prefilter.hide(text)
    for value in ("1234", "5678Z", "laura", "ple.com", "Laura", "tínez", "Pedro", "Sánchez"):
        assert value not in hidden.data
    assert hidden.restore(hidden.data) == text


def test_an_emoji_made_of_several_is_left_alone(prefilter):
    text = "Enhorabuena \U0001f469\u200d\U0001f4bb\ufe0f al equipo"
    assert prefilter.hide(text).data == text
