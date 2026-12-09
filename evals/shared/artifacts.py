"""Serialization and hashing for reproducible evaluation artifacts."""

import csv
import io
import json
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


def read_rows(path: Path) -> list[dict]:
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSONL in {path}") from error


def json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def record_digest(value) -> str:
    return sha256(json_bytes(value)).hexdigest()


def write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    write_bytes(path, json_bytes(value) + b"\n")


def write_rows(path: Path, rows) -> None:
    write_bytes(path, b"".join(json_bytes(row) + b"\n" for row in rows))


def append_row(path: Path, row: dict) -> None:
    """Append one complete JSONL record. A torn final line is detected by ``read_rows``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as target:
        target.write(json_bytes(row) + b"\n")
        target.flush()


def flatten(row: dict) -> dict:
    """Expand one level of nested mappings into ``parent.key`` columns."""
    flat = {}
    for key, value in row.items():
        if isinstance(value, dict):
            flat.update({f"{key}.{inner}": inner_value for inner, inner_value in value.items()})
        else:
            flat[key] = value
    return flat


def write_csv(path: Path, rows: list[dict]) -> None:
    """Write rows in order. Columns follow first appearance, with nested mappings flattened."""
    flat = [flatten(row) for row in rows]
    columns = list(dict.fromkeys(key for row in flat for key in row))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in flat:
        writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in columns})
    write_bytes(path, buffer.getvalue().encode("utf-8"))


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))
