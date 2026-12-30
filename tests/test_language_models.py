"""Translation with language models. Nothing is sent to the services."""

import json

import pytest

from shl.config.policy_manager import DEFAULT_MODELS_PATH, ConfigManager
from shl.engine import LocalizationEngine, core
from shl.engine.translation import (
    add_translation,
    keep_word,
    router,
    set_usage_limit,
    translate_text_with_metadata,
)
from shl.engine.translation.cache import TranslationCache
from shl.engine.translation.exceptions import (
    LanguageNotSupportedError,
    NoServiceAnsweredError,
    ServiceUnavailableError,
)
from shl.engine.translation.language_models import cloud, services, translator
from shl.engine.translation.language_models.translator import describe_language
from shl.engine.translation.metadata import TranslationRequest
from shl.utils.safe_http_common import SafeHTTPError

KEY = "secret-key-123"
WORDS = {"Open": "Avaa", "Save": "Tallenna", "Print": "Tulosta", "Close": "Sulje"}


class Gemini:
    """Answers like the service."""

    def __init__(self):
        self.questions = []
        self.problems = []
        self.words = dict(WORDS)
        self.models = []

    def __call__(self, url, headers, question=None, timeout=10):
        # A comparison would show the key of the user if it were in use.
        if headers["x-goog-api-key"] != KEY:
            pytest.fail("The key is not the one of the test", pytrace=False)

        data = json.loads(question["contents"][0]["parts"][0]["text"])
        self.questions.append(data)
        self.models.append(url.split("/")[-1].split(":")[0])
        self.timeout = timeout

        if self.problems:
            problem = self.problems.pop(0)
            if problem:
                raise problem

        results = [
            {
                "number": text["number"],
                "meaning": "x",
                "translation": self.words.get(text["text"], f"fi {text['text']}"),
            }
            for text in data["texts"]
        ]
        answer = json.dumps({"results": results})
        return {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}
            ],
            "usageMetadata": {"totalTokenCount": 100},
        }

    @property
    def sizes(self):
        return [len(question["texts"]) for question in self.questions]


def busy():
    return SafeHTTPError(
        "busy", kind="http_status", status_code=503, response_body="High demand."
    )


class NoMemory:
    def search_translation(self, **_):
        return None

    def store_translation(self, **_):
        return None


@pytest.fixture
def gemini(monkeypatch):
    service = Gemini()
    monkeypatch.setattr(cloud, "safe_json_request", service)
    return service


@pytest.fixture
def use(tmp_path, monkeypatch, gemini):
    """Put settings in use as the policy file."""
    # The .env file of the user must not replace the key of the test.
    monkeypatch.setattr(core, "load_shl_env", lambda: None)
    monkeypatch.setattr(core, "_get_shared_policy", lambda: None)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setattr(services.time, "sleep", lambda _: None)
    monkeypatch.setattr(router.time, "sleep", lambda _: None)
    monkeypatch.setattr(router, "_memory_manager", NoMemory())
    monkeypatch.setattr(router, "_translation_cache", TranslationCache(persist=False))
    monkeypatch.setattr(translator, "_newest", {})
    opened = []

    def start(providers=None, **changes):
        path = tmp_path / "policy.json"
        section = {"enabled": True, "model": "small", "retry_delay": 0, **changes}
        path.write_text(
            json.dumps(
                {
                    "providers": providers or {},
                    "language_models": {"Gemini": section},
                }
            )
        )
        policy = ConfigManager(path, env_path=None)
        opened.append(policy)
        monkeypatch.setattr(router, "_policy", policy)
        monkeypatch.setattr(router, "_USE_POLICY", True)
        return policy

    yield start

    for policy in opened:
        policy.close()


def translate(text="Open", **options):
    return translate_text_with_metadata(text, "fi", "en", **options)


def make_program(folder, texts):
    source = folder / "src"
    source.mkdir()
    (source / "app.py").write_text(
        "".join(f"ui_text({text!r}, {text!r}, context='About {i}')\n"
                for i, text in enumerate(texts))
    )
    engine = LocalizationEngine(
        base_lang="en", ui_folder=str(folder / "ui"), template_folder=str(folder / "t")
    )
    return engine, source


