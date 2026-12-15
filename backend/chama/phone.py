import re


def normalize_phone(raw):
    """Return Kenyan MSISDN as 2547XXXXXXXX / 2541XXXXXXXX or raise ValueError."""
    s = re.sub(r"[\s\-()]", "", str(raw or ""))
    if s.startswith("+"):
        s = s[1:]
    if s.startswith("0"):
        s = "254" + s[1:]
    elif re.fullmatch(r"[17]\d{8}", s):
        s = "254" + s
    if not re.fullmatch(r"254[17]\d{8}", s):
        raise ValueError("Enter a valid Kenyan phone number, e.g. 0712345678")
    return s
