"""SHL uses the GLFM data of the user, if GLFM has saved it and SHL can use it."""

import gzip
import json

import pytest

from shl.config import config
from shl.engine.core import LocalizationEngine
from shl.language_parser import LanguageParser
from shl.language_validator import LanguageValidator
from shl.utils import glfm_load_database as database


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    """Use an empty folder, and forget the data after the test."""
    monkeypatch.delenv("GLFM_OUTPUT_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    database.clear_glfm_cache()
    yield
    database.clear_glfm_cache()


@pytest.fixture
def languages():
    """Three languages of the real data, of which one has a new name."""
    data = database.load_language_data(database.LITE_DB_PATH)
    chosen = {code: dict(data[code]) for code in ("eng", "fin", "est")}
    chosen["fin"]["name"] = "New Finnish"
    return chosen


def save(data, path=None):
    path = path or database.get_user_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        data if isinstance(data, bytes) else gzip.compress(json.dumps(data).encode())
    )


def test_data_of_shl_is_used_without_the_data_of_the_user():
    assert database.get_default_db_path() == database.LITE_DB_PATH


def test_data_of_shl_has_every_required_field():
    data = database.load_language_data(database.LITE_DB_PATH)

    assert database._find_problem(data) is None


def test_data_of_the_user_is_used_everywhere(languages, tmp_path):
    save(languages)

    assert database.get_user_db_path() == tmp_path / "glfm" / "languages_top20.json.gz"
    assert LanguageValidator().get_name("fi") == "New Finnish"
    assert LanguageParser().parse("fi").name == "New Finnish"

    engine = LocalizationEngine(
        lang_code="fi",
        base_lang="en",
        ui_folder=str(tmp_path / "locales"),
        template_folder=str(tmp_path / "prompts"),
    )
    assert set(engine.validator.languages) == {"eng", "fin", "est"}


def test_folder_that_is_set_for_glfm_is_used(languages, tmp_path, monkeypatch):
    monkeypatch.setenv("GLFM_OUTPUT_DIR", str(tmp_path / "own"))
    save(languages, tmp_path / "own" / "languages_top20.json.gz")

    assert LanguageValidator().get_name("fi") == "New Finnish"


def test_default_folder_is_in_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert database.get_user_db_path().parent == tmp_path / ".local" / "share" / "glfm"


def test_given_file_is_stronger(languages, tmp_path):
    save(languages)
    given = tmp_path / "given.json.gz"
    languages["fin"]["name"] = "Given Finnish"
    save(languages, given)

    assert LanguageValidator(str(given)).get_name("fi") == "Given Finnish"


@pytest.mark.parametrize(
    "damage",
    [
        b"",
        b"not json",
        gzip.compress(b'{"fin": {}}')[:-12],
        gzip.compress(b"[]"),
        gzip.compress(b"{}"),
        gzip.compress(b'{"fin": 1}'),
    ],
    ids=["empty", "text", "cut", "list", "no languages", "not a language"],
)
def test_damaged_data_is_not_used(damage, caplog):
    save(damage)

    assert LanguageValidator().get_name("fi") == "Finnish"
    assert "data of the user is not used" in caplog.text


@pytest.mark.parametrize("field", sorted(database.REQUIRED_FIELDS))
def test_data_without_a_needed_field_is_not_used(languages, field, caplog):
    del languages["est"][field]
    save(languages)

    assert LanguageValidator().get_name("fi") == "Finnish"
    assert f"'est' does not have {field}" in caplog.text


def test_problem_is_told_once(caplog):
    save(b"not json")
    for _ in range(3):
        LanguageValidator()

    assert caplog.text.count("data of the user is not used") == 1


def test_data_that_is_downloaded_later_is_found_with_reload(languages):
    validator = LanguageValidator()
    assert validator.get_name("fi") == "Finnish"

    save(languages)
    assert LanguageValidator().get_name("fi") == "Finnish"

    assert validator.reload()
    assert validator.get_name("fi") == "New Finnish"

    database.get_user_db_path().unlink()
    assert validator.reload()
    assert validator.get_name("fi") == "Finnish"


# ---------------------------------------------------------------------------
# The research dataset
# ---------------------------------------------------------------------------


@pytest.fixture
def research(monkeypatch):
    """Choose the research dataset in the settings."""
    monkeypatch.setitem(config._config_cache, "glfm", {"dataset": "research"})


def test_research_dataset_is_used_only_when_it_is_chosen(languages, monkeypatch):
    save(languages, database.get_user_db_path("research"))
    assert LanguageValidator().get_name("fi") == "Finnish"

    monkeypatch.setitem(config._config_cache, "glfm", {"dataset": "research"})
    database.clear_glfm_cache()
    assert LanguageValidator().get_name("fi") == "New Finnish"
    assert LanguageParser().parse("fi").name == "New Finnish"


def test_language_that_only_the_research_dataset_has(languages, research):
    """Latin is not in the consumer dataset, because nobody speaks it natively."""
    languages["lat"] = {**languages["fin"], "iso639_1": "la", "iso639_3": "lat", "name": "Latin"}
    save(languages, database.get_user_db_path("research"))

    assert LanguageParser().parse("la").iso639_3 == "lat"


@pytest.mark.parametrize("own", [True, False], ids=["own data", "data of SHL"])
def test_consumer_dataset_is_used_without_the_research_dataset(
    languages, research, own, caplog
):
    if own:
        save(languages)

    assert LanguageValidator().get_name("fi") == ("New Finnish" if own else "Finnish")
    assert "glfm download --install --tier research" in caplog.text


def test_consumer_dataset_is_used_instead_of_a_damaged_research_dataset(
    languages, research, caplog
):
    save(languages)
    save(b"not json", database.get_user_db_path("research"))

    assert LanguageValidator().get_name("fi") == "New Finnish"
    assert "data of the user is not used" in caplog.text