# ---------------------------------------------------------------------------
# One text
# ---------------------------------------------------------------------------


def test_model_translates_a_text(use, gemini):
    use()
    result = translate(
        request=TranslationRequest(
            "Open", "en", "fi", context="A button.", formality="formal"
        )
    )

    assert (result.translated_text, result.source) == ("Avaa", "gemini")
    (question,) = gemini.questions
    assert question["source_language"] == "English (en-Latn-US)"
    assert question["target_language"] == "Finnish (fi-Latn-FI)"
    assert question["texts"] == [
        {"number": 1, "text": "Open", "context": "A button.", "formality": "formal"}
    ]


def test_translation_is_saved(use, gemini):
    use()
    translate()

    assert translate().source == "cache"
    assert len(gemini.questions) == 1


def test_model_is_used_only_when_it_is_on(use, gemini):
    use(enabled=False)

    with pytest.raises(NoServiceAnsweredError):
        translate()

    assert gemini.questions == []


def test_model_without_its_key_is_not_used(use, monkeypatch):
    use()
    monkeypatch.delenv("GEMINI_API_KEY")

    assert router.get_provider_priority("fi", "en") == []


def test_missing_model_is_told(use, gemini, caplog):
    use(model="")

    with pytest.raises(NoServiceAnsweredError):
        translate()

    assert "language_models.Gemini.model must be the name" in caplog.text
    assert gemini.questions == []


def test_priority_is_shared_with_the_services(use):
    providers = {
        "Local": {"enabled": True, "priority": 1},
        "MyMemory": {"enabled": True, "priority": 20},
    }
    use(providers)

    assert router.get_provider_priority("fi", "en") == ["local", "gemini", "mymemory"]


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Hello, {name}!", "Hei!"),
        ("Hello, {name}!", "Hei, {nimi}!"),
        ("Open", "<b>Avaa</b>"),
        ("Open", "&lt;script&gt;"),
        ("Click <b>Save</b>", "Napsauta Tallenna"),
        ("Open", "Avaa\x1b[31m"),
        ("Open", " "),
    ],
)
def test_broken_translation_is_not_accepted(use, gemini, text, answer):
    use()
    gemini.words[text] = answer

    with pytest.raises(ServiceUnavailableError):
        translate(text)


