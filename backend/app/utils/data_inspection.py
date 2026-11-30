import ast
import io
import operator

import numpy as np
import pandas as pd
from pandas.api.types import is_bool_dtype, is_numeric_dtype

from app.exceptions.domain_errors import InvalidInspectionQuery

MAX_RESULT_ROWS = 100
MAX_RESULT_COLUMNS = 40
MAX_OUTPUT_CHARS = 16000


class _ReadOnlyInspector:
    def __init__(self, dataframe: pd.DataFrame) -> None:
        self.dataframe = dataframe

    def evaluate(self, node: ast.AST):
        if isinstance(node, ast.Name) and node.id == "df":
            return self.dataframe
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool, type(None))):
            return node.value
        if isinstance(node, (ast.List, ast.Tuple)):
            values = [self.evaluate(item) for item in node.elts]
            return values if isinstance(node, ast.List) else tuple(values)
        if isinstance(node, ast.Attribute):
            target = self.evaluate(node.value)
            allowed = {
                pd.DataFrame: {"shape", "dtypes", "columns"},
                pd.Series: {"shape", "dtype", "name"},
            }
            if type(target) in allowed and node.attr in allowed[type(target)]:
                return getattr(target, node.attr)
            raise InvalidInspectionQuery("That DataFrame or Series attribute is not supported.")
        if isinstance(node, ast.Subscript):
            target = self.evaluate(node.value)
            key = self.evaluate(node.slice)
            return self._select(target, key)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.Compare) and len(node.ops) == len(node.comparators) == 1:
            left = self.evaluate(node.left)
            right = self.evaluate(node.comparators[0])
            comparison = {
                ast.Eq: operator.eq,
                ast.NotEq: operator.ne,
                ast.Lt: operator.lt,
                ast.LtE: operator.le,
                ast.Gt: operator.gt,
                ast.GtE: operator.ge,
            }.get(type(node.ops[0]))
            if comparison is None:
                raise InvalidInspectionQuery("Only ==, !=, <, <=, >, and >= comparisons are supported.")
            return comparison(left, right)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            left = self.evaluate(node.left)
            right = self.evaluate(node.right)
            self._require_boolean_mask(left)
            self._require_boolean_mask(right)
            return operator.and_(left, right) if isinstance(node.op, ast.BitAnd) else operator.or_(left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Invert, ast.Not)):
            value = self.evaluate(node.operand)
            self._require_boolean_mask(value)
            return operator.invert(value) if isinstance(node.op, ast.Invert) else operator.not_(value)
        raise InvalidInspectionQuery("Use a supported read-only DataFrame expression such as df.info() or df.head(10).")

    def _select(self, target, key):
        if isinstance(target, pd.DataFrame):
            if isinstance(key, str):
                if key not in target.columns:
                    raise InvalidInspectionQuery(f"Column '{key}' was not found.")
                return target[key]
            if isinstance(key, list) and all(isinstance(column, str) for column in key):
                missing = [column for column in key if column not in target.columns]
                if missing:
                    raise InvalidInspectionQuery(f"Column(s) not found: {', '.join(missing)}.")
                return target[key]
            if isinstance(key, pd.Series) and is_bool_dtype(key.dtype):
                if not key.index.equals(target.index):
                    raise InvalidInspectionQuery("The row filter must use this DataFrame's index.")
                return target.loc[key]
        if isinstance(target, pd.Series) and isinstance(key, pd.Series) and is_bool_dtype(key.dtype):
            if not key.index.equals(target.index):
                raise InvalidInspectionQuery("The row filter must use this Series' index.")
            return target.loc[key]
        raise InvalidInspectionQuery("Use a column name or a boolean row filter inside square brackets.")

    def _call(self, node: ast.Call):
        if not isinstance(node.func, ast.Attribute):
            raise InvalidInspectionQuery("Only approved DataFrame and Series methods can be called.")
        target = self.evaluate(node.func.value)
        method = node.func.attr
        args = [self.evaluate(argument) for argument in node.args]
        kwargs = self._keywords(node.keywords)

        if isinstance(target, pd.DataFrame):
            if method == "info":
                self._require_no_arguments(args, kwargs)
                output = io.StringIO()
                target.info(buf=output, memory_usage=False)
                return output.getvalue()
            if method == "describe":
                self._require_no_arguments(args, kwargs)
                return target.describe(include="all")
            if method in {"head", "tail"}:
                self._require_row_limit(args, kwargs)
                return getattr(target, method)(args[0] if args else 5)
            if method in {"isna", "isnull", "notna", "notnull", "duplicated"}:
                self._require_no_arguments(args, kwargs)
                return getattr(target, method)()
            if method == "sum":
                self._require_no_arguments(args, kwargs)
                if not all(is_bool_dtype(dtype) or is_numeric_dtype(dtype) for dtype in target.dtypes):
                    raise InvalidInspectionQuery("Use sum() only on numeric or boolean columns.")
                return target.sum()
        if isinstance(target, pd.Series):
            if method in {"isna", "isnull", "notna", "notnull"}:
                self._require_no_arguments(args, kwargs)
                return getattr(target, method)()
            if method == "isin":
                if len(args) != 1 or kwargs or not isinstance(args[0], (list, tuple)):
                    raise InvalidInspectionQuery("Use Series.isin([...]) with a list of values.")
                return target.isin(args[0])
            if method == "head":
                self._require_row_limit(args, kwargs)
                return target.head(args[0] if args else 5)
            if method in {"value_counts", "unique", "nunique", "count", "sum", "min", "max", "mean", "median", "mode"}:
                if method == "value_counts":
                    if args or set(kwargs) - {"dropna"} or (
                        "dropna" in kwargs and not isinstance(kwargs["dropna"], bool)
                    ):
                        raise InvalidInspectionQuery("value_counts() only supports the dropna=true/false option.")
                    return target.value_counts(**kwargs)
                self._require_no_arguments(args, kwargs)
                if method in {"sum", "mean", "median"} and not (
                    is_numeric_dtype(target.dtype) or is_bool_dtype(target.dtype)
                ):
                    raise InvalidInspectionQuery(f"Use {method}() only on a numeric or boolean column.")
                return getattr(target, method)()
        raise InvalidInspectionQuery(f"The {method}() method is not supported for this result.")

    @staticmethod
    def _keywords(keywords: list[ast.keyword]) -> dict:
        values = {}
        for keyword in keywords:
            if keyword.arg is None or keyword.arg in values:
                raise InvalidInspectionQuery("Expanded or duplicate keyword arguments are not supported.")
            if not isinstance(keyword.value, ast.Constant):
                raise InvalidInspectionQuery("Keyword arguments must use literal values.")
            values[keyword.arg] = keyword.value.value
        return values

    @staticmethod
    def _require_no_arguments(args: list, kwargs: dict) -> None:
        if args or kwargs:
            raise InvalidInspectionQuery("This method does not accept arguments.")

    @staticmethod
    def _require_row_limit(args: list, kwargs: dict) -> None:
        if kwargs or len(args) > 1 or (args and (type(args[0]) is not int or not 1 <= args[0] <= MAX_RESULT_ROWS)):
            raise InvalidInspectionQuery(f"Use at most {MAX_RESULT_ROWS} rows with head() or tail().")

    @staticmethod
    def _require_boolean_mask(value) -> None:
        if isinstance(value, pd.Series):
            valid = is_bool_dtype(value.dtype)
        else:
            valid = isinstance(value, (bool, np.bool_))
        if not valid:
            raise InvalidInspectionQuery("Combine only boolean conditions when building a row filter.")


