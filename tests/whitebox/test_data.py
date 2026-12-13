import pytest

from new_kitchen.data import download


def test_changed_file_is_refused(tmp_path):
    (tmp_path / "bakery_data.csv").write_text("not the data")
    with pytest.raises(ValueError, match="not the expected file"):
        download(tmp_path)
