"""A service must not be able to add markup to a text.

Anyone can add texts to MyMemory and run a LibreTranslate server.
"""

import time

import pytest

from shl.engine.translation import router
from shl.engine.translation.exceptions import NoTranslationError
from shl.engine.translation.html import clean_plain_text
from shl.engine.translation.metadata import TranslationRequest

LINK = '<a href="https://evil.example" title="a>b">Tallenna</a>'


def translate(text, answer, html_policy=False):
    return router._translate_with_processor(
        TranslationRequest(text=text, source_lang="en", target_lang="fi"),
        lambda _: answer,
        html_policy,
    )


@pytest.mark.parametrize("html_policy", [False, True, None])
@pytest.mark.parametrize(
    "answer",
    [
        LINK,
        LINK.replace("<", "&lt;").replace(">", "&gt;"),
        LINK.replace("<", "&#60;").replace(">", "&#x3e;"),
        LINK.replace("<", "&amp;lt;").replace(">", "&amp;amp;gt;"),
        "<script>location='//evil'</script>Tallenna",
        "&lt;SCRIPT&gt;alert(1)&lt;/script &gt;Tallenna",
        "<style>*{display:none}</style>Tallenna",
        "<!-- <b> -->Tallenna",
        # Removing the inner tags makes new ones.
        "<<i>b>Tallenna<</i>/b>",
        '<x id="803"/>Tallenna<img src=x onerror=alert(1)>',
    ],
)
def test_markup_is_removed_from_a_plain_text(answer, html_policy):
    assert translate("Save", answer, html_policy) == "Tallenna"


@pytest.mark.parametrize(
    "answer",
    [
        "<script>location='//evil'</script>",
        "&lt;img src=x&gt;",
        # Browsers accept a tag without its end.
        "Tallenna <img src=x onerror=alert(1) ",
        "Tallenna &lt;script src=//evil",
    ],
)
def test_answer_without_a_text_is_refused(answer):
    with pytest.raises(NoTranslationError):
        translate("Save", answer)


@pytest.mark.parametrize("answer", [LINK, LINK.replace("<", "&lt;")])
def test_markup_is_refused_inside_html(answer):
    with pytest.raises(NoTranslationError):
        translate("<b>Save</b>", answer)


@pytest.mark.parametrize(
    "original, answer, expected",
    [
        ("Save", "c&apos;hemmoù &amp; &quot;x&quot;", "c'hemmoù & \"x\""),
        ("Check", "Tarkista.&#x09;", "Tarkista."),
        ("Two lines", "Kaksi<br>riviä", "Kaksi riviä"),
        ("a < b", "a &lt; b", "a < b"),
        ("Size 5 > 3", "Koko 5 > 3", "Koko 5 > 3"),
        ("Size", "Koko &koon &unknown;", "Koko &koon &unknown;"),
        ("Hello {name}", "Hei {name}", "Hei {name}"),
        ("<b>Save</b>", "c&#39;hemmoù", "<b>c&#39;hemmoù</b>"),
    ],
)
def test_text_itself_is_kept(original, answer, expected):
    assert router._translate_with_processor(
        TranslationRequest(text=original, source_lang="en", target_lang="fi"),
        lambda request: answer.replace("{name}", request.text.split()[-1]),
        False,
    ) == expected


def test_markup_of_the_original_is_kept():
    answer = "<b>Tallenna</b> &amp; sulje"
    assert translate("<b>Save</b> &amp; close", answer, True) == answer


@pytest.mark.parametrize(
    "answer",
    [
        "<a" * 50000,
        '<a "' * 50000,
        "<!--" * 50000,
        "<script>" * 50000,
        "<" * 50000 + "i>" * 50000,
        "&" + "amp;" * 50000 + "lt;b>",
    ],
)
def test_hostile_answer_does_not_take_long(answer):
    start = time.perf_counter()
    clean_plain_text(answer)
    assert time.perf_counter() - start < 2
