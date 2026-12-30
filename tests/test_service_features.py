"""What the services can do. The values must have a source in the documentation."""

from pathlib import Path

import pytest

from shl.config.provider_capabilities import (
    PROVIDER_ALLOW,
    PROVIDER_CAPABILITIES,
    PROVIDER_DENY,
    SHL_WHITELIST,
)

GUIDE = Path(__file__).parents[1] / "docs/en/development/service_features.md"


def read_guide():
    lines = GUIDE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| Service | html"))
    _, *names = [cell.strip() for cell in lines[start].strip("|").split("|")]
    table = {}

    for line in lines[start + 2 :]:
        if not line:
            break

        service, *values = [cell.strip() for cell in line.strip("|").split("|")]
        assert set(values) <= {"yes", "no"}
        table[service] = {
            name: value == "yes" for name, value in zip(names, values, strict=True)
        }

    return table


def test_guide_has_the_same_values():
    assert read_guide() == PROVIDER_CAPABILITIES


@pytest.mark.parametrize("service", PROVIDER_CAPABILITIES)
def test_source_is_told(service):
    text = GUIDE.read_text(encoding="utf-8")
    sources = text[text.index("## Sources and notes") :]
    assert any(
        service in line and "](https://" in line for line in sources.splitlines()
    )


@pytest.mark.parametrize("table", [PROVIDER_ALLOW, SHL_WHITELIST])
def test_only_a_real_feature_is_allowed(table):
    """SHL does itself only what the service cannot do."""
    for service, features in table.items():
        for feature, on in features.items():
            if on:
                assert PROVIDER_CAPABILITIES[service][feature] is (
                    table is PROVIDER_ALLOW
                ), (service, feature)


def test_nothing_is_both_allowed_and_denied():
    for service, features in PROVIDER_ALLOW.items():
        for feature, on in features.items():
            assert not (on and PROVIDER_DENY[service][feature]), (service, feature)


def test_programs_of_libretranslate_are_the_same():
    libre = PROVIDER_CAPABILITIES["LibreTranslate"]
    assert PROVIDER_CAPABILITIES["LibreTranslateCommunity"] == libre
    assert PROVIDER_CAPABILITIES["Local"] == libre
