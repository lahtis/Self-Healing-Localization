"""Plural texts are translated with a real number, in the forms of the language."""

import importlib
import json
import re

import pytest

from shl.audit.texts import collect_texts
from shl.engine import LocalizationEngine
from shl.engine.translation.exceptions import NoServiceAnsweredError
from shl.extract.checker import check_locales
from shl.extract.scanner import merge_keys, merge_plurals, scan_file, scan_tree
from shl.language_validator import LanguageValidator
from shl.plural_rules import choose_form
from shl.plurals import find_plurals, get_rules, make_plural_text, plan_texts

TEXTS = {"one": "{count} file", "other": "{count} files"}
CALL = 'ui_plural("files", n, one="{count} file", other="{count} files")\n'

POLISH = {
    "files.one": "{count} plik",
    "files.few": "{count} pliki",
    "files.many": "{count} plików",
    "files.other": "{count} pliku",
}


def to_polish(text):
    """Translate as a service that knows how the number changes the word."""
    number = re.match(r"[\d.]+", text)

    if not number:
        return f"pl:{text}"

    rules = get_rules(LanguageValidator(), "pl")
    form = choose_form(rules, number[0])
    word = POLISH[f"files.{form}"].removeprefix("{count} ")
    return f"{number[0].replace('.', ',')} {word}"


@pytest.fixture(scope="module")
def validator():
    return LanguageValidator()


@pytest.fixture
def service(monkeypatch):
    calls = []

    class Service:
        sent = calls
        answer = staticmethod(to_polish)

        def __call__(self, text, **_):
            calls.append(text)
            return self.answer(text)

    fake = Service()
    monkeypatch.setattr("shl.engine.core.translate_text", fake)
    return fake


@pytest.fixture
def make_engine(tmp_path):
    def make(lang="pl", base="en", **config):
        return LocalizationEngine(
            lang_code=lang,
            base_lang=base,
            ui_folder=str(tmp_path / "locales"),
            template_folder=str(tmp_path / "prompts"),
            config={"m_translation_enabled": True, **config},
        )

    return make


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "app.py").write_text(CALL)
    return folder


def read(tmp_path, language):
    return json.loads((tmp_path / "locales" / f"{language}.json").read_text("utf-8"))


def write(tmp_path, language, texts):
    (tmp_path / "locales").mkdir(exist_ok=True)
    (tmp_path / "locales" / f"{language}.json").write_text(json.dumps(texts), "utf-8")


def show(engine, count, **texts):
    return engine.ui_plural("files", count, **(texts or TEXTS)).format(count=count)


def make(validator, form, language, texts=TEXTS, base="en"):
    return make_plural_text(
        texts, form, get_rules(validator, base), get_rules(validator, language)
    )


# ----------------------------------------------------------------------
# What is sent to the services
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "language, form, source",
    [
        ("fi", "one", "1 file"),
        ("fi", "other", "5 files"),
        ("ru", "one", "21 files"),
        ("pl", "few", "22 files"),
        ("pl", "other", "1.5 files"),
        ("ar", "zero", "0 files"),
        ("ar", "two", "2 files"),
        ("fr", "many", "1000000 files"),
        ("ja", "other", "5 files"),
    ],
)
def test_number_has_the_form(validator, language, form, source):
    assert make(validator, form, language).source == source


def test_text_without_the_number_is_used_only_for_one(validator):
    texts = {"one": "One file", "other": "{count} files"}

    assert make(validator, "one", "fi", texts).source == "One file"
    assert make(validator, "one", "ru", texts).source == "21 files"


def test_number_that_is_in_the_text_is_not_used(validator):
    texts = {"one": "{count} file of 5", "other": "{count} files of 5"}
    assert make(validator, "other", "fi", texts).source == "6 files of 5"


@pytest.mark.parametrize(
    "number, translation, expected",
    [
        ("5", "5 tiedostoa", "{count} tiedostoa"),
        ("5", "Löytyi 5.", "Löytyi {count}."),
        ("5", "٥ ملفات", "{count} ملفات"),
        ("1.5", "1,5 pliku", "{count} pliku"),
        ("1000000", "1 000 000 de fichiers", "{count} de fichiers"),
        ("1000000", "1.000.000 files", "{count} files"),
        ("5", "15 tiedostoa", None),
        ("5", "1,5 tiedostoa", None),
        ("5", "viisi tiedostoa", None),
        ("5", "5 tiedostoa, 5", None),
        ("5", "5", None),
    ],
)
def test_number_is_changed_back(validator, number, translation, expected):
    assert make(validator, "other", "fi").restore(number, translation) == expected


