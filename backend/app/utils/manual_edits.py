import ast

from app.domain.enums import StepType
from app.exceptions.domain_errors import InvalidManualEdit
from app.schemas.dataset import ManualEditStep


def _column_reference(node: ast.AST) -> str | None:
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "df"
        and isinstance(node.slice, ast.Constant)
        and isinstance(node.slice.value, str)
    ):
        return node.slice.value
    return None


def _literal(node: ast.AST):
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)):
        return node.value
    raise InvalidManualEdit("Use a literal value for this edit.")


def _step(kind: StepType, params: dict, reason: str) -> ManualEditStep:
    return ManualEditStep(type=kind, params=params, reason=reason)


def _same_column(node: ast.AST, column: str) -> bool:
    return _column_reference(node) == column


def _str_accessor(node: ast.AST, column: str) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "str"
        and _same_column(node.value, column)
    )


def _compile_replace(call: ast.Call, column: str) -> ManualEditStep:
    if (
        not isinstance(call.func, ast.Attribute)
        or call.func.attr != "replace"
        or not _str_accessor(call.func.value, column)
        or len(call.args) != 2
    ):
        raise InvalidManualEdit("Use df['column'].str.replace(find, replacement, regex=False).")
    if any(keyword.arg != "regex" for keyword in call.keywords) or len(call.keywords) > 1:
        raise InvalidManualEdit("str.replace() only supports the regex option.")

    find, replacement = (_literal(argument) for argument in call.args)
    if not isinstance(find, str) or not isinstance(replacement, str) or not find:
        raise InvalidManualEdit("Text replacement needs non-empty find text and a text replacement.")
    regex = _literal(call.keywords[0].value) if call.keywords else False
    if not isinstance(regex, bool):
        raise InvalidManualEdit("The regex option must be true or false.")
    if regex:
        raise InvalidManualEdit("Arbitrary regular expressions are not supported. Use regex=False or the whitespace cleanup expression.")

    return _step(
        StepType.replace_values,
        {
            "column": column,
            "find": find,
            "replace_with": replacement,
            "match": "contains",
            "regex": False,
            "case_sensitive": True,
        },
        f"Replace {find!r} with {replacement!r} in {column}",
    )


def _is_whitespace_replace(call: ast.Call, column: str) -> bool:
    if (
        not isinstance(call.func, ast.Attribute)
        or call.func.attr != "replace"
        or not _str_accessor(call.func.value, column)
        or len(call.args) != 2
        or any(keyword.arg != "regex" for keyword in call.keywords)
        or len(call.keywords) > 1
    ):
        return False
    try:
        find, replacement = (_literal(argument) for argument in call.args)
        regex = _literal(call.keywords[0].value) if call.keywords else False
    except InvalidManualEdit:
        return False
    return find == r"\s+" and replacement == " " and regex is True


