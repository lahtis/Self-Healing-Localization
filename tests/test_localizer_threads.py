"""Several threads can use the same language files."""

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from shl.engine import core
from shl.engine.core import LocalizationEngine
from shl.engine.localizer import Localizer
from shl.engine.template_localizer import TemplateLocalizer

THREADS = 8
TIMES = 15


@pytest.fixture(autouse=True)
def switch_threads_often():
    """Make Python change the thread as often as it can."""
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(interval)


def run(work):
    """Run the work in all threads at once, and raise their errors."""
    start = threading.Barrier(THREADS)

    def loop(number):
        start.wait()
        for index in range(TIMES):
            work(number, index)

    with ThreadPoolExecutor(THREADS) as pool:
        for future in [pool.submit(loop, number) for number in range(THREADS)]:
            future.result()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(params=[Localizer, TemplateLocalizer])
def localizer(request, tmp_path):
    return request.param("fin", "eng", str(tmp_path))


def test_every_save_works(localizer, tmp_path, caplog):
    def work(number, index):
        key = f"{number} {index}"
        localizer[key] = "text"
        assert localizer.save()
        assert ("text" in localizer.values()) and localizer.items()

    run(work)

    [path] = tmp_path.iterdir()
    assert len(read(path)) == THREADS * TIMES
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_missing_text_is_created_once(localizer):
    created = []

    def work(number, index):
        created.append((index, localizer.get(str(index), str(number))))

    run(work)

    assert len(set(created)) == TIMES


def test_two_localizers_can_save_the_same_file(tmp_path):
    localizers = [
        Localizer("fin", "eng", str(tmp_path)) for _ in range(THREADS)
    ]

    run(lambda number, index: check(localizers[number].set_text("a", "b")))

    assert read(tmp_path / "fin.json") == {"a": "b"}
    assert len(list(tmp_path.iterdir())) == 1


def check(saved):
    assert saved


def test_text_added_during_a_language_change_is_not_lost(tmp_path):
    localizer = Localizer("fin", "eng", str(tmp_path))

    def work(number, index):
        if number == 0:
            localizer.set_language("swe" if index % 2 else "fin")
        else:
            localizer.set_text(f"{number} {index}", "text")

    run(work)

    saved = {**read(tmp_path / "fin.json"), **read(tmp_path / "swe.json")}
    assert len(saved) == (THREADS - 1) * TIMES


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """An engine whose language changes during the first translation."""
    engine = LocalizationEngine(
        "fin",
        "eng",
        ui_folder=str(tmp_path / "ui"),
        template_folder=str(tmp_path / "prompts"),
        config={"m_translation_enabled": True},
    )

    def translate(text, target_lang, **options):
        if engine.lang_code == "fin":
            thread = threading.Thread(target=engine.set_language, args=("swe",))
            thread.start()
            thread.join(5)
            assert not thread.is_alive()
        return f"[{target_lang}] {text}"

    monkeypatch.setattr(core, "translate_text", translate)
    return engine


def test_translation_is_not_saved_in_another_language(engine, tmp_path):
    engine.ui_text("open", "Open")

    assert read(tmp_path / "ui" / "swe.json") == {}
    assert engine.ui_text("open", "Open") == "[swe] Open"
    assert read(tmp_path / "ui" / "swe.json") == {"open": "[swe] Open"}


def test_preload_stops_when_the_language_changes(engine, tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "app.py").write_text('ui_text("a", "A")\nui_text("b", "B")\n')

    events = list(engine.preload(source_path=source))

    assert events[-1].missing == 2
    assert read(tmp_path / "ui" / "swe.json") == {}
    assert read(tmp_path / "ui" / "eng.json") == {"a": "A", "b": "B"}
