import os

from cc_library.constants import VELOCITY_PRECISION_KEYS, VELOCITY_VALUE_DECIMALS

# Excel number format for time indexes (and other datetime cells) in exports.
_EXCEL_DATETIME_FORMAT = "DD-MM-YYYY HH:MM:SS"


def _excel_sheet_name(name):
    """Return a valid, unique-safe Excel worksheet name (max 31 chars)."""
    invalid = set(r'[]:*?/\\')
    cleaned = "".join("_" if ch in invalid else ch for ch in str(name))
    return cleaned[:31] or "Sheet"


def _trim_leading_trailing_all_nan(df):
    """Return a copy without leading/trailing all-NaN rows; keep interior gaps."""
    if df is None or df.empty:
        return df
    not_all_nan = ~df.isna().all(axis=1)
    if not bool(not_all_nan.any()):
        return df.iloc[0:0].copy()
    positions = not_all_nan.to_numpy().nonzero()[0]
    return df.iloc[int(positions[0]) : int(positions[-1]) + 1].copy()


def _drop_all_nan_rows(datasets, auxiliary_df=None):
    """Return copies with leading/trailing all-NaN ensembles removed.

    Interior all-NaN ensembles are kept so timestamps stay equidistant.
    Does not mutate inputs.
    """
    cleaned = {
        key: _trim_leading_trailing_all_nan(df) for key, df in datasets.items()
    }
    aux = (
        None
        if auxiliary_df is None
        else _trim_leading_trailing_all_nan(auxiliary_df)
    )
    return cleaned, aux


def _round_velocity_precision(datasets):
    """Round velocity / ENU / beam-velocity grids for export."""
    return {
        key: df.round(VELOCITY_VALUE_DECIMALS)
        if key in VELOCITY_PRECISION_KEYS and df is not None
        else df
        for key, df in datasets.items()
    }


def export_data(path, centro, datasets, auxiliary_df, data_type, sheet_names=None):
    """Write {centro}_{data_type}_complete.xlsx: one sheet per dataset plus auxiliary_data.

    sheet_names maps dataset keys to Excel sheet names when provided.
    """
    import pandas as pd

    if sheet_names is None:
        sheet_names = {}

    datasets, auxiliary_df = _drop_all_nan_rows(datasets, auxiliary_df)
    datasets = _round_velocity_precision(datasets)

    file_path = os.path.join(path, f"{centro}_{data_type}_complete.xlsx")
    with pd.ExcelWriter(
        file_path, engine="openpyxl", datetime_format=_EXCEL_DATETIME_FORMAT
    ) as writer:
        used_sheet_names = set()
        for key in datasets.keys():
            base_name = _excel_sheet_name(sheet_names.get(key, key))
            sheet_name = base_name
            suffix = 1
            while sheet_name in used_sheet_names:
                suffix += 1
                sheet_name = _excel_sheet_name(f"{base_name}_{suffix}")
            used_sheet_names.add(sheet_name)
            datasets[key].to_excel(writer, sheet_name=sheet_name, index=True)

        auxiliary_df.to_excel(writer, sheet_name="auxiliary_data", index=True)


def centro_from_filepath(filepath):
    name = os.path.splitext(os.path.basename(filepath))[0]
    for suffix in (
        "_processed_complete",
        "_raw_complete",
        "_processed_todo",
        "_raw_todo",
        "_processed",
        "_raw",
        "_complete",
        "_todo",
    ):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name


def prepare_auxiliary_for_export(auxiliary_df, datasets):
    import pandas as pd

    if auxiliary_df is not None and not auxiliary_df.empty:
        return auxiliary_df
    velocity_df = datasets.get("velocity")
    if velocity_df is not None:
        return pd.DataFrame(index=velocity_df.index)
    return pd.DataFrame()
