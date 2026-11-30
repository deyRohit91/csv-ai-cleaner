import shutil
from pathlib import Path
from typing import BinaryIO

import pandas as pd

from app.exceptions.data_errors import CsvParseError, EmptyFileError, EncodingError, FileTooLarge
from app.exceptions.domain_errors import DatasetNotCleaned

CHUNK_SIZE = 1024 * 1024
LAYERS = ("bronze", "silver", "gold")


class FileRepository:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)

    def raw_path(self, dataset_id: str) -> Path:
        return self.base_dir / "bronze" / dataset_id / "raw.csv"

    def clean_path(self, dataset_id: str) -> Path:
        return self.base_dir / "silver" / dataset_id / "clean.csv"

    def rejected_path(self, dataset_id: str) -> Path:
        return self.base_dir / "silver" / dataset_id / "rejected.csv"

    def save_raw(self, dataset_id: str, fileobj: BinaryIO, max_bytes: int) -> int:
        path = self.raw_path(dataset_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        too_big = False
        with open(path, "wb") as out:
            while True:
                chunk = fileobj.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    too_big = True
                    break
                out.write(chunk)
        if too_big:
            self.delete_dataset(dataset_id)
            raise FileTooLarge()
        return size

    def read_head(self, dataset_id: str, size: int = 200_000) -> bytes:
        with open(self.raw_path(dataset_id), "rb") as f:
            return f.read(size)

    def read_csv(
        self, dataset_id: str, encoding: str, delimiter: str, nrows: int | None = None
    ) -> pd.DataFrame:
        try:
            return pd.read_csv(
                self.raw_path(dataset_id),
                sep=delimiter,
                encoding=encoding,
                encoding_errors="strict",
                dtype=str,
                keep_default_na=False,
                on_bad_lines="error",
                nrows=nrows,
            )
        except pd.errors.EmptyDataError as exc:
            raise EmptyFileError() from exc
        except pd.errors.ParserError as exc:
            raise CsvParseError(str(exc)) from exc
        except (UnicodeError, LookupError) as exc:
            raise EncodingError(str(exc)) from exc

    def save_clean(self, dataset_id: str, df: pd.DataFrame) -> Path:
        path = self.clean_path(dataset_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False, encoding="utf-8")
        return path

    def save_rejected(self, dataset_id: str, df: pd.DataFrame) -> Path:
        path = self.rejected_path(dataset_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False, encoding="utf-8")
        return path

    def delete_rejected(self, dataset_id: str) -> None:
        path = self.rejected_path(dataset_id)
        if path.exists():
            path.unlink()

    def read_clean(self, dataset_id: str, nrows: int | None = None) -> pd.DataFrame:
        path = self.clean_path(dataset_id)
        if not path.exists():
            raise DatasetNotCleaned()
        return pd.read_csv(path, dtype=str, encoding="utf-8", nrows=nrows)

    def delete_dataset(self, dataset_id: str) -> None:
        for layer in LAYERS:
            shutil.rmtree(self.base_dir / layer / dataset_id, ignore_errors=True)