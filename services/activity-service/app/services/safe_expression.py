"""Safe evaluation of admin-defined scoring formulas.

Replaces ``eval``: restricting ``__builtins__`` does not sandbox it (``().__class__.__mro__``
style attribute walks escape). Expressions are parsed with ``ast`` and only a small,
explicitly whitelisted subset is evaluated:

- numbers, and names that resolve to numeric submission attributes
- ``+ - * / // % **`` (exponent and result size are capped), unary ``+ - not``
- comparisons, ``and`` / ``or``, and ``x if cond else y``
- calls to ``min``, ``max``, ``round``, ``abs`` with positional arguments

Anything else (attribute access, subscripts, lambdas, comprehensions, strings, other calls)
is rejected when the activity is saved, not when a user submits.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any, Callable, Mapping

MAX_EXPRESSION_LENGTH = 500
MAX_EXPONENT = 10
MAX_MAGNITUDE = 1e12


class UnsafeExpressionError(ValueError):
    """The expression uses syntax that is not allowed."""


class ExpressionEvaluationError(ValueError):
    """The expression is allowed but cannot be evaluated with the given values."""


_BINARY_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}
_COMPARE_OPS: dict[type[ast.cmpop], Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_FUNCTIONS: dict[str, Callable[..., Any]] = {"min": min, "max": max, "round": round, "abs": abs}


def parse_expression(expression: str) -> ast.Expression:
    """Parse and whitelist-check an expression. Raises UnsafeExpressionError."""

    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise UnsafeExpressionError(f"Expression is longer than {MAX_EXPRESSION_LENGTH} characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise UnsafeExpressionError(f"Invalid expression syntax: {exc.msg}") from exc
    for node in ast.walk(tree):
        _check_node(node)
    return tree


def _check_node(node: ast.AST) -> None:
    allowed = (
        ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
        ast.Call, ast.Name, ast.Constant, ast.Load, ast.And, ast.Or,
    )
    if isinstance(node, (ast.operator, ast.unaryop, ast.cmpop)):
        if type(node) not in _BINARY_OPS | _UNARY_OPS | _COMPARE_OPS:
            raise UnsafeExpressionError(f"Operator {type(node).__name__} is not allowed")
        return
    if not isinstance(node, allowed):
        raise UnsafeExpressionError(f"{type(node).__name__} is not allowed in scoring formulas")
    if isinstance(node, ast.Constant) and (
        isinstance(node.value, bool) or not isinstance(node.value, (int, float))
    ):
        raise UnsafeExpressionError("Only numeric constants are allowed")
    if isinstance(node, ast.Name) and node.id.startswith("_"):
        raise UnsafeExpressionError("Names starting with '_' are not allowed")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
            raise UnsafeExpressionError(
                f"Only these functions are allowed: {', '.join(sorted(_FUNCTIONS))}"
            )
        if node.keywords:
            raise UnsafeExpressionError("Keyword arguments are not allowed")


def evaluate_expression(expression: str, variables: Mapping[str, Any]) -> float:
    """Evaluate a whitelisted expression against numeric variables."""

    tree = parse_expression(expression)
    result = _eval(tree.body, variables)
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise ExpressionEvaluationError("Expression must evaluate to a number")
    return result


def _number(value: Any) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value) or abs(value) > MAX_MAGNITUDE:
            raise ExpressionEvaluationError("Intermediate value is out of range")
    return value


def _eval(node: ast.AST, variables: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise ExpressionEvaluationError(f"Unknown field '{node.id}'")
        value = variables[node.id]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ExpressionEvaluationError(f"Field '{node.id}' must be numeric")
        return value
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left, variables), _eval(node.right, variables)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ExpressionEvaluationError(f"Exponent larger than {MAX_EXPONENT} is not allowed")
        try:
            return _number(_BINARY_OPS[type(node.op)](left, right))
        except (ZeroDivisionError, OverflowError) as exc:
            raise ExpressionEvaluationError(str(exc)) from exc
    if isinstance(node, ast.UnaryOp):
        return _UNARY_OPS[type(node.op)](_eval(node.operand, variables))
    if isinstance(node, ast.BoolOp):
        values = (_eval(v, variables) for v in node.values)
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.Compare):
        left = _eval(node.left, variables)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, variables)
            if not _COMPARE_OPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        branch = node.body if _eval(node.test, variables) else node.orelse
        return _eval(branch, variables)
    if isinstance(node, ast.Call):
        args = [_eval(arg, variables) for arg in node.args]
        try:
            return _number(_FUNCTIONS[node.func.id](*args))
        except TypeError as exc:
            raise ExpressionEvaluationError(str(exc)) from exc
    raise UnsafeExpressionError(f"{type(node).__name__} is not allowed")  # pragma: no cover
