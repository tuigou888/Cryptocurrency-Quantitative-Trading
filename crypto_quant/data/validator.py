import pandas as pd
from datetime import datetime

from utils.logger import logger


class DataValidator:
    @staticmethod
    def validate_ohlcv(df: pd.DataFrame) -> tuple[bool, list[str]]:
        errors = []
        if df.empty:
            return True, errors

        # Check for NaN values
        if df.isnull().any().any():
            cols_with_nan = df.columns[df.isnull().any()].tolist()
            errors.append(f"NaN values in columns: {cols_with_nan}")

        # Check for negative prices
        for col in ['open', 'high', 'low', 'close']:
            if col in df.columns and (df[col] < 0).any():
                errors.append(f"Negative values in {col}")

        # Check high >= low
        if 'high' in df.columns and 'low' in df.columns:
            invalid = df[df['high'] < df['low']]
            if not invalid.empty:
                errors.append(f"high < low in {len(invalid)} rows")

        # Check high >= open and high >= close
        if 'high' in df.columns and 'open' in df.columns:
            invalid = df[df['high'] < df['open']]
            if not invalid.empty:
                errors.append(f"high < open in {len(invalid)} rows")

        if 'high' in df.columns and 'close' in df.columns:
            invalid = df[df['high'] < df['close']]
            if not invalid.empty:
                errors.append(f"high < close in {len(invalid)} rows")

        # Check low <= open and low <= close
        if 'low' in df.columns and 'open' in df.columns:
            invalid = df[df['low'] > df['open']]
            if not invalid.empty:
                errors.append(f"low > open in {len(invalid)} rows")

        if 'low' in df.columns and 'close' in df.columns:
            invalid = df[df['low'] > df['close']]
            if not invalid.empty:
                errors.append(f"low > close in {len(invalid)} rows")

        # Check for zero volume (warning, not error)
        if 'volume' in df.columns and (df['volume'] == 0).any():
            logger.warning(f"Zero volume in {(df['volume'] == 0).sum()} rows")

        # Check for future timestamps
        if hasattr(df.index, 'to_pydatetime'):
            now = datetime.now()
            future = df[df.index > now]
            if not future.empty:
                errors.append(f"Future timestamps in {len(future)} rows")

        return len(errors) == 0, errors
