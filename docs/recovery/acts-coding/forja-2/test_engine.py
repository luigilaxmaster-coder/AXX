"""Tests for the safe arithmetic expression evaluator.

Run with: pytest calc/test_engine.py -v

If pytest is not installed, the module can also be executed directly with
Python's standard library: python calc/test_engine.py
"""

from __future__ import annotations

import math
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

# pytest is the intended runner, but the tests are plain functions so they can
# be executed without pytest as well.
try:
    import pytest  # type: ignore
except Exception:  # pragma: no cover
    pytest = None  # type: ignore

# Make the sibling engine module importable when running this file directly.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import CalcError, evaluate  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_eq(expr: str, expected: float, variables: dict[str, float] | None = None) -> None:
    got = evaluate(expr, variables)
    assert math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-12), (
        f"{expr!r}: expected {expected!r}, got {got!r}"
    )


def _assert_err(
    expr: str,
    expected_msg: str,
    expected_pos: int,
    variables: dict[str, float] | None = None,
) -> None:
    with pytest.raises(CalcError) if pytest is not None else _manual_raises(CalcError) as ctx:
        evaluate(expr, variables)
    exc = ctx.value
    assert expected_msg in str(exc), (
        f"{expr!r}: message expected to contain {expected_msg!r}, got {str(exc)!r}"
    )
    assert exc.position == expected_pos, (
        f"{expr!r}: position expected {expected_pos}, got {exc.position}"
    )


class _ManualRaises:
    """Tiny context-manager replacement for pytest.raises when pytest is absent."""

    def __init__(self, exc_type: type[BaseException]) -> None:
        self.exc_type = exc_type
        self.value: BaseException | None = None

    def __enter__(self) -> "_ManualRaises":
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: Any) -> bool:
        if exc is None:
            raise AssertionError("expected exception was not raised")
        if not isinstance(exc, self.exc_type):
            raise AssertionError(f"expected {self.exc_type.__name__}, got {exc!r}") from exc
        self.value = exc
        return True


def _manual_raises(exc_type: type[BaseException]) -> _ManualRaises:
    return _ManualRaises(exc_type)


# ---------------------------------------------------------------------------
# Basic arithmetic and precedence
# ---------------------------------------------------------------------------


def test_addition() -> None:
    _assert_eq("1 + 2", 3.0)


def test_subtraction() -> None:
    _assert_eq("5 - 3", 2.0)


def test_multiplication() -> None:
    _assert_eq("4 * 5", 20.0)


def test_division() -> None:
    _assert_eq("8 / 2", 4.0)


def test_precedence_add_mul() -> None:
    _assert_eq("2 + 3 * 4", 14.0)


def test_precedence_mul_add() -> None:
    _assert_eq("(2 + 3) * 4", 20.0)


def test_left_associativity_sub() -> None:
    _assert_eq("10 - 2 - 3", 5.0)


def test_left_associativity_div() -> None:
    _assert_eq("24 / 4 / 2", 3.0)


# ---------------------------------------------------------------------------
# Power and right associativity
# ---------------------------------------------------------------------------


def test_power_basic() -> None:
    _assert_eq("2 ^ 3", 8.0)


def test_power_right_associativity() -> None:
    _assert_eq("2 ^ 3 ^ 2", 512.0)  # 2^(3^2)


def test_power_with_parentheses() -> None:
    _assert_eq("(2 ^ 3) ^ 2", 64.0)


def test_power_precedence_over_mul() -> None:
    _assert_eq("2 ^ 3 * 2", 16.0)
    _assert_eq("2 * 3 ^ 2", 18.0)


# ---------------------------------------------------------------------------
# Unary minus and plus
# ---------------------------------------------------------------------------


def test_unary_minus() -> None:
    _assert_eq("-5", -5.0)


def test_double_unary_minus() -> None:
    _assert_eq("--5", 5.0)


def test_unary_minus_weaker_than_power() -> None:
    _assert_eq("-2^2", -4.0)


def test_unary_minus_inside_parentheses_power() -> None:
    _assert_eq("(-2)^2", 4.0)


def test_unary_minus_in_exponent() -> None:
    _assert_eq("2^-3", 0.125)


def test_unary_minus_with_multiplication() -> None:
    _assert_eq("-2*3", -6.0)
    _assert_eq("2*-3", -6.0)


def test_multiple_unary_operators() -> None:
    _assert_eq("-+-2", 2.0)


def test_unary_plus() -> None:
    _assert_eq("+5", 5.0)


# ---------------------------------------------------------------------------
# Decimal numbers
# ---------------------------------------------------------------------------


def test_decimal_addition() -> None:
    _assert_eq("3.5 + 2.5", 6.0)


def test_decimal_without_leading_zero() -> None:
    _assert_eq(".5 * 4", 2.0)


def test_decimal_without_trailing_digits() -> None:
    _assert_eq("5.", 5.0)


# ---------------------------------------------------------------------------
# Functions
# ---------------------------------------------------------------------------


def test_sqrt() -> None:
    _assert_eq("sqrt(16)", 4.0)


def test_abs() -> None:
    _assert_eq("abs(-7)", 7.0)


def test_min_multiple_args() -> None:
    _assert_eq("min(3, 1, 2)", 1.0)


def test_max_multiple_args() -> None:
    _assert_eq("max(3, 1, 2)", 3.0)


def test_function_with_expression_args() -> None:
    _assert_eq("max(1+2, 3*4)", 12.0)


