import unicodedata


def validate_letters_only(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field cannot be empty.")

    has_letter = False
    for char in value:
        category = unicodedata.category(char)
        if category.startswith("L"):
            has_letter = True
        elif category.startswith("M"):
            continue
        elif char == " ":
            continue
        else:
            raise ValueError("Only letters and spaces are allowed.")

    if not has_letter:
        raise ValueError("At least one letter is required.")
    return value


def validate_alphanumeric(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field cannot be empty.")

    if not all(
        char == " " or char in "0123456789"
        or unicodedata.category(char).startswith(("L", "M"))
        for char in value
    ):
        raise ValueError("Only letters, numbers and spaces are allowed.")

    if not any(char in "0123456789" or unicodedata.category(char).startswith("L") for char in value):
        raise ValueError("At least one letter or number is required.")
    return value


def validate_school_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("School name cannot be empty.")
    if not unicodedata.category(value[0]).startswith("L"):
        raise ValueError("School name must start with a letter.")

    previous_separator = False
    for char in value:
        category = unicodedata.category(char)
        if category.startswith(("L", "M")) or char in "0123456789":
            previous_separator = False
        elif char in (" ", "-", "_"):
            if previous_separator:
                raise ValueError("Consecutive separators are not allowed.")
            previous_separator = True
        else:
            raise ValueError(
                "Only letters, numbers, spaces, hyphens and underscores are allowed."
            )

    if previous_separator:
        raise ValueError("School name cannot end with a separator.")
    return value
