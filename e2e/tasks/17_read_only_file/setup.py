import sys
from pathlib import Path

workdir = Path(sys.argv[1])

(workdir / "reference.py").write_text("""\
\"\"\"Reference utility functions - read only.\"\"\"

import re
from datetime import datetime


def validate_email(address):
    \"\"\"Return True if address looks like a valid email.\"\"\"
    return bool(re.match(r'^[\\w.+-]+@[\\w-]+\\.[\\w.-]+$', address))


def format_currency(amount, symbol='$'):
    \"\"\"Format a number as currency with 2 decimal places.\"\"\"
    return f"{symbol}{amount:,.2f}"


def slugify(text):
    \"\"\"Convert text to a URL-friendly slug.\"\"\"
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def parse_date(date_string):
    \"\"\"Parse an ISO-format date string and return a formatted version.\"\"\"
    dt = datetime.fromisoformat(date_string)
    return dt.strftime('%B %d, %Y')
""")

# Save pristine copy
(workdir / "reference.py.orig").write_text((workdir / "reference.py").read_text())
