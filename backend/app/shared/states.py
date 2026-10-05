# Same list as frontend/src/lib/states.ts: "<GST state code>-<name>".
STATES = [
    "01-Jammu and Kashmir",
    "02-Himachal Pradesh",
    "03-Punjab",
    "04-Chandigarh",
    "05-Uttarakhand",
    "06-Haryana",
    "07-Delhi",
    "08-Rajasthan",
    "09-Uttar Pradesh",
    "10-Bihar",
    "11-Sikkim",
    "12-Arunachal Pradesh",
    "13-Nagaland",
    "14-Manipur",
    "15-Mizoram",
    "16-Tripura",
    "17-Meghalaya",
    "18-Assam",
    "19-West Bengal",
    "20-Jharkhand",
    "21-Odisha",
    "22-Chhattisgarh",
    "23-Madhya Pradesh",
    "24-Gujarat",
    "26-Dadra and Nagar Haveli and Daman and Diu",
    "27-Maharashtra",
    "29-Karnataka",
    "30-Goa",
    "31-Lakshadweep",
    "32-Kerala",
    "33-Tamil Nadu",
    "34-Puducherry",
    "35-Andaman and Nicobar Islands",
    "36-Telangana",
    "37-Andhra Pradesh",
    "38-Ladakh",
    "97-Other Territory",
]


def state_for_code(code: str) -> str | None:
    return next((s for s in STATES if s.startswith(code + "-")), None)


def state_by_name(name: str | None) -> str | None:
    """'Maharashtra', 'MAHARASHTRA (27)' or '27' → '27-Maharashtra'; None when it isn't recognisable."""
    if not name:
        return None
    text = name.strip().lower()
    digits = "".join(c for c in text if c.isdigit())
    if len(digits) == 2 and (found := state_for_code(digits)):
        return found
    letters = " ".join("".join(c if c.isalpha() else " " for c in text).split())
    for s in STATES:
        if s.split("-", 1)[1].lower() == letters:
            return s
    return None
