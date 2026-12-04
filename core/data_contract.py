"""Shared XES event attribute names and DataFrame validation."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

CASE_ID_ATTRIBUTE = "case:concept:name"
ACTIVITY_ATTRIBUTE = "concept:name"
TIMESTAMP_ATTRIBUTE = "time:timestamp"
GROUP_ATTRIBUTE = "org:group"

REQUIRED_ATTRIBUTES = (
    CASE_ID_ATTRIBUTE,
    ACTIVITY_ATTRIBUTE,
    TIMESTAMP_ATTRIBUTE,
)
OPTIONAL_ATTRIBUTES = (
    "lifecycle:transition",
    "org:resource",
    GROUP_ATTRIBUTE,
)


def parse_event_timestamps(values: pd.Series) -> pd.Series:
    """Parse event timestamps as UTC, including mixed formats when supported."""
    import pandas as pd

    try:
        return pd.to_datetime(
            values,
            errors="coerce",
            utc=True,
            format="mixed",
        )
    except (TypeError, ValueError):
        return pd.to_datetime(values, errors="coerce", utc=True)


def validate_event_dataframe(
    event_df: pd.DataFrame,
    *,
    allow_empty: bool = False,
    validate_values: bool = False,
) -> tuple[str, ...]:
    """Validate required event columns and return optional columns that exist.

    Empty frames are rejected by default. Callers that need to render an empty
    result can explicitly pass ``allow_empty=True``. Set ``validate_values``
    to reject empty case/activity values and missing or invalid timestamps.
    """
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("Validating an event DataFrame requires Pandas.") from exc

    if not isinstance(event_df, pd.DataFrame):
        raise TypeError("event_df must be a Pandas DataFrame.")

    missing = [
        attribute
        for attribute in REQUIRED_ATTRIBUTES
        if attribute not in event_df.columns
    ]
    if missing:
        raise ValueError(
            "Event DataFrame is missing required XES attribute(s): "
            + ", ".join(missing)
        )
    if event_df.empty and not allow_empty:
        raise ValueError("Event DataFrame is empty.")
    if event_df.empty:
        return tuple(
            attribute
            for attribute in OPTIONAL_ATTRIBUTES
            if attribute in event_df.columns
        )

    if validate_values:
        invalid_values: list[str] = []
        for attribute in (CASE_ID_ATTRIBUTE, ACTIVITY_ATTRIBUTE):
            values = event_df[attribute]
            blank_values = (
                values.astype("string").str.strip().eq("").fillna(False)
            )
            invalid_count = int((values.isna() | blank_values).sum())
            if invalid_count:
                invalid_values.append(
                    f"{invalid_count} event(s) have an empty '{attribute}' value"
                )

        try:
            parsed_timestamps = parse_event_timestamps(
                event_df[TIMESTAMP_ATTRIBUTE]
            )
            invalid_timestamp_count = int(parsed_timestamps.isna().sum())
        except (TypeError, ValueError, OverflowError) as exc:
            invalid_values.append(
                f"'{TIMESTAMP_ATTRIBUTE}' values could not be parsed: {exc}"
            )
        else:
            if invalid_timestamp_count:
                invalid_values.append(
                    f"{invalid_timestamp_count} event(s) have a missing or invalid "
                    f"'{TIMESTAMP_ATTRIBUTE}' value"
                )

        if invalid_values:
            raise ValueError(
                "Invalid event DataFrame: " + "; ".join(invalid_values) + "."
            )

    return tuple(
        attribute
        for attribute in OPTIONAL_ATTRIBUTES
        if attribute in event_df.columns
    )


__all__ = [
    "ACTIVITY_ATTRIBUTE",
    "CASE_ID_ATTRIBUTE",
    "GROUP_ATTRIBUTE",
    "OPTIONAL_ATTRIBUTES",
    "REQUIRED_ATTRIBUTES",
    "TIMESTAMP_ATTRIBUTE",
    "parse_event_timestamps",
    "validate_event_dataframe",
]