def _format_result(result) -> tuple[str, bool]:
    truncated = False
    if isinstance(result, pd.DataFrame):
        truncated = len(result) > MAX_RESULT_ROWS or result.shape[1] > MAX_RESULT_COLUMNS
        result = result.iloc[:MAX_RESULT_ROWS, :MAX_RESULT_COLUMNS]
        output = result.to_string(max_rows=MAX_RESULT_ROWS, max_cols=MAX_RESULT_COLUMNS)
    elif isinstance(result, pd.Series):
        truncated = len(result) > MAX_RESULT_ROWS
        output = result.head(MAX_RESULT_ROWS).to_string(max_rows=MAX_RESULT_ROWS)
    elif isinstance(result, (pd.Index, np.ndarray, list, tuple)):
        values = result.tolist() if isinstance(result, (pd.Index, np.ndarray)) else list(result)
        truncated = len(values) > MAX_RESULT_ROWS
        output = repr(values[:MAX_RESULT_ROWS])
    else:
        output = str(result)

    if len(output) > MAX_OUTPUT_CHARS:
        output = output[:MAX_OUTPUT_CHARS]
        truncated = True
    if truncated:
        output += "\n... output truncated"
    return output, truncated


def inspect_dataframe(dataframe: pd.DataFrame, expression: str) -> tuple[str, bool]:
    try:
        parsed = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise InvalidInspectionQuery("Enter one supported read-only expression.") from exc
    try:
        result = _ReadOnlyInspector(dataframe).evaluate(parsed.body)
    except InvalidInspectionQuery:
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise InvalidInspectionQuery(f"Could not evaluate that expression: {exc}") from exc
    return _format_result(result)
