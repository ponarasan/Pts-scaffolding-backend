import secrets
from datetime import date


def generate_number(prefix: str, on: date | None = None) -> str:
    """Create a readable, collision-resistant business reference number."""
    day = (on or date.today()).strftime("%Y%m%d")
    return f"{prefix}-{day}-{secrets.token_hex(3).upper()}"
