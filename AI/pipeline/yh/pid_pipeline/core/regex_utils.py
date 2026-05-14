# Adapted from Azure-Samples/digitization-of-piping-and-instrument-diagrams
# Original path: src/app/utils/regex_utils.py
# License: MIT (Microsoft Corporation)
import re


def does_string_contain_only_one_number_or_one_fraction(string: str) -> bool:
    """Return True iff the string is a single number or a single fraction like '3/4'."""
    expression = r"^[\s]*([0-9]+|[0-9]+/[0-9]+)[\s]*$"
    return bool(re.search(expression, string))


def does_string_contain_at_least_one_number_and_one_letter(string: str) -> bool:
    """Return True iff the string has at least one digit AND at least one letter."""
    expression = r"^(?=.*[a-zA-Z])(?=.*[0-9])"
    return bool(re.search(expression, string))


def is_symbol_text_invalid(string: str) -> bool:
    """Return True iff the string matches known 'invalid' patterns (measurement literals)."""
    expression_multiply_inches = r"^([0-9]+|[0-9]+/[0-9]+)[\"|%|*]*[\s]*[xX][\s]*.*([0-9]+|[0-9]+/[0-9]+)[\"|%|*]*.*$"
    if bool(re.search(expression_multiply_inches, string)):
        return True
    expression_single_inches = r"^([0-9]+|[0-9]+/[0-9]+)[\"%*]+$"
    if bool(re.search(expression_single_inches, string)):
        return True
    return False
