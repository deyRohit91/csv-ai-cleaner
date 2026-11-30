from app.exceptions.base import AppException


class DatasetNotFound(AppException):
    status_code = 404
    code = "DATASET_NOT_FOUND"
    default_message = "Dataset not found"


class DatasetNotCleaned(AppException):
    status_code = 409
    code = "DATASET_NOT_CLEANED"
    default_message = "Dataset has not been cleaned yet. Apply a plan first."


class PlanNotFound(AppException):
    status_code = 404
    code = "PLAN_NOT_FOUND"
    default_message = "No cleaning plan exists for this dataset yet"


class ActiveRunExists(AppException):
    status_code = 409
    code = "ACTIVE_RUN_EXISTS"
    default_message = "A cleaning run is already active for this dataset"


class RunNotFound(AppException):
    status_code = 404
    code = "RUN_NOT_FOUND"
    default_message = "Cleaning run not found"


class GoldTableNotBuilt(AppException):
    status_code = 409
    code = "GOLD_TABLE_NOT_BUILT"
    default_message = "Gold analytics have not been built for this dataset"


class GoldTableStale(AppException):
    status_code = 409
    code = "GOLD_TABLE_STALE"
    default_message = "Gold analytics are stale; rebuild them from the latest cleaned data"


class InvalidPlan(AppException):
    status_code = 422
    code = "INVALID_PLAN"
    default_message = "The cleaning plan is invalid"


class InvalidInspectionQuery(AppException):
    status_code = 422
    code = "INVALID_INSPECTION_QUERY"
    default_message = "This read-only inspection expression is not supported"


class InvalidManualEdit(AppException):
    status_code = 422
    code = "INVALID_MANUAL_EDIT"
    default_message = "This manual edit is not supported"


class CleaningStepFailed(AppException):
    status_code = 500
    code = "CLEANING_STEP_FAILED"
    default_message = "A cleaning step failed; no cleaned output was saved"


class UnsupportedStep(AppException):
    status_code = 422
    code = "UNSUPPORTED_STEP"
    default_message = "This step type is not supported"

class ColumnNotFound(AppException):
    status_code = 422
    code = "COLUMN_NOT_FOUND"
    default_message = "Column not found"


class TextColumnRequired(AppException):
    status_code = 422
    code = "TEXT_COLUMN_REQUIRED"
    default_message = "This analysis needs a text column"    