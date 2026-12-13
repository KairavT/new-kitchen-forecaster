"""The branches ordinary use rarely reaches: missing files, odd inputs, options left at default."""

import hashlib
import io

from new_kitchen import data


def test_download_fetches_a_missing_file_once(tmp_path, monkeypatch):
    calls = []

    def fake_open(url, **_):
        calls.append(url)
        return io.BytesIO(b"sales")

    monkeypatch.setattr(data.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(data, "FILES", {"a.csv": hashlib.sha256(b"sales").hexdigest()})
    data.download(tmp_path / "new")
    data.download(tmp_path / "new")
    assert (tmp_path / "new" / "a.csv").read_bytes() == b"sales"
    assert calls == [data.URL + "a.csv"]
