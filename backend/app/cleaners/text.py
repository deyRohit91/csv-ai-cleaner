import re

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.cleaners.helpers import requested_columns, resolve_text_columns
from app.domain.enums import StepType
from app.utils.dataframe import to_object_nullable
from app.utils.dtypes import is_text_series
from app.utils.text import texts_of

SURROGATE_PAIR = re.compile(
    r"\\{1,2}u([dD][89aAbB][0-9a-fA-F]{2})\\{1,2}u([dD][cCdDeEfF][0-9a-fA-F]{2})"
)
SURROGATE_ESCAPE = re.compile(r"\\{1,2}u[dD][89a-fA-F][0-9a-fA-F]{2}")
UNICODE_ESCAPE = re.compile(r"\\{1,2}u([0-9a-fA-F]{4})")
LINEBREAK_ESCAPE = re.compile(r"\\{1,2}(?:r\\{1,2}n|[nr])")
TAB_ESCAPE = re.compile(r"\\{1,2}t")


def _decode_escaped_text(text: str, remove_emoji_codes: bool = False) -> tuple[str, int]:
    def combine_surrogates(match: re.Match[str]) -> str:
        high, low = (int(match.group(i), 16) for i in (1, 2))
        return chr(0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00))

    if remove_emoji_codes:
        text, removed_surrogates = SURROGATE_ESCAPE.subn("", text)
        pairs = 0
    else:
        text, pairs = SURROGATE_PAIR.subn(combine_surrogates, text)
        removed_surrogates = 0

    def decode_codepoint(match: re.Match[str]) -> str:
        codepoint = int(match.group(1), 16)
        if codepoint == 0x2019:
            return "'"
        if codepoint == 0x00A0:
            return " "
        return "\uFFFD" if 0xD800 <= codepoint <= 0xDFFF else chr(codepoint)

    text, unicode_escapes = UNICODE_ESCAPE.subn(decode_codepoint, text)
    text, linebreaks = LINEBREAK_ESCAPE.subn(" ", text)
    text, tabs = TAB_ESCAPE.subn(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text, pairs * 2 + removed_surrogates + unicode_escapes + linebreaks + tabs


class TrimWhitespace(BaseCleaner):
    step_type = StepType.trim_whitespace

    def apply(self, df, params):
        columns, missing = resolve_text_columns(df, params)
        out = df.copy()
        for col in columns:
            cleaned = out[col].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
            out[col] = to_object_nullable(cleaned)
        note = f"Trimmed and collapsed spaces in {len(columns)} text column(s)"
        if missing:
            note += f" (not found: {', '.join(missing)})"
        return CleanOutcome(out, note)


class DecodeEscapedText(BaseCleaner):
    step_type = StepType.decode_escaped_text

    def apply(self, df, params):
        columns, missing = resolve_text_columns(df, params)
        remove_emoji_codes = params.get("remove_emoji_codes", False)
        if not isinstance(remove_emoji_codes, bool):
            return self.skip(df, "'remove_emoji_codes' must be true or false")
        if not columns:
            return self.skip(df, "No matching text columns")

        out = df.copy()
        decoded_count = 0
        for column in columns:
            decoded_values = []
            for text in texts_of(df[column]):
                decoded, count = (
                    _decode_escaped_text(text, remove_emoji_codes)
                    if text is not None
                    else (None, 0)
                )
                decoded_values.append(decoded)
                decoded_count += count
            out[column] = pd.Series(decoded_values, index=df.index, dtype=object)

        action = "Decoded and removed" if remove_emoji_codes else "Decoded"
        note = f"{action} {decoded_count} escaped sequence(s) in {', '.join(columns)}"
        if missing:
            note += f" (not found: {', '.join(missing)})"
        return CleanOutcome(out, note)


class ChangeCase(BaseCleaner):
    step_type = StepType.change_case
    MODES = {"lower", "upper", "title"}

    def apply(self, df, params):
        requested = requested_columns(params)
        mode = str(params.get("mode", "")).lower()
        if not requested:
            return self.skip(df, "No column specified")
        if mode not in self.MODES:
            return self.skip(df, "mode must be lower, upper or title")
        out = df.copy()
        done, missing = [], []
        for col in requested:
            if col not in out.columns:
                missing.append(col)
            elif is_text_series(out[col]):
                converted = getattr(out[col].astype("string").str, mode)()
                out[col] = to_object_nullable(converted)
                done.append(col)
        if not done:
            return self.skip(df, "No matching text column")
        note = f"Changed {', '.join(done)} to {mode} case"
        if missing:
            note += f" (not found: {', '.join(missing)})"
        return CleanOutcome(out, note)