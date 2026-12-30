"""Detecting a language with Local, LibreTranslate and LibreTranslateCommunity."""

import io
import json

import pytest

from shl.config.policy_manager import ConfigManager
from shl.engine.language_detection import detection_router, provider_cache
from shl.engine.language_detection.providers import libretranslate
from shl.engine.language_detection.providers.libretranslate import (
    MAX_CHARACTERS,
    SERVERS,
    LibreTranslateDetector,
    fetch_languages,
)
from shl.engine.translation.providers.libretranslate import urlopen
from shl.utils.safe_http_common import SafeHTTPError
from shl.utils.safe_local_http import safe_local_urlopen

ONE, TWO = "https://one.example", "https://two.example"


class Response(io.BytesIO):
    """The answer of a server."""

    def __init__(self, body):
        super().__init__(body)
        self.status = 200
        self.headers = {}


@pytest.fixture
def serve(monkeypatch):
    """Answer as the servers of a service. An answer can be an error."""

    def start(service, answers):
        requests = []

        def answer(request, timeout):
            address, _, path = request.full_url.rpartition("/")
            body = json.loads(request.data) if request.data else None
            requests.append((address, path, body))
            found = answers[address]

            if isinstance(found, Exception):
                raise found

            return Response(json.dumps(found).encode())

        monkeypatch.setitem(
            SERVERS,
            service,
            SERVERS[service]._replace(
                get_addresses=lambda: list(answers), urlopen=answer
            ),
        )
        return requests

    return start


def found(language="fi", score=90.0):
    return [{"language": language, "confidence": score}]


@pytest.mark.parametrize("service", SERVERS)
def test_language_is_detected(serve, monkeypatch, service):
    monkeypatch.delenv(SERVERS[service].key_name, raising=False)
    requests = serve(service, {ONE: found("zh-Hans")})
    [result] = LibreTranslateDetector(service).detect("Tallenna")

    assert (result.language, result.score) == ("zh-hans", 90)
    assert result.provider == service.lower()
    assert requests == [(ONE, "detect", {"q": "Tallenna"})]


@pytest.mark.parametrize("service", SERVERS)
def test_key_of_the_service_is_sent(serve, monkeypatch, service):
    monkeypatch.setenv(SERVERS[service].key_name, " secret ")
    requests = serve(service, {ONE: found()})
    LibreTranslateDetector(service).detect("Tallenna")
    assert requests[0][2]["api_key"] == "secret"


@pytest.mark.parametrize(
    ("score", "min_score", "count"), [(0, 0, 0), (19, 20, 0), (20, 20, 1), (4, 0, 1)]
)
def test_uncertain_answer_is_left_out(serve, score, min_score, count):
    """The server says "en" with the score 0 when it does not know."""
    serve("Local", {ONE: found("en", score)})
    results = LibreTranslateDetector("Local", min_score).detect("Hei")
    assert len(results) == count


def test_only_the_beginning_of_a_long_text_is_sent(serve):
    requests = serve("Local", {ONE: found()})
    LibreTranslateDetector("Local").detect("a" * (MAX_CHARACTERS + 1))
    assert len(requests[0][2]["q"]) == MAX_CHARACTERS


@pytest.mark.parametrize(
    "broken",
    [SafeHTTPError("Too many", kind="http", status_code=429), {"error": "x"}, ["x"]],
)
def test_next_server_is_asked_if_one_does_not_answer(serve, broken):
    requests = serve("LibreTranslateCommunity", {ONE: broken, TWO: found()})
    [result] = LibreTranslateDetector("LibreTranslateCommunity").detect("Tallenna")
    assert result.language == "fi"
    assert [address for address, _, _ in requests] == [ONE, TWO]


def test_uncertain_answer_is_not_asked_from_the_next_server(serve):
    requests = serve("LibreTranslateCommunity", {ONE: found(score=5), TWO: found()})
    assert not LibreTranslateDetector("LibreTranslateCommunity", 20).detect("Hei")
    assert len(requests) == 1


def test_error_is_raised_if_no_server_answers(serve):
    serve("Local", {ONE: OSError("off")})
    with pytest.raises(OSError, match="off"):
        LibreTranslateDetector("Local").detect("Tallenna")


def test_service_without_an_address_cannot_be_used(serve):
    serve("LibreTranslateCommunity", {})
    with pytest.raises(ValueError, match="no address"):
        LibreTranslateDetector("LibreTranslateCommunity")


def test_languages_of_all_servers_are_fetched(serve):
    serve(
        "LibreTranslateCommunity",
        {
            ONE: [{"code": "fi"}, {"code": "zh-Hans"}, "x"],
            TWO: [{"code": "sv"}],
            "https://off.example": OSError("off"),
        },
    )
    assert fetch_languages("LibreTranslateCommunity") == ["fi", "sv", "zh-hans"]
    source = provider_cache._sources()["libretranslatecommunity"]
    assert source.is_configured()
    assert source.fetch() == ["fi", "sv", "zh-hans"]


def test_texts_of_local_stay_on_this_computer():
    """Local cannot send a text elsewhere, whatever its address is."""
    assert SERVERS["Local"].urlopen is safe_local_urlopen
    assert SERVERS["LibreTranslate"].urlopen is urlopen
    assert libretranslate.urlopen is urlopen


def test_next_service_is_asked_after_an_uncertain_answer(
    serve, monkeypatch, tmp_path
):
    path = tmp_path / "policy.json"
    section = {
        "Local": {"enabled": True, "priority": 1},
        "LibreTranslateCommunity": {"enabled": True, "priority": 2},
    }
    path.write_text(json.dumps({"language_detection": section}))
    serve("Local", {ONE: found("pt", 10)})
    serve("LibreTranslateCommunity", {TWO: found("fi", 90)})
    monkeypatch.setattr(detection_router, "get_languages", lambda _: [])

    with ConfigManager(path, env_path=None) as policy:
        monkeypatch.setattr(detection_router, "_policy", policy)
        monkeypatch.setattr(detection_router, "_USE_POLICY", True)
        [result] = detection_router.detect_language("Hei")

    assert result.provider == "libretranslatecommunity"