def test_form_of_one_number_can_be_without_it(validator):
    assert make(validator, "two", "ar").restore("2", "ملفان") == "ملفان"
    assert make(validator, "one", "ru").restore("21", "файл") is None


def test_plurals_of_a_file():
    assert find_plurals(
        {
            "files.one": "{count} file",
            "files.other": "{count} files",
            "menu.one": "One",
            "menu.other": "Other",
            "alone.other": "{count} days",
        }
    ) == {"files": TEXTS}


def test_language_gets_its_own_forms(validator):
    keys = {"title": "Files", "files.one": TEXTS["one"], "files.other": TEXTS["other"]}

    def plan(language):
        english, target = get_rules(validator, "en"), get_rules(validator, language)
        return list(plan_texts(keys, {"files": TEXTS}, english, target)[0])

    assert plan("ja") == ["title", "files.other"]
    assert plan("pl") == ["title", *POLISH]


# ----------------------------------------------------------------------
# ui_plural()
# ----------------------------------------------------------------------


def test_each_form_is_translated_when_it_is_needed(make_engine, service, tmp_path):
    engine = make_engine()

    shown = [show(engine, count) for count in (1, 3, 5, 22, 25)]

    assert shown == ["1 plik", "3 pliki", "5 plików", "22 pliki", "25 plików"]
    assert service.sent == ["1 file", "22 files", "5 files"]
    assert read(tmp_path, "pol") == {
        key: POLISH[key] for key in ("files.one", "files.few", "files.many")
    }


def test_language_of_the_code(make_engine, service):
    engine = make_engine("en")
    assert [show(engine, count) for count in (1, 2)] == ["1 file", "2 files"]
    assert not service.sent


def test_code_can_be_in_another_language(make_engine, service):
    service.answer = lambda text: text.replace("plik", "file")
    texts = {
        "one": "{count} plik",
        "few": "{count} pliki",
        "many": "{count} plików",
        "other": "{count} pliku",
    }
    engine = make_engine("en", base="pl")
    engine.ui_plural("files", 1, **texts)
    engine.ui_plural("files", 2, **texts)

    assert service.sent == ["1 plik", "5 plików"]


def test_lost_number_is_tried_with_another(make_engine, service):
    service.answer = lambda text: {"6 files": "6 plików"}.get(text, "pliki")

    assert show(make_engine(), 5) == "5 plików"
    assert service.sent == ["5 files", "6 files"]


def test_lost_number_is_not_saved(make_engine, service, tmp_path):
    service.answer = lambda _: "pliki"
    engine = make_engine()

    assert [show(engine, 5), show(engine, 5)] == ["5 files", "5 files"]
    assert len(service.sent) == 3
    assert read(tmp_path, "pol") == {}


def test_own_form_other_is_better_than_another_language(
    make_engine, service, tmp_path
):
    write(tmp_path, "pol", {"files.other": "{count} pliku"})
    service.answer = lambda _: None

    assert show(make_engine(), 3) == "3 pliku"


def test_fallback_has_the_form_of_its_own_language(make_engine, service, tmp_path):
    write(tmp_path, "eng", {"files.one": "{count} doc", "files.other": "{count} docs"})
    service.answer = lambda _: None
    engine = make_engine("ru")

    assert [show(engine, count) for count in (1, 21)] == ["1 doc", "21 docs"]


def test_without_translation_the_english_is_right(make_engine, service, tmp_path):
    engine = make_engine("ru", m_translation_enabled=False)

    for _ in range(2):
        assert [show(engine, n) for n in (1, 21, 3)] == ["1 file", "21 files", "3 files"]

    assert set(read(tmp_path, "rus")) == {"files.one", "files.few"}


def test_correction_of_the_user_is_kept(make_engine, service, tmp_path):
    write(tmp_path, "pol", {"files.few": "{count} dokumenty"})
    assert show(make_engine(), 3) == "3 dokumenty"
    assert not service.sent


def test_wrong_arguments(make_engine):
    with pytest.raises(TypeError):
        make_engine().ui_plural("files", 1.5, **TEXTS)

    with pytest.raises(ValueError, match="other"):
        make_engine().ui_plural("files", 1, one="{count} file", other="")


