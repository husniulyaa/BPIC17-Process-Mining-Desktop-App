"""Read XES event logs and return a validated DataFrame with metadata."""

from __future__ import annotations

import gzip
from pathlib import Path
import shutil
import tempfile
from typing import TYPE_CHECKING, TypedDict
import zlib

from core.data_contract import (
    CASE_ID_ATTRIBUTE,
    OPTIONAL_ATTRIBUTES,
    TIMESTAMP_ATTRIBUTE,
    parse_event_timestamps,
    validate_event_dataframe,
)

if TYPE_CHECKING:
    import pandas as pd


class DatasetMetadata(TypedDict):
    """Metadata returned alongside a loaded event DataFrame."""

    file_name: str
    case_count: int
    event_count: int
    attributes: list[str]
    optional_attributes: list[str]


def load_xes(file_path: str | Path) -> tuple[pd.DataFrame, DatasetMetadata]:
    """Load and validate an XES or XES.GZ file using PM4Py.

    Returns ``(event_df, metadata)``. The DataFrame retains all source
    attributes, validates required values, converts ``time:timestamp`` to UTC
    datetimes, and is stably ordered by case and timestamp. Compressed XES is
    decompressed in a temporary directory, never beside the source file.
    Events sharing the same case and timestamp retain their source order.

    Metadata keys are ``file_name``, ``case_count``, ``event_count``,
    ``attributes``, and ``optional_attributes``.
    """
    if not isinstance(file_path, (str, Path)) or not str(file_path).strip():
        raise ValueError("Please provide a valid path to an XES file.")

    path = Path(file_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"XES file not found: {path}")
    if not path.is_file():
        raise ValueError(f"The XES path is not a file: {path}")
    lower_name = path.name.lower()
    is_compressed_xes = lower_name.endswith(".xes.gz")
    if not is_compressed_xes and path.suffix.lower() != ".xes":
        raise ValueError(
            f"Unsupported file format for '{path.name}'; expected .xes or .xes.gz."
        )

    try:
        import pandas as pd
        import pm4py
    except ImportError as exc:
        raise RuntimeError(
            "Loading XES requires Pandas and PM4Py. Install the project "
            "dependencies from requirements.txt in the active environment."
        ) from exc

    def read_dataframe(xes_path: Path) -> object:
        try:
            event_log = pm4py.read_xes(str(xes_path))
            return pm4py.convert_to_dataframe(event_log)
        except Exception as exc:
            raise ValueError(f"Could not read XES file '{path.name}': {exc}") from exc

    if is_compressed_xes:
        with tempfile.TemporaryDirectory(prefix="process_mining_xes_") as temp_dir:
            extracted_path = Path(temp_dir) / "event_log.xes"
            try:
                with gzip.open(path, "rb") as source, extracted_path.open("wb") as target:
                    shutil.copyfileobj(source, target)
            except (OSError, EOFError, zlib.error) as exc:
                raise ValueError(
                    f"Could not decompress XES.GZ file '{path.name}': {exc}"
                ) from exc
            event_df = read_dataframe(extracted_path)
    else:
        event_df = read_dataframe(path)

    if not isinstance(event_df, pd.DataFrame):
        raise ValueError(
            f"PM4Py did not return a DataFrame for '{path.name}'."
        )

    try:
        optional_attributes = validate_event_dataframe(
            event_df,
            validate_values=True,
        )
    except ValueError as exc:
        raise ValueError(f"Invalid event log '{path.name}': {exc}") from exc
    event_df = event_df.copy()
    parsed_timestamps = parse_event_timestamps(event_df[TIMESTAMP_ATTRIBUTE])
    invalid_timestamp_count = int(parsed_timestamps.isna().sum())
    if invalid_timestamp_count:
        raise ValueError(
            f"Invalid event log '{path.name}': {invalid_timestamp_count} event(s) "
            f"have a missing or invalid '{TIMESTAMP_ATTRIBUTE}' value."
        )
    event_df[TIMESTAMP_ATTRIBUTE] = parsed_timestamps

    order_column = "__dataset_loader_event_order__"
    while order_column in event_df.columns:
        order_column = f"_{order_column}"
    event_df[order_column] = range(len(event_df))
    event_df = (
        event_df.sort_values(
            by=[CASE_ID_ATTRIBUTE, TIMESTAMP_ATTRIBUTE, order_column],
            kind="mergesort",
            na_position="last",
        )
        .drop(columns=order_column)
        .reset_index(drop=True)
    )

    metadata: DatasetMetadata = {
        "file_name": path.name,
        "case_count": int(event_df[CASE_ID_ATTRIBUTE].nunique()),
        "event_count": len(event_df),
        "attributes": [str(attribute) for attribute in event_df.columns],
        "optional_attributes": [
            attribute
            for attribute in OPTIONAL_ATTRIBUTES
            if attribute in optional_attributes
        ],
    }
    return event_df, metadata


__all__ = ["DatasetMetadata", "load_xes"]
