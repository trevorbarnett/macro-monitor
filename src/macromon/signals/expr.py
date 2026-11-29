"""Tiny safe expression evaluator for config rules, e.g. "hy_oas_chg5d > 50 and vix > 20".
Only names, numbers, strings, comparisons, and/or/not and unary minus are allowed."""
from __future__ import annotations

import ast
import operator as op

_CMP = {ast.Gt: op.gt, ast.GtE: op.ge, ast.Lt: op.lt, ast.LtE: op.le, ast.Eq: op.eq, ast.NotEq: op.ne}


class MissingValue(Exception):
    """Raised when an expression references an indicator with no value."""


def names(expr: str) -> set[str]:
    return {n.id for n in ast.walk(ast.parse(expr, mode="eval")) if isinstance(n, ast.Name)}


def evaluate(expr: str, values: dict) -> bool:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BoolOp):
            vals = [ev(v) for v in n.values]
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return not ev(n.operand)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.Compare):
            left = ev(n.left)
            for o, c in zip(n.ops, n.comparators):
                right = ev(c)
                if not _CMP[type(o)](left, right):
                    return False
                left = right
            return True
        if isinstance(n, ast.Name):
            v = values.get(n.id)
            if v is None:
                raise MissingValue(n.id)
            return v
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str)):
            return n.value
        raise ValueError(f"disallowed syntax: {ast.dump(n)}")

    return bool(ev(ast.parse(expr, mode="eval")))