# ----------------------------------------------------------------------
# Before the program starts
# ----------------------------------------------------------------------


def test_preload_translates_all_forms(make_engine, service, source, tmp_path):
    engine = make_engine()
    events = list(engine.preload(source_path=source))

    assert read(tmp_path, "pol") == POLISH
    assert set(read(tmp_path, "eng")) == {"files.one", "files.other"}
    assert (events[-1].translated, events[-1].missing) == (4, 0)

    service.sent.clear()
    assert show(engine, 104) == "104 pliki"
    list(make_engine().preload(source_path=source))
    assert not service.sent


def test_preload_tells_what_is_missing(make_engine, service, source):
    def answer(_):
        raise NoServiceAnsweredError("down")

    service.answer = answer
    assert list(make_engine().preload(source_path=source))[-1].missing == 4


def test_unchanged_forms_are_translated(make_engine, service, source, tmp_path):
    show(make_engine(m_translation_enabled=False), 3)
    list(make_engine().preload(source_path=source, translate_unchanged=True))

    assert read(tmp_path, "pol") == POLISH


@pytest.mark.parametrize("use_sync", [True, False])
def test_forms_are_found_in_the_file(make_engine, service, tmp_path, use_sync):
    write(tmp_path, "eng", {"files.one": TEXTS["one"], "files.other": TEXTS["other"]})
    engine = make_engine()

    if use_sync:
        engine.sync()
    else:
        list(engine.preload(include_base_file=True))

    assert read(tmp_path, "pol") == POLISH


def test_gui_preload(service, source, tmp_path, monkeypatch):
    module = importlib.import_module("shl.gui.preload")
    monkeypatch.setattr(module, "translate_text", service)
    monkeypatch.setattr(
        module.Paths, "app_lang_file", lambda *_: tmp_path / "locales" / "pol.json"
    )
    monkeypatch.setattr(module.Paths, "ensure_all", lambda _: None)
    list(module.preload(source, "app", "pl", "en"))

    assert read(tmp_path, "pol") == POLISH


# ----------------------------------------------------------------------
# The source code, the check and the audit
# ----------------------------------------------------------------------


def test_scanner_finds_the_forms(source):
    results = list(scan_tree(source))

    assert merge_keys(results) == {
        "files.one": "{count} file",
        "files.other": "{count} files",
    }
    assert merge_plurals(results) == {"files": TEXTS}


@pytest.mark.parametrize(
    "call",
    [
        'ui_plural(key, n, one="a", other="b")',
        'ui_plural("files", n, one="a")',
        'ui_plural("files", n, one=text, other="b")',
    ],
)
def test_scanner_tells_what_it_cannot_read(tmp_path, call):
    path = tmp_path / "app.py"
    path.write_text(call)
    result = scan_file(path)

    assert not result.keys
    assert len(result.dynamic) == 1


def test_check_knows_the_forms_of_a_language(source, tmp_path):
    write(tmp_path, "eng", {"files.one": TEXTS["one"], "files.other": TEXTS["other"]})
    write(tmp_path, "pol", {"files.one": "{count} plik", "files.few": "{count} pliki"})
    write(tmp_path, "jpn", {"files.other": "{count} 個"})
    results = list(scan_tree(source))
    report = check_locales(
        merge_keys(results), tmp_path / "locales", "en", merge_plurals(results)
    )
    coverage = report.language_coverage

    assert not report.has_issues
    assert (coverage["pol"].total_keys, coverage["pol"].missing) == (4, 2)
    assert coverage["pol"].stale == 0
    assert coverage["jpn"].missing == 0


def test_audit_finds_the_original_of_a_form(source, tmp_path):
    write(tmp_path, "pol", POLISH)
    found = collect_texts(tmp_path / "locales", "en", source_path=source)

    assert not found.without_original
    assert {text.key: text.text for text in found.languages["pol"]} == {
        "files.one": "{count} file",
        "files.few": "{count} files",
        "files.many": "{count} files",
        "files.other": "{count} files",
    }


def test_audit_knows_the_service(validator, monkeypatch):
    saved = []
    monkeypatch.setattr("shl.plurals.get_translation_service", lambda *_: "deepl")
    monkeypatch.setattr(
        "shl.plurals.save_translation_service", lambda *args: saved.append(args)
    )
    make(validator, "few", "pl").translate(to_polish, "en", "pl")

    assert saved == [("{count} files", "{count} pliki", "pl", "en", "deepl")]
