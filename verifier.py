"""Email syntax and domain-DNS checks. No email is sent and no SMTP probing is performed."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import dns.exception
import dns.resolver

MAX_IMPORT_BYTES = 25 * 1024 * 1024
MAX_ADDRESSES = 100_000
_LOCAL_PART_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$")


@dataclass(frozen=True)
class VerificationResult:
    email: str
    status: str
    detail: str


def normalize_email(value: str) -> str:
    """Trim whitespace and remove a common surrounding angle-bracket wrapper."""
    return value.strip().strip("<>").strip()


def validate_syntax(address: str) -> tuple[bool, str]:
    """Perform practical email syntax checks; this does not prove a mailbox exists."""
    address = normalize_email(address)
    if not address or len(address) > 254:
        return False, "Address is empty or longer than 254 characters."
    if address.count("@") != 1:
        return False, "Address must contain exactly one @ sign."

    local, domain = address.rsplit("@", 1)
    if not local or len(local) > 64:
        return False, "Local part must contain 1–64 characters."
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False, "Local part cannot start/end with a dot or contain consecutive dots."
    if not _LOCAL_PART_RE.fullmatch(local):
        return False, "Local part contains unsupported characters."

    try:
        ascii_domain = domain.rstrip(".").encode("idna").decode("ascii")
    except UnicodeError:
        return False, "Domain is not a valid internationalized domain name."
    if not ascii_domain or len(ascii_domain) > 253:
        return False, "Domain is empty or too long."
    labels = ascii_domain.split(".")
    if len(labels) < 2:
        return False, "Domain must contain at least one dot."
    for label in labels:
        if not label or len(label) > 63 or label.startswith("-") or label.endswith("-"):
            return False, "Domain contains an invalid label."
        if not re.fullmatch(r"[A-Za-z0-9-]+", label):
            return False, "Domain contains unsupported characters."
    return True, "Syntax looks valid."


def check_domain_dns(address: str, timeout: float = 3.0) -> VerificationResult:
    """Check whether the domain advertises MX or an implicit A/AAAA mail route.

    DNS results are indicative only. This intentionally does not connect to SMTP
    servers or attempt recipient/mailbox enumeration.
    """
    address = normalize_email(address)
    valid, detail = validate_syntax(address)
    if not valid:
        return VerificationResult(address, "Invalid", detail)

    domain = address.rsplit("@", 1)[1].rstrip(".")
    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = timeout
        resolver.lifetime = timeout
        resolver.resolve(domain, "MX")
        return VerificationResult(address, "MX found", "Domain publishes an MX record; mailbox existence is unknown.")
    except dns.resolver.NXDOMAIN:
        return VerificationResult(address, "No mail route", "Domain does not exist (NXDOMAIN).")
    except dns.resolver.NoAnswer:
        # Per SMTP conventions a domain without MX can use its address records.
        for record_type in ("A", "AAAA"):
            try:
                resolver.resolve(domain, record_type)
                return VerificationResult(address, "Fallback route", f"No MX record; domain has a {record_type} record. Mailbox existence is unknown.")
            except dns.resolver.NXDOMAIN:
                return VerificationResult(address, "No mail route", "Domain does not exist (NXDOMAIN).")
            except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
                continue
            except (dns.exception.Timeout, dns.resolver.LifetimeTimeout):
                return VerificationResult(address, "DNS error", "DNS lookup timed out; retry may help.")
        return VerificationResult(address, "No mail route", "No MX, A, or AAAA records were found.")
    except dns.resolver.NoNameservers:
        return VerificationResult(address, "DNS error", "No DNS nameservers could answer the query.")
    except (dns.exception.Timeout, dns.resolver.LifetimeTimeout):
        return VerificationResult(address, "DNS error", "DNS lookup timed out; retry may help.")
    except dns.exception.DNSException as exc:
        return VerificationResult(address, "DNS error", f"DNS lookup failed: {exc.__class__.__name__}.")


def parse_addresses(text: str, filename: str = "") -> list[str]:
    """Parse TXT or CSV content, de-duplicating addresses case-insensitively."""
    if len(text.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise ValueError("Import exceeds the 25 MB size limit.")

    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return []
        header = [cell.strip().lower() for cell in rows[0]]
        email_col = next((i for i, cell in enumerate(header) if cell in {"email", "e-mail", "email address", "email_address"}), 0)
        has_header = any(cell in {"email", "e-mail", "email address", "email_address"} for cell in header)
        data_rows = rows[1:] if has_header else rows
        values = [row[email_col] for row in data_rows if len(row) > email_col]
    else:
        values = text.splitlines()

    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        # For plain lists, allow a CSV-like comma/semicolon-separated paste too.
        candidates: Iterable[str] = re.split(r"[,;\t]", value) if suffix != ".csv" else (value,)
        for candidate in candidates:
            email = normalize_email(candidate.strip().strip('"\''))
            if email and email.casefold() not in seen:
                seen.add(email.casefold())
                result.append(email)
                if len(result) > MAX_ADDRESSES:
                    raise ValueError("Import exceeds the 100,000-address limit.")
    return result
