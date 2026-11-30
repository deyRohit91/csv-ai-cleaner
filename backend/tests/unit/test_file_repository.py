import pytest

from app.exceptions.data_errors import EncodingError
from app.repositories.contracts import DatasetFileStorage
from app.repositories.file_repository import FileRepository
from app.utils.encoding import detect_encoding, detect_encoding_file


def test_file_repository_implements_dataset_storage_contract(tmp_path):
    assert isinstance(FileRepository(tmp_path), DatasetFileStorage)


def test_read_csv_rejects_invalid_bytes_for_selected_encoding(tmp_path):
    files = FileRepository(tmp_path)
    path = files.raw_path("dataset")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"name\n\xff\n")

    with pytest.raises(EncodingError):
        files.read_csv("dataset", "utf-8", ",")


@pytest.mark.parametrize(
    ("encoding", "payload"),
    [
        ("utf-16", "name,value\nAlice,42\n"),
        ("utf-32", "name,value\nAlice,42\n"),
        ("utf-16-le", "name,value\nAlice,42\n"),
        ("utf-32-be", "name,value\nAlice,42\n"),
    ],
)
def test_detect_encoding_supports_bom_and_bomless_unicode(encoding, payload):
    assert detect_encoding(payload.encode(encoding)) == encoding


def test_detect_encoding_file_checks_beyond_the_initial_sample(tmp_path):
    path = tmp_path / "late-windows-encoding.csv"
    path.write_bytes(b"id,text\n" + b"1,plain\n" * 30_000 + "2,café\n".encode("cp1252"))

    encoding = detect_encoding_file(path)

    assert encoding != "utf-8"
    assert "café" in path.read_text(encoding=encoding)