def _compile_assignment(statement: ast.Assign) -> list[ManualEditStep]:
    if len(statement.targets) != 1:
        raise InvalidManualEdit("Assign edits to one DataFrame column at a time.")
    target = statement.targets[0]
    column = _column_reference(target)
    value = statement.value

    if column is not None:
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "decode_escaped_text":
            if len(value.args) != 1 or not _same_column(value.args[0], column):
                raise InvalidManualEdit("Use decode_escaped_text(df['column']) for the assigned column.")
            if any(keyword.arg != "remove_emoji_codes" for keyword in value.keywords) or len(value.keywords) > 1:
                raise InvalidManualEdit("decode_escaped_text() only supports the remove_emoji_codes option.")
            remove_emoji_codes = (
                _literal(value.keywords[0].value) if value.keywords else False
            )
            if not isinstance(remove_emoji_codes, bool):
                raise InvalidManualEdit("remove_emoji_codes must be true or false.")
            return [
                _step(
                    StepType.decode_escaped_text,
                    {"column": column, "remove_emoji_codes": remove_emoji_codes},
                    f"Decode escaped text in {column}",
                )
            ]

        if (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Attribute)
            and value.func.attr == "strip"
            and not value.args
            and not value.keywords
        ):
            receiver = value.func.value
            if (
                isinstance(receiver, ast.Attribute)
                and receiver.attr == "str"
                and _same_column(receiver.value, column)
            ):
                return [
                    _step(
                        StepType.trim_whitespace,
                        {"column": column},
                        f"Trim and collapse whitespace in {column}",
                    )
                ]
            if (
                isinstance(receiver, ast.Attribute)
                and receiver.attr == "str"
                and isinstance(receiver.value, ast.Call)
                and isinstance(receiver.value.func, ast.Attribute)
                and receiver.value.func.attr == "replace"
            ):
                replace_call = receiver.value
                if _is_whitespace_replace(replace_call, column):
                    return [
                        _step(
                            StepType.trim_whitespace,
                            {"column": column},
                            f"Trim and collapse whitespace in {column}",
                        )
                    ]
                replacement_step = _compile_replace(replace_call, column)
                return [
                    replacement_step,
                    _step(
                        StepType.trim_whitespace,
                        {"column": column},
                        f"Trim and collapse whitespace in {column}",
                    ),
                ]

        if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute):
            method = value.func.attr
            receiver = value.func.value
            if method == "replace":
                return [_compile_replace(value, column)]
            if method == "fillna" and _same_column(receiver, column):
                if value.keywords or len(value.args) != 1:
                    raise InvalidManualEdit("Use fillna() with one constant or this column's mean(), median(), or mode().")
                fill_value = value.args[0]
                if isinstance(fill_value, ast.Call) and isinstance(fill_value.func, ast.Attribute):
                    strategy = fill_value.func.attr
                    if (
                        strategy in {"mean", "median", "mode"}
                        and not fill_value.args
                        and not fill_value.keywords
                        and _same_column(fill_value.func.value, column)
                    ):
                        return [
                            _step(
                                StepType.fill_nulls,
                                {"column": column, "strategy": strategy},
                                f"Fill missing values in {column} with the {strategy}",
                            )
                        ]
                return [
                    _step(
                        StepType.fill_nulls,
                        {"column": column, "strategy": "constant", "value": _literal(fill_value)},
                        f"Fill missing values in {column}",
                    )
                ]
            if method == "astype" and _same_column(receiver, column):
                if len(value.args) != 1 or value.keywords:
                    raise InvalidManualEdit("Use astype() with one supported type.")
                target_type = value.args[0]
                if isinstance(target_type, ast.Name):
                    type_name = target_type.id
                else:
                    type_name = _literal(target_type)
                types = {
                    "int": "integer",
                    "int64": "integer",
                    "integer": "integer",
                    "float": "float",
                    "float64": "float",
                    "str": "text",
                    "string": "text",
                    "text": "text",
                    "bool": "boolean",
                    "boolean": "boolean",
                    "date": "date",
                    "datetime64[ns]": "date",
                }
                if not isinstance(type_name, str) or type_name.lower() not in types:
                    raise InvalidManualEdit("Supported cast types are integer, float, text, boolean, and date.")
                return [
                    _step(
                        StepType.cast_type,
                        {"column": column, "to": types[type_name.lower()]},
                        f"Convert {column} to {types[type_name.lower()]}",
                    )
                ]

    if isinstance(target, ast.Name) and target.id == "df":
        if isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name) and value.value.id == "df":
            condition = value.slice
            if isinstance(condition, ast.Call) and isinstance(condition.func, ast.Attribute):
                keep_missing = condition.func.attr == "isna"
                keep_present = condition.func.attr == "notna"
                condition_column = _column_reference(condition.func.value)
                if (
                    (keep_missing or keep_present)
                    and condition_column is not None
                    and not condition.args
                    and not condition.keywords
                ):
                    operation = "not_missing" if keep_missing else "is_missing"
                    return [
                        _step(
                            StepType.drop_rows_where,
                            {"column": condition_column, "op": operation},
                            f"Keep rows where {condition_column} is {'missing' if keep_missing else 'not missing'}",
                        )
                    ]
        if (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Attribute)
            and value.func.attr == "dropna"
            and isinstance(value.func.value, ast.Name)
            and value.func.value.id == "df"
        ):
            if value.args or len(value.keywords) != 1 or value.keywords[0].arg != "subset":
                raise InvalidManualEdit("Use df = df.dropna(subset=['column']) to remove rows with missing values.")
            subset = value.keywords[0].value
            columns = (
                [_literal(item) for item in subset.elts]
                if isinstance(subset, (ast.List, ast.Tuple))
                else [_literal(subset)]
            )
            if not columns or not all(isinstance(item, str) and item for item in columns):
                raise InvalidManualEdit("dropna subset must contain one or more column names.")
            return [
                _step(
                    StepType.drop_rows_where,
                    {"column": item, "op": "is_missing"},
                    f"Remove rows where {item} is missing",
                )
                for item in columns
            ]

    raise InvalidManualEdit(
        "That edit is not supported. Use a supported column assignment or a missing-value row filter."
    )


def compile_manual_edit(expression: str) -> list[ManualEditStep]:
    try:
        parsed = ast.parse(expression.strip(), mode="exec")
    except SyntaxError as exc:
        raise InvalidManualEdit("Enter supported Pandas-style edit assignments, one per line.") from exc
    if not parsed.body or any(not isinstance(statement, ast.Assign) for statement in parsed.body):
        raise InvalidManualEdit("Enter one or more supported assignments, one per line.")

    edits = []
    for statement in parsed.body:
        edits.extend(_compile_assignment(statement))
    return edits
