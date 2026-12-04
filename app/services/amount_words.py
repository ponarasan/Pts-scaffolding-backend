"""Convert a rupee amount to words for invoices and receipts (Indian system)."""
from decimal import Decimal

from .money import as_decimal

ONES = [
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]
TENS = [
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
]


def _two_digits(number: int) -> str:
    if number < 20:
        return ONES[number]
    return (TENS[number // 10] + " " + ONES[number % 10]).strip()


def _three_digits(number: int) -> str:
    parts = []
    if number >= 100:
        parts.append(f"{ONES[number // 100]} Hundred")
        number %= 100
    if number:
        parts.append(_two_digits(number))
    return " ".join(parts)


def _integer_words(number: int) -> str:
    if number == 0:
        return "Zero"
    parts = []
    crore = number // 10_000_000
    number %= 10_000_000
    lakh = number // 100_000
    number %= 100_000
    thousand = number // 1000
    number %= 1000
    if crore:
        parts.append(f"{_integer_words(crore)} Crore")
    if lakh:
        parts.append(f"{_two_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two_digits(thousand)} Thousand")
    if number:
        parts.append(_three_digits(number))
    return " ".join(parts)


def amount_in_words(value) -> str:
    amount = as_decimal(value)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    words = f"Rupees {_integer_words(rupees)}"
    if paise:
        words += f" and {_two_digits(paise)} Paise"
    return words + " Only"
