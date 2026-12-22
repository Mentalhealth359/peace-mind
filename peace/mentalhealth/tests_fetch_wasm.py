"""tools/fetch_wasm.py（AIチャットの WASM を取ってくるスクリプト）のテスト。通信はしない。"""
import contextlib
import io
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from tools import fetch_wasm

CONTENTS = {'a.wasm': b'wasm', 'a.mjs': b'script'}
DIGESTS = {name: fetch_wasm.sha256_of(data) for name, data in CONTENTS.items()}


class FetchWasmTests(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.destination = Path(folder.name) / 'ort'

    def fetch(self, digests):
        def urlopen(url, timeout):
            return io.BytesIO(CONTENTS[url.rsplit('/', 1)[-1]])

        with (
            mock.patch.object(fetch_wasm, 'FILES', digests),
            mock.patch.object(fetch_wasm.urllib.request, 'urlopen', side_effect=urlopen) as opened,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            fetch_wasm.fetch_all(self.destination)
        return opened.call_count

    def test_downloads_into_empty_folder_and_skips_next_time(self):
        self.assertEqual(self.fetch(DIGESTS), 2)
        self.assertEqual((self.destination / 'a.wasm').read_bytes(), b'wasm')
        self.assertEqual(self.fetch(DIGESTS), 0)

    def test_replaces_broken_file(self):
        self.fetch(DIGESTS)
        (self.destination / 'a.wasm').write_bytes(b'broken')
        self.assertEqual(self.fetch(DIGESTS), 1)
        self.assertEqual((self.destination / 'a.wasm').read_bytes(), b'wasm')

    def test_stops_without_writing_anything_when_hash_differs(self):
        with self.assertRaises(fetch_wasm.HashMismatchError):
            self.fetch({**DIGESTS, 'a.wasm': '0' * 64})
        self.assertFalse(self.destination.exists())