@pytest.mark.parametrize(
    ("language", "answer"),
    [
        ("fa", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"),
        ("si", "\u0dc1\u0dca\u200d\u0dbb\u0dd3"),
        ("fr", "Enregistrer\u00a0:"),
        ("fr", "Vraiment\u202f?"),
        ("he", "\u05e9\u05de\u05d9\u05e8\u05d4\u200f"),
        ("km", "\u179a\u1780\u17d2\u179f\u17b6\u200b\u1791\u17bb\u1780"),
    ],
)
def test_invisible_characters_that_a_language_needs_are_kept(
    use, gemini, language, answer
):
    use()
    gemini.words["Save"] = answer

    assert translate_text_with_metadata("Save", language, "en").translated_text == answer


@pytest.mark.parametrize(
    "character", ["\x1b", "\x00", "\n", "\u2028", "\u202e", "\u2066", "\ue000"]
)
def test_control_characters_are_not_accepted(use, gemini, character):
    use()
    gemini.words["Save"] = f"Tal{character}lenna"

    with pytest.raises(ServiceUnavailableError):
        translate("Save")


def test_placeholders_and_tags_are_sent_as_they_are(use, gemini):
    use()
    text = "<b>{count}</b> files"
    gemini.words[text] = "<b>{count}</b> tiedostoa"

    assert translate(text).translated_text == "<b>{count}</b> tiedostoa"
    assert gemini.questions[0]["texts"][0]["text"] == text


def test_word_of_the_glossary_is_kept(use, gemini):
    use()
    keep_word("Nimbus")
    gemini.words["Open Nimbus"] = "Avaa pilvi"

    with pytest.raises(ServiceUnavailableError):
        translate("Open Nimbus")

    assert gemini.questions[0]["texts"][0]["keep"] == ["Nimbus"]


def add_branch(translation="Haara"):
    add_translation("Branch", translation, "fi", "en")


def test_model_gets_the_translated_words_of_the_text(use, gemini):
    use()
    add_branch()
    add_translation("Save", "Tallenna", "fi", "en")
    add_translation("Branch", "Gren", "sv", "en")
    translate("Create a new branch")

    assert gemini.questions[0]["texts"][0]["glossary"] == {"Branch": "Haara"}


def test_words_of_the_request_are_stronger_than_the_glossary(use, gemini):
    use()
    add_branch()
    text = "Create a new branch"
    words = {"Branch": "Oksa", "New": "Uusi"}
    translate(text, request=TranslationRequest(text, "en", "fi", glossary=words))

    assert gemini.questions[0]["texts"][0]["glossary"] == words


def test_new_translated_word_replaces_the_saved_translation_of_a_model(use, gemini):
    use()
    text = "Create a new branch"
    translate(text)
    assert translate(text).source == "cache"

    add_branch()
    assert translate(text).source == "gemini"
    assert translate(text).source == "cache"

    add_branch("Oksa")
    assert translate(text).source == "gemini"
    assert len(gemini.questions) == 3


def test_translated_words_do_not_concern_the_other_services(use, gemini, monkeypatch):
    use(providers={"LibreTranslate": {"enabled": True, "priority": 1}}, priority=2)
    sent = []

    class Adapter:
        def __init__(self, **_):
            pass

        def translate(self, request):
            sent.append(request.glossary)
            return "Luo uusi oksa"

    monkeypatch.setattr(router, "LibreTranslateAdapter", Adapter)
    monkeypatch.setattr(
        router, "_require_provider_codes", lambda request, *_: ("en", "fi")
    )
    text = "Create a new branch"
    assert translate(text).source == "libretranslate"
    add_branch()

    # The service would give the same answer, so it is not asked again.
    assert translate(text).source == "cache"

    translate("Delete the branch")
    assert sent == [None, None]
    assert not gemini.questions


def test_group_gets_the_translated_words(use, gemini, tmp_path):
    use()
    translate("Delete the branch")
    add_branch()
    engine, source = make_program(tmp_path, ["Open", "Delete the branch"])
    [*engine.translate_to("fi", source)]
    words = [text.get("glossary") for text in gemini.questions[-1]["texts"]]

    assert words == [None, {"Branch": "Haara"}]


def test_corrected_translation_is_used_with_the_translated_words(use, gemini):
    use()
    add_branch()
    text = "Create a new branch"
    old = translate(text).translated_text
    router.replace_translation(text, old, "Luo uusi haara", "fi", "en")

    assert translate(text).translated_text == "Luo uusi haara"
    assert len(gemini.questions) == 1


def test_same_word_is_accepted_when_no_other_service_is_on(use, gemini):
    use()
    gemini.words["Radio"] = "Radio"

    assert translate("Radio").translated_text == "Radio"


def test_limit_of_the_user_stops_the_use(use, gemini):
    use()
    set_usage_limit("gemini", "month", 100)
    translate("Open")

    with pytest.raises(NoServiceAnsweredError):
        translate("Save")

    assert len(gemini.questions) == 1


def test_wrong_language_is_told(use):
    use()

    with pytest.raises(LanguageNotSupportedError):
        translate_text_with_metadata("Open", "xx", "en")


def test_one_text_does_not_wait_longer_than_the_total_time(use, gemini):
    use(timeout=500)
    translate(total_timeout=20)

    assert gemini.timeout <= 20


def test_newest_model_is_asked_once(use, gemini, monkeypatch):
    use(model="big-*")
    asked = []

    def find(settings):
        asked.append(settings.model)
        return "big-2"

    monkeypatch.setattr(translator, "find_model", find)
    translate("Open")
    translate("Save")

    assert asked == ["big-*"]
    assert gemini.models == ["big-2", "big-2"]


@pytest.mark.parametrize(
    ("language", "name"),
    [
        ("fin", "Finnish (fi-Latn-FI)"),
        ("zh-Hant", "Chinese (zh-Hant)"),
        ("pt-PT", "Portuguese (pt-PT)"),
    ],
)
def test_model_gets_the_script_and_the_region(language, name):
    assert describe_language(language) == name


# ---------------------------------------------------------------------------
# A whole program
# ---------------------------------------------------------------------------


def test_program_is_translated_in_groups(use, gemini, tmp_path):
    use(group_size=3)
    engine, source = make_program(tmp_path, [*WORDS, "Help"])
    last = [*engine.translate_to("fi", source)][-1]

    assert gemini.sizes == [3, 2]
    assert gemini.questions[0]["texts"][1]["context"] == "About 1"
    assert last.missing == 0
    assert engine.ui_text("Close") == "Sulje"


def test_text_that_failed_in_a_group_is_tried_alone(use, gemini, tmp_path):
    use()
    gemini.words["Hi {name}"] = "Hei"
    engine, source = make_program(tmp_path, ["Open", "Hi {name}", "Save"])
    last = [*engine.translate_to("fi", source)][-1]

    assert gemini.sizes == [3, 1]
    assert last.missing == 1
    assert engine.ui_text("Save") == "Tallenna"


def test_saved_translations_are_not_sent_in_a_group(use, gemini, tmp_path):
    use()
    translate("Open", request=TranslationRequest("Open", "en", "fi", context="About 0"))
    engine, source = make_program(tmp_path, WORDS)
    [*engine.translate_to("fi", source)]

    assert gemini.sizes == [1, 3]


def test_groups_continue_when_the_model_answers_again(use, gemini, tmp_path):
    use(retry=2)
    gemini.problems = [busy(), busy()]
    engine, source = make_program(tmp_path, WORDS)
    last = [*engine.translate_to("fi", source)][-1]

    # The group is tried twice, one text succeeds, and the rest are a group.
    assert gemini.sizes == [4, 4, 1, 3]
    assert last.missing == 0


def test_translating_stops_when_the_model_does_not_answer(use, gemini, tmp_path):
    use(retry=1)
    gemini.problems = [busy() for _ in range(20)]
    engine, source = make_program(tmp_path, WORDS)
    last = [*engine.translate_to("fi", source)][-1]

    assert last.problem == "no_answer"
    assert gemini.sizes == [4, 1, 1]


def test_model_translates_groups_after_a_service_that_cannot(
    use, gemini, tmp_path, monkeypatch
):
    """DeepL is the first, but it does not have the language."""
    monkeypatch.setenv("DEEPL_API_KEY", "x")
    monkeypatch.setattr(
        router._deepl_registry, "is_pair_supported", lambda *_: False
    )
    use({"DeepL": {"enabled": True, "priority": 1}})
    engine, source = make_program(tmp_path, WORDS)
    last = [*engine.translate_to("fi", source)][-1]

    assert gemini.sizes == [1, 3]
    assert last.missing == 0


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_new_policy_file_has_the_models_turned_off(tmp_path):
    with ConfigManager(tmp_path / "policy.json", env_path=None) as policy:
        section = policy.get_value("language_models")
        assert section == json.loads(DEFAULT_MODELS_PATH.read_text("utf-8"))
        assert section.keys() == services.SERVICES.keys()
        assert not any(values["enabled"] for values in section.values())
        assert not any(values["model"] for values in section.values())


def test_settings_that_are_not_given_have_default_values(use):
    policy = use()

    assert policy.get_provider("Gemini")["requires_env"] == ["GEMINI_API_KEY"]
    assert router.get_provider_timeout("gemini") == 60


def test_timeout_and_retries_of_a_service_come_from_the_policy(use):
    use({"DeepL": {"enabled": True, "timeout": 7, "retry": 4, "retry_delay": 3}})

    assert router.get_provider_timeout("deepl") == 7
    assert router.get_provider_retry("deepl") == 4
    assert router.get_provider_retry_delay("deepl") == 3


@pytest.mark.parametrize("section", ["wrong", {"Gemini": "wrong"}, {"Other": {}}])
def test_wrong_section_does_not_stop_the_services(tmp_path, section):
    path = tmp_path / "policy.json"
    providers = {"Local": {"enabled": True, "priority": 1}}
    path.write_text(json.dumps({"providers": providers, "language_models": section}))

    with ConfigManager(path, env_path=None) as policy:
        assert policy.get_available_providers() == ["Local"]
