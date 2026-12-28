import logging

logging.basicConfig(level=logging.WARNING)

from shl.engine.translation.metadata import TranslationRequest
from shl.engine.translation.providers.deepl import DeepLAdapter

adapter = DeepLAdapter()  # Free key
req = TranslationRequest(
    text="Hello",
    source_lang="en",
    target_lang="fi",
    style_id="test-uuid",
)
# This prints a warning and performs a normal translation
result = adapter.translate(req)
print(result)