def test_nested_function_and_power() -> None:
    _assert_eq("sqrt(2^2)", 2.0)


# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------


def test_variables_addition() -> None:
    _assert_eq("a + b", 3.0, {"a": 1, "b": 2})


def test_variables_precedence() -> None:
    _assert_eq("x * y + z", 14.0, {"x": 2, "y": 3, "z": 8})


def test_variable_unary_minus() -> None:
    _assert_eq("-a", -5.0, {"a": 5})


def test_variable_in_function() -> None:
    _assert_eq("max(a, b, c)", 9.0, {"a": 3, "b": 9, "c": 2})


# ---------------------------------------------------------------------------
# Errors with position
# ---------------------------------------------------------------------------


def test_error_division_by_zero() -> None:
    _assert_err("1 / 0", "división entre cero", 2)


def test_error_unknown_variable_single() -> None:
    _assert_err("x", "variable desconocida", 0)


def test_error_unknown_variable_in_expression() -> None:
    _assert_err("2 + y", "variable desconocida", 4)


def test_error_unclosed_parenthesis() -> None:
    _assert_err("(1 + 2", "paréntesis sin cerrar", 0)


def test_error_nested_unclosed_parenthesis() -> None:
    _assert_err("((1+2)", "paréntesis sin cerrar", 0)


def test_error_unexpected_closing_parenthesis() -> None:
    _assert_err("1 + )", "paréntesis de cierre sobrante", 4)


def test_error_invalid_character() -> None:
    _assert_err("1 + $", "carácter inválido", 4)


def test_error_empty_expression() -> None:
    _assert_err("", "expresión vacía", 0)


def test_error_whitespace_only_expression() -> None:
    _assert_err("   ", "expresión vacía", 0)


def test_error_missing_operand_after_operator() -> None:
    _assert_err("1 +", "falta operando", 3)


def test_error_missing_operand_before_operator() -> None:
    _assert_err("*3", "falta operando", 0)


def test_error_unknown_function() -> None:
    _assert_err("foo(1)", "función desconocida", 0)


def test_error_wrong_argument_count_abs() -> None:
    _assert_err("abs(1, 2)", "número de argumentos incorrecto", 0)


def test_error_empty_min() -> None:
    _assert_err("min()", "número de argumentos incorrecto", 0)


def test_error_sqrt_negative() -> None:
    _assert_err("sqrt(-1)", "error de evaluación", 0)


# ---------------------------------------------------------------------------
# Regression: SENTINEL D1-D6
# ---------------------------------------------------------------------------


def test_regression_d1_recursion() -> None:
    # Very long left-associative chains and deep parentheses must not crash.
    cases = [
        "+".join(["1"] * 993),
        "(" * 197 + "1" + ")" * 196,
        "-" * 984 + "1",
    ]
    for expr in cases:
        try:
            evaluate(expr)
        except CalcError as exc:
            assert "expresión demasiado profunda" in str(exc)
        except RecursionError:
            raise AssertionError(f"RecursionError escaped for {expr[:20]!r}")


def test_regression_d2_no_complex() -> None:
    # Negative base with fractional exponent used to return complex.
    _assert_err("(-8)^(1/3)", "resultado complejo no permitido", 4)
    # Valid power must still be a plain float.
    result = evaluate("4^(1/2)")
    assert isinstance(result, float)
    assert math.isclose(result, 2.0)


def test_regression_d3_bad_types() -> None:
    bad_inputs = [
        (123, None),
        (None, None),
        (b"1+1", None),
        (["1"], None),
        ("1+1", []),
        ("1+1", "x"),
        ("1+1", 5),
        ("x", {"x": 10 ** 400}),
    ]
    for text, variables in bad_inputs:
        try:
            evaluate(text, variables)  # type: ignore[arg-type]
        except CalcError:
            pass
        except (AttributeError, OverflowError) as exc:
            raise AssertionError(f"{text!r}, {variables!r}: {exc.__class__.__name__} escaped") from exc


def test_regression_d4_unicode_digits() -> None:
    _assert_err("\u00b2", "carácter inválido", 0)
    _assert_err("\u0661\u0662", "carácter inválido", 0)
    _assert_err("1\u00b2", "carácter inválido", 1)


def test_regression_d5_huge_numbers() -> None:
    _assert_err("9" * 400, "número fuera de rango", 0)
    _assert_err("x * x", "resultado fuera de rango", 2, {"x": 1e308})
    _assert_err("2 ^ 1024", "resultado fuera de rango", 2)


def test_regression_d6_nan_inf_vars() -> None:
    _assert_err("x", "valor de variable inválido", 0, {"x": float("nan")})
    _assert_err("x", "valor de variable inválido", 0, {"x": float("inf")})
    _assert_err("x", "valor de variable inválido", 0, {"x": "nan"})


# ---------------------------------------------------------------------------
# Standalone runner for environments without pytest
# ---------------------------------------------------------------------------


def _run_all_tests() -> int:
    """Run every test_* function and report failures."""
    failures: list[tuple[str, str]] = []
    count = 0
    for name in sorted(globals()):
        if name.startswith("test_") and callable(globals()[name]):
            count += 1
            try:
                globals()[name]()
            except Exception as exc:
                failures.append((name, traceback.format_exc()))

    print(f"\nRan {count} tests, {len(failures)} failures")
    for name, tb in failures:
        print(f"\nFAIL: {name}")
        print(tb)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(_run_all_tests())

