from app.utils.naming import to_snake_case

# Columns like these must stay text: casting to numbers would drop leading zeros.
IDENTIFIER_TOKENS = {
    "id", "phone", "mobile", "zip", "pin", "pincode", "code", "account",
    "acc", "number", "no", "aadhaar", "pan", "ssn", "isbn", "sku",
}


def is_identifier_name(name) -> bool:
    return any(token in IDENTIFIER_TOKENS for token in to_snake_case(name).split("_"))