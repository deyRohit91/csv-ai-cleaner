from app.exceptions.base import AppException


class InvalidFileType(AppException):
    status_code = 400
    code = "INVALID_FILE_TYPE"
    default_message = "Only .csv, .tsv and .txt files are supported"


class EmptyFileError(AppException):
    status_code = 400
    code = "EMPTY_FILE"
    default_message = "The file has no data"


class FileTooLarge(AppException):
    status_code = 413
    code = "FILE_TOO_LARGE"
    default_message = "The file is larger than the allowed upload size"


class EncodingError(AppException):
    status_code = 400
    code = "ENCODING_ERROR"
    default_message = "Could not read the file encoding"


class CsvParseError(AppException):
    status_code = 400
    code = "CSV_PARSE_ERROR"
    default_message = "Could not parse the file as CSV"