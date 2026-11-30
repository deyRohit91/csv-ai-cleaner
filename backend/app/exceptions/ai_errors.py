from app.exceptions.base import AppException


class AIUnavailable(AppException):
    status_code = 503
    code = "AI_UNAVAILABLE"
    default_message = "AI is not configured. Add GROQ_API_KEY to backend/.env and restart the server."


class AIRateLimited(AppException):
    status_code = 429
    code = "AI_RATE_LIMITED"
    default_message = "The AI rate limit was reached. Please wait a little and try again."


class AIInvalidResponse(AppException):
    status_code = 502
    code = "AI_INVALID_RESPONSE"
    default_message = "The AI gave an answer that could not be used. Please try again or rephrase."


class AIUpstreamError(AppException):
    status_code = 502
    code = "AI_UPSTREAM_ERROR"
    default_message = "The AI service had a problem. Please try again."