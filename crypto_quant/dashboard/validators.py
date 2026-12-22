"""Input validation helpers for Flask API endpoints."""

import math


class ValidationError(Exception):
    """Raised when a request parameter fails validation."""

    def __init__(self, field: str, message: str, value=None):
        self.field = field
        self.message = message
        self.value = value
        super().__init__(f"Validation error for '{field}': {message} (value={value!r})")


def validate_int_param(value, name, min_val=1, max_val=365, default=60):
    """Validate and return an integer parameter.

    Args:
        value: Raw parameter value (str, int, or None).
        name: Parameter name for error messages.
        min_val: Minimum allowed value (inclusive).
        max_val: Maximum allowed value (inclusive).
        default: Default value if parameter is missing.

    Returns:
        Validated integer.

    Raises:
        ValidationError: If value cannot be converted or is out of range.
    """
    if value is None or value == "":
        return default

    if isinstance(value, bool):
        raise ValidationError(name, f"必须是整数，当前值: {value!r}", value)

    try:
        result = int(value)
    except (ValueError, TypeError, OverflowError):
        raise ValidationError(name, f"必须是整数，当前值: {value!r}", value)

    if result < min_val or result > max_val:
        raise ValidationError(
            name, f"必须在 {min_val} 到 {max_val} 之间，当前值: {result}", value
        )

    return result


def validate_float_param(value, name, min_val=0.0, max_val=1000000.0, default=10000):
    """Validate and return a float parameter.

    Args:
        value: Raw parameter value (str, float, int, or None).
        name: Parameter name for error messages.
        min_val: Minimum allowed value (inclusive).
        max_val: Maximum allowed value (inclusive).
        default: Default value if parameter is missing.

    Returns:
        Validated float.

    Raises:
        ValidationError: If value cannot be converted or is out of range.
    """
    if value is None or value == "":
        return default

    if isinstance(value, bool):
        raise ValidationError(name, f"必须是数字，当前值: {value!r}", value)

    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValidationError(name, f"必须是数字，当前值: {value!r}", value)

    if not math.isfinite(result):
        raise ValidationError(name, f"必须是有限数字，当前值: {value!r}", value)

    if result < min_val or result > max_val:
        raise ValidationError(
            name, f"必须在 {min_val} 到 {max_val} 之间，当前值: {result}", value
        )

    return result


def validate_string_param(value, name, allowed_values=None, default=None):
    """Validate and return a string parameter.

    Args:
        value: Raw parameter value.
        name: Parameter name for error messages.
        allowed_values: Optional list/set of allowed values.
        default: Default value if parameter is missing.

    Returns:
        Validated string.

    Raises:
        ValidationError: If value is not in allowed_values.
    """
    if value is None or value == "":
        if default is not None:
            return default
        return ""

    result = str(value).strip()

    if allowed_values is not None and result not in allowed_values:
        allowed_str = ", ".join(str(v) for v in allowed_values)
        raise ValidationError(
            name, f"必须是以下值之一 [{allowed_str}]，当前值: {result!r}", value
        )

    return result
