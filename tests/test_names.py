"""GLiNER. The tests with the real model only run where it has been downloaded."""
import pytest

from offline_anonymizer import Dictionary, Prefilter
from offline_anonymizer.names import FILES, NameFinder, model_dir

downloaded = pytest.mark.skipif(not all((model_dir() / f).is_file() for f in FILES),
                                reason="run `offline-anonymizer download-model`")


def test_without_the_model_it_does_not_start(tmp_path):
    with pytest.raises(FileNotFoundError, match="download-model"):
        NameFinder(tmp_path)


@downloaded
def test_names_in_lower_case_also_in_long_texts():
    filler = "El informe va bien. " * 80
    text = f"he quedado con pablo gutierrez en la oficina. {filler}avisa a marta ruiz."
    hidden = Prefilter(Dictionary(), names=True).hide(text)
    assert "pablo" not in hidden.data and "marta" not in hidden.data
    assert hidden.restore(hidden.data) == text
