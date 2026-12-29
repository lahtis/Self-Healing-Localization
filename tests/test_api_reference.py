"""The API reference must match the docstrings of the code."""

import importlib.util
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "api_reference.py"

spec = importlib.util.spec_from_file_location("api_reference", TOOL)
assert spec is not None and spec.loader is not None
api_reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api_reference)


def test_reference_is_up_to_date():
    saved = api_reference.API_FILE.read_text(encoding="utf-8")

    assert saved == api_reference.build(), "Run: python tools/api_reference.py"


def test_reference_does_not_depend_on_the_computer():
    text = api_reference.build()

    assert str(Path.home()) not in text
    assert "PosixPath" not in text
    assert " at 0x" not in text


def test_new_public_name_must_be_described(monkeypatch):
    monkeypatch.setattr(api_reference, "SECTIONS", api_reference.SECTIONS[1:])

    with pytest.raises(api_reference.DescriptionError, match="LocalizationEngine"):
        api_reference.check_names()


def test_every_parameter_must_be_described():
    def example(first, second=None):
        """Do something.

        Args:
            first: The first one.
        """

    with pytest.raises(api_reference.DescriptionError, match="second"):
        api_reference.describe("example", example)


def test_removed_parameter_must_not_be_described():
    def example(first):
        """Do something.

        Args:
            first: The first one.
            removed: It does not exist.
        """

    with pytest.raises(api_reference.DescriptionError, match="removed"):
        api_reference.describe("example", example)


def test_method_must_have_a_docstring():
    class Example:
        def method(self):
            pass

    with pytest.raises(api_reference.DescriptionError, match="Example.method"):
        api_reference.method_table(Example)


def test_check_tells_when_the_file_is_old(monkeypatch, tmp_path, capsys):
    old = tmp_path / "api.md"
    old.write_text("old", encoding="utf-8")
    monkeypatch.setattr(api_reference, "API_FILE", old)

    assert api_reference.main(["--check"]) == 1
    assert "python tools/api_reference.py" in capsys.readouterr().out
    assert old.read_text(encoding="utf-8") == "old"

    assert api_reference.main([]) == 0
    assert api_reference.main(["--check"]) == 0
