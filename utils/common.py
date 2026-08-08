import re
import os
import json
import hashlib
import pandas as pd
from pathlib import Path
from functools import lru_cache
from difflib import SequenceMatcher
# from Crypto.Cipher import AES
# from Crypto.Hash import MD5
from binascii import unhexlify
from typing import BinaryIO
from datetime import datetime, date
from collections import OrderedDict
from typing import Dict, Tuple, List, Optional, Union, Set

from config.settings import settings
from .repository import is_canonical_account


month_map = {
    "january": "01", "february": "02", "march": "03", "april": "04",
    "may": "05", "june": "06", "july": "07", "august": "08",
    "september": "09", "october": "10", "november": "11", "december": "12"
}

payment_status_map = {
    "PAYS_AS_AGREED": "OK", "CURRENT": "OK", "DAYSLATE_30": "30", "DAYSLATE_60": "60",
    "DAYSLATE_90": "90", "DAYSLATE_120": "120", "DAYSLATE_150": "150", "DAYSLATE_180": "180", "COLLECTION": "CO",
    "CHARGE_OFF": "CO", "COLLECTION_CHARGEOFF": "CO", "FORECLOSURE": "RF", "REPOSSESSION": "RF", 
    "PAYMENT_PLAN": "PP", "VOLUNTARY_SURRENDER": "VS", "BANKRUPTCY": "BK", "TOO_NEW_TO_RATE": "TNTR",
    "ZERO_BAL_AND_CURR_ACCT": "ZBCA", "NO_DATA": "", "NOT_REPORTED": "", "UNAVAILABLE": "", "1": "30",
    "2": "60", "3": "90", "4": "120", "5": "150", "6": "180", "9": "CO", "U": "", "C": "OK", "30Late": "30",
    "60Late": "60", "90Late": "90", "120Late": "120", "150Late": "150", "180Late": "180", "ChargeOff": "CO",
}

DISPUTE_REASON = [
    "Paid in Full",
    "Settled with Furnisher",
    "Settled with Collection Agency",
    "Reporting a balance after a 1099-C discharge",
    "Duplicate Accounts",
    "Debt buyer and original creditor reporting a balance",
    "Identity Theft Victim",
    "Debt discharged in bankruptcy, reporting a balance",
    "Unknown account",
    "Outdated Account",
    "Mixed File",
    "Authorized User",
    "Cares Act - Student Loan",
    "Student Loan Deferred/Forbearance",
    "Request for Status Verification",
    "Don't Recall Being Late",
    # Some historical systems used this label; we still reevaluate them.
    "Included in Bankruptcy",
    # Internal name used in mapping:
    "Balance Incorrect",
]

FCRA_REASON = [
    "Paid in Full",
    "Settled with Furnisher",
    "Settled with Collection Agency",
    "Reporting a balance after a 1099-C discharge",
    "Duplicate Accounts",
    "Debt buyer and original creditor reporting a balance",
    "Identity Theft Victim",
    "Debt discharged in bankruptcy, reporting a balance",
    "Unknown account",
    "Outdated Account",
    "Mixed File",
    "Authorized User",
    "Cares Act - Student Loan"
]

BANKRUPTCY_PATTERN = re.compile(
    r"\b(chapter\s*7|chapter\s*13|ch[-\s]*7|ch[-\s]*13)\b",
    re.IGNORECASE,
)


class CustomException(Exception):
    def __init__(self, status_code, message):
        self.status_code = status_code
        self.message = message
        super().__init__(self.message)
        
        
class BureauTemplate:
    @staticmethod
    def empty():
        return {
            "bureau": "",
            "name": "",
            "also_known_as": "",
            "c_address": "",
            "p_address": [],
            "c_employer": [],
            "p_employer": "",
            "birth_year": "",
            "credit_score": 0,
            "credit_report_date": "",
            "positive": 0,
            "negative": 0,
            "account_history": {},
            "inquiry": [],
            "public_record": [],
            "summary": {},
        }
        

def parse_date(date_string: str | int | float | None) -> datetime | int | None:
    if not date_string:
        return None

    # Handle numeric timestamps (including negative)
    if isinstance(date_string, (int, float)) or (
        isinstance(date_string, str)
        and date_string.lstrip("-").isdigit()
    ):
        ts = int(date_string)
        current_year = datetime.now().year

        # Detect unix timestamps (positive or negative)
        # 10+ digits usually means timestamp
        if abs(ts) > current_year + 10:
            try:
                # Milliseconds → seconds
                if abs(ts) > 10_000_000_000:
                    ts = ts / 1000

                return datetime.fromtimestamp(ts)

            except (OverflowError, OSError, ValueError):
                return None
        else:
            # Year only
            return ts

    formats = [
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%m/%d/%Y",
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%m-%d-%Y",
        "%H:%M:%S",
        "%H:%M",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(str(date_string), fmt)
        except ValueError:
            continue

    return None


def generate_case_id(seed: str) -> str:
    return hashlib.sha1(seed.encode()).hexdigest()[:10]


def get_positive_negative_account(account_details: Dict) -> Tuple[bool, str]:
    """
    https://trello.com/c/y6HqRNFw/563-positive-account-no-fcra-violation
    Get Positive/Negative Accounts.
    Args:
        account_details: Account details extracted from report.
    Returns:
        (is_negative, reason)
    """

    NEGATIVE_FLAGS = {"CO", "CHARGE OFF", "CHARGEOFF"}
    LATE_BUCKETS = {"30", "60", "90", "120", "150", "180"}

    def normalize(value) -> str:
        return str(value or "").strip().lower()

    def is_late_payment(status: str) -> bool:
        status = normalize(status)
        return any(
            re.search(rf"\b{bucket}\b", status) or status.startswith(bucket)
            for bucket in LATE_BUCKETS
        )

    def is_charge_off(status: str) -> bool:
        status = normalize(status)
        return (
            "charge off" in status or
            "charge-off" in status or
            "charged off" in status or
            "not more than two payments past due" in status
        )

    pay_status = normalize(account_details.get("pay_status"))
    pay_history: List[Dict] = account_details.get("pay_history") or []

    # -----------------------
    # 1) Explicit Derogatory
    # -----------------------
    if account_details.get("derogatory") is True:
        return True, "Derogatory Account"

    # -----------------------
    # 2) Charge Off
    # -----------------------
    if is_charge_off(pay_status):
        return True, "Charge-off account"

    # -----------------------
    # 3) Payment History Scan
    # -----------------------
    for entry in pay_history:
        status = normalize(entry.get("status"))

        if status.upper() in NEGATIVE_FLAGS:
            return True, status

        if is_late_payment(status):
            return True, f"Late Payment ({status})"

    # -----------------------
    # 4) Collection Agency Check (DB)
    # -----------------------
    # if await is_collection_account(account_details):
    #     return True, "Collection Agency"

    # -----------------------
    # 5) Collection Keyword Check
    # -----------------------
    acc_type = normalize(account_details.get("account_type"))
    acc_type_details = normalize(account_details.get("account_type_details"))

    if (
        "unknown" not in acc_type and
        "unknown" not in acc_type_details and
        ("collection" in acc_type or "collection" in acc_type_details)
    ):
        return True, "Collection Agency"

    # -----------------------
    # 6) Positive Account
    # -----------------------
    return False, "-"


def get_appropriate_value_form_list(
    raw_list: List[Dict],
    bureau_name: str,
    primary: Optional[Dict] = None,
    secondary: Optional[Dict] = None,
) -> List:
    if secondary:
        return [sub_dict[primary['value']] for sub_dict in raw_list
                if sub_dict['Source']['Bureau']['abbreviation'] == bureau_name
                and sub_dict[secondary['key']]['abbreviation'] == secondary['value']]
    elif primary and primary.get('key') and primary.get('value'):
        return [sub_dict[primary['value']] for sub_dict in raw_list
                if sub_dict[primary['key']]['Source']['Bureau']['abbreviation'] == bureau_name]
    elif primary and primary.get('value'):
        if isinstance(raw_list, dict):
            return [raw_list[primary['value']]] if raw_list['Source']['Bureau']['abbreviation'] == bureau_name else []
        else:
            return [sub_dict[primary['value']] for sub_dict in raw_list
                    if sub_dict['Source']['Bureau']['abbreviation'] == bureau_name]
    else:
        return [
            sub_dict
            for sub_dict in raw_list
            if (
                       sub_dict['Source']
                       and sub_dict['Source']['Bureau']['abbreviation'] == bureau_name
               ) or (
                       not sub_dict['Source']
                       and sub_dict.get('bureau') == bureau_name
               )
        ]

    
def get_appropriate_address_and_employer_value_form_list(
    raw_list: List[Dict],
    bureau_name: str,
    primary: Optional[Dict] = None,
    secondary: Optional[Dict] = None,
) -> List:
    results = []

    for sub_dict in raw_list:
        if sub_dict is None:
            continue

        source = sub_dict.get("Source", {})
        bureau = source.get("Bureau", {})
        bureau_abbreviation = bureau.get("abbreviation")

        # Match bureau name
        if bureau_abbreviation != bureau_name and sub_dict.get("bureau") != bureau_name:
            continue

        # Check secondary match if provided
        if secondary:
            sec_data = sub_dict.get(secondary["key"])
            if not isinstance(sec_data, dict) or sec_data.get("abbreviation") != secondary["value"]:
                continue

        # Extract value if primary provided
        if primary and "value" in primary:
            value = sub_dict.get(primary["value"])
            if value is not None:
                results.append(value)
        else:
            # Append full sub_dict if no primary
            results.append(sub_dict)

    return results


def extract_names(bureau_data: list, bureau_name: str) -> dict:
    primary_name: str | None = None
    aka_names: list[str] = []

    data = get_appropriate_value_form_list(bureau_data, bureau_name) or []

    AKA_TYPES = {"Also Known As", "Former", "Nickname"}

    for record in data:
        if not isinstance(record, dict):
            continue

        name_obj = record.get("Name") or {}
        name_type = (
            (record.get("NameType") or {})
            .get("description", "")
            .strip()
        )

        full_name = name_format(name_obj)
        if not full_name:
            continue

        # ---- Primary name handling ----
        if name_type == "Primary":
            if not primary_name:
                primary_name = full_name
            else:
                # multiple primary names → treat as AKA
                aka_names.append(full_name)

        # ---- AKA handling ----
        elif name_type in AKA_TYPES:
            aka_names.append(full_name)

    return {
        "primary_name": primary_name,
        "aka_name": aka_names,
    }


def format_address(address: Dict, is_letter_format: bool = False) -> str:
    unparsed_street = address.get("unparsedStreet", "")

    if unparsed_street:
        street_address = unparsed_street
    else:
        parts = [
            address.get("houseNumber", ""),
            address.get("direction", ""),
            address.get("streetName", ""),
            address.get("streetType", ""),
        ]

        # Join the parts that are not empty
        street_address = " ".join(filter(None, parts))

    # Add unit if present
    unit = address.get("unit", "")
    if unit:
        street_address += f" Unit {unit}"

    # Initialize the full address with street address
    city = address.get("city", "")
    state_code = address.get("stateCode", "")
    postal_code = address.get("postalCode", "")

    # Construct the full address
    full_address = street_address
    if city:
        full_address += f"\n{city}" if is_letter_format else f", {city}"
    if state_code:
        full_address += f", {state_code}"
    if postal_code:
        full_address += f" {postal_code}"

    return full_address.strip()


def name_format(name: Dict) -> str:
    full_name = ""
    first = name.get("first", "")
    middle = name.get("middle", "")
    last = name.get("last", "")
    if first:
        full_name += f"{first}"
    if middle:
        full_name += f" {middle}"
    if last:
        full_name += f" {last}"

    return full_name.strip()


def remove_at_sign_from_keys(data):
    if isinstance(data, dict):
        new_dict = {}
        for key, value in data.items():
            new_key = key.replace('@', '') if isinstance(key, str) else key
            new_dict[new_key] = remove_at_sign_from_keys(value)
        return new_dict
    elif isinstance(data, list):
        return [remove_at_sign_from_keys(item) for item in data]
    else:
        return data


def extract_year_month(date_str):
    """Extracts the year and month from a date string in the format YYYY-MM-DD."""
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').strftime('%Y-%m')
    except Exception:
        return '-'


# -------------------------------------------------------
#  Similarity Helpers (Fuzzy Matching)
# -------------------------------------------------------
def date_match(a: dict, b: dict, date_type: str) -> bool:
    """
    Matching priority:
    1. Date (year-month) fallback
    """
    a_open = extract_year_month(a.get(date_type))
    b_open = extract_year_month(b.get(date_type))

    if a_open and b_open:
        return a_open == b_open

    return False


def open_date_match(a: dict, b: dict) -> bool:
    """
    Matching priority:
    1. Open date (year-month) fallback
    """
    return date_match(a, b, "date_opened")


def extract_valid_tail(value: str) -> str:
    """
    Extract valid trailing characters (digits/letters),
    ignoring masking like x, X, spaces, or special chars.
    """
    if not value:
        return ""

    # Normalize (remove spaces)
    value = value.replace(" ", "")

    # Extract trailing alphanumeric characters
    match = re.search(r"([A-Za-z0-9]+)$", value)
    if not match:
        return ""

    tail = match.group(1)

    # Remove masking characters (x/X)
    tail = re.sub(r"[xX]", "", tail)

    return tail


def last_visible_digits_match(a: str, b: str, min_required: int = 2) -> bool:
    if not a or not b:
        return False
    
    # Extract trailing digits
    a_tail = extract_valid_tail(a)
    b_tail = extract_valid_tail(b)
    
    # Determine how many digits we can safely compare
    usable_len = min(len(a_tail), len(b_tail))
   
    if usable_len < min_required:
        return False

    return a[-usable_len:] == b[-usable_len:]


async def is_same_inquiry(a: dict, b: dict) -> bool:
    """
    Final identity resolver.

    SAME inquiry if:
    - Exact match OR
    - Fuzzy match
    """
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    
    date_equal = date_match(a, b, "inquiry_date")
    if a.get("subscriber_name") == b.get("subscriber_name") and date_equal:
        return True
        
    name_score = await name_similarity(
        a.get("subscriber_name"),
        b.get("subscriber_name"),
    )

    if name_score > 0.6 and date_equal:
        return True
    
    return False


async def is_same_personal_info(a: dict, b: dict) -> bool:
    """
    Final identity resolver.

    SAME personal_info if:
    - Exact match OR
    - Fuzzy match
    """
    def normalize(val):
        if val is None:
            return ""
        return re.sub(r'[^a-zA-Z0-9]', '', str(val)).lower()
    
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    
    if a.get("value") != '-' and b.get("value") != '-' and normalize(a.get("value")) == normalize(b.get("value")) and a.get("type") == b.get("type"):
        return True
    
    return False


def safe_int(value: Union[str, int, float, None]) -> int:
    """Convert value to int if possible, otherwise return 0"""
    if value is None:
        return 0

    if isinstance(value, bool):
        return 0

    try:
        return int(float(value))
    except (ValueError, TypeError):
        return 0
    
    
def safe_float(value: Union[str, int, float, None]) -> float:
    """Convert value to float if possible, otherwise return 0.0"""
    if value is None:
        return 0.0

    if isinstance(value, bool):
        return 0.0

    try:
        return value if isinstance(value, float) else float(value)
    except (ValueError, TypeError):
        return 0.0
    

def remove_special_chars(account_number):
    """Removes special characters and leading zeros from the account number."""
    return re.sub(r'[^A-Za-z0-9\s_-]|[Xx]', '', account_number).lstrip('0') if account_number is not None else ''


def dedupe_by_sort_order(data: list, important_keys: list) -> list:
    """
    For same sort_order:
    - keep the account with the most data
    - merge remaining accounts into it
    """
    from collections import defaultdict

    grouped = defaultdict(list)

    for acc in data:
        grouped[acc.get("sort_order")].append(acc)

    result = []

    for sort_order, accounts in grouped.items():
        if len(accounts) == 1:
            result.append(accounts[0])
            continue

        # Pick base account with maximum data
        base = max(
            accounts,
            key=lambda acc: count_valid_fields(acc, important_keys)
        )

        # Merge others into base
        for other in accounts:
            if other is not base:
                base = merge_accounts(base, other, important_keys)

        result.append(base)

    return result


def count_populated_fields(account, keys):
    """
    Counts the number of non-empty fields in the specified keys of an account.
    Treats "" and "-" as empty values.
    """
    return sum(
        1
        for key in keys
        if account.get(key) not in (None, "", "-")
    )


def merge_accounts(base, other, keys):
    """
    Merge two accounts: if base is missing a value (None, '', or '-'),
    take it from other.
    """
    merged = base.copy()
    for key in keys:
        if merged.get(key) in (None, "", "-", 0, 0.0, "0", "0.0") and other.get(key) not in (None, "", "-", 0, 0.0, "0", "0.0"):
            merged[key] = other[key]
    return merged


def count_valid_fields(account: dict, keys: list) -> int:
    """
    Counts how many meaningful (non-empty) values exist in the account.
    """
    invalid_values = (None, "", "-", 0, 0.0, "0", "0.0")
    return sum(
        1 for key in keys
        if account.get(key) not in invalid_values
    )


async def remove_duplicates(data):
    """
    Removes duplicate accounts, merging data from duplicates to retain the account
    with the maximum information available.
    """

    # -----------------------------
    # Important fields
    # -----------------------------
    important_keys = [
        "account_type", "account_type_details", "account_number", "current_balance",
        "limit", "pay_status", "no_of_months", "date_opened",
        "account_status", "account_designator", "original_creditor",
        "credit_limits", "account_name"
    ]

    # -----------------------------
    # STEP 1: Remove same sort_order duplicates FIRST
    # -----------------------------
    data = dedupe_by_sort_order(data, important_keys)

    # -----------------------------
    # STEP 2: Existing logic
    # -----------------------------
    def sort_by_account_length(d):
        return sorted(
            d,
            key=lambda x: len(remove_special_chars(x['account_number'])),
            reverse=True
        )

    sorted_data = sort_by_account_length(data)
    filtered_data = []

    for current in sorted_data:
        is_duplicate = False
        for i, previous in enumerate(filtered_data):
            if await is_same_account(current, previous):
                filtered_data[i] = merge_accounts(previous, current, important_keys)
                is_duplicate = True
                break

        if not is_duplicate:
            filtered_data.append(current)

    return filtered_data


def replace_empty_string_with_null(obj):
    if isinstance(obj, dict):
        for key in list(obj.keys()):
            value = obj[key]
            if key == "I.C. SYSTEM, INC":
                del obj[key]
            elif isinstance(value, dict):
                obj[key] = replace_empty_string_with_null(value)
            elif isinstance(value, str) and value == "":
                obj[key] = None
    return obj


def convert_dict_keys(d):
    map_keys = {
        'secured_card': 'securedCard',
        'student_loan': 'studentLoan',
        'default_student_loan': 'defaultStudentLoan',
        'pay_settle': 'paySettle',
        'installment': 'installment',
        'utilization_ratio': 'utilizationRatio'
    }

    transformed_data = {}
    if d is not None:
        for key, value in d.items():
            mapped_key = map_keys.get(key, key)
            transformed_data[mapped_key] = [
                {
                    'creditor': item.get('creditor', None),
                    'accountNumber': item.get('acc_nmbr', None),
                    'amount': safe_float(item.get('amount', None)),
                    'limit': safe_float(item.get('limit', None)),
                    'paymentStatus': item.get('pay_stat', None),
                    'instruction': item.get('instruction', None),
                    'phoneNumber': item.get('phone_number', None),
                    'orginalCreditor': item.get('original_creditor', None),
                    'type': item.get('type', None),
                    'dateOpened': item.get('date_opened', None),
                    'cards': safe_int(item.get('cards', None)),
                    'status': 'initial'
                } for item in value
            ]
    return transformed_data


async def find_previous_match(current: Dict, old_action_plan: List[Dict], is_strict: bool = True) -> int:
    """Return index of previous matching account based on exact or fuzzy match."""
    if not current or not old_action_plan:
        return -1

    # Try match first
    for i, prev in enumerate(old_action_plan):
        if prev and await is_same_account(
            {
                "account_number": current.get("accountNumber") or "",
                "account_name": current.get("creditor") or "",
                "account_type_details": "-",
                "account_type": "-",
                "date_opened": current.get("dateOpened"),
                "credit_limits": current.get("limit")
            },
            {
                "account_number": prev.get("accountNumber") or "",
                "account_name": prev.get("creditor") or "",
                "account_type_details": "-",
                "account_type": "-",
                "date_opened": prev.get("dateOpened"),
                "credit_limits": prev.get("limit")
            },
            is_strict
        ):
            return i

    # No match found
    return -1


async def update_new_action_plan_by_old_action_plan(
    new_action_plan: List[Dict],
    old_action_plan: List[Dict],
    plan_type: str = "paySettle",
    is_strict: bool = True
) -> List[Dict]:
    matched_old: Set[int] = set()

    # Phase 1: transfer status for matched items
    for current in new_action_plan:
        idx = await find_previous_match(current, old_action_plan, is_strict)  # uses exact -> fuzzy logic
        if idx != -1:
            current["status"] = old_action_plan[idx].get("status")
            matched_old.add(idx)

    # Phase 2: collect unmatched old items according to rules
    unmatched = []
    for i, prev in enumerate(old_action_plan):
        if i in matched_old:
            continue

        # For paySettle & studentLoan only append if previous status == 'complete'
        if plan_type in ("paySettle", "studentLoan", "defaultStudentLoan"):
            if prev.get("status") == "complete":
                item = dict(prev)  # shallow copy
                item["status"] = "complete"
                if plan_type == "paySettle":
                    item.setdefault("amount", 0.0)
                unmatched.append(item)
        else:
            # For other plan types append all unmatched old items (preserve previous behavior)
            item = dict(prev)
            item["status"] = item.get("status", "complete")
            unmatched.append(item)

    # Combine and remove duplicates while preserving order
    final = new_action_plan + unmatched
    final_unique = list(OrderedDict((id(acc), acc) for acc in final).values())

    return final_unique


def detect_client_token(value: str) -> bool:
    """
    Detect whether value is password or client token.
    Rules tuned for bureau providers.
    """

    if not value:
        return False

    # JWT token
    if value.count(".") == 2:
        return True

    # Long random token (like your example)
    if len(value) >= 30 and re.search(r"[#@_\-]", value):
        return True

    # High entropy string
    if len(value) >= 28:
        return True

    return False


def evp_bytes_to_key(password, salt, key_len, iv_len):
    """Replicates OpenSSL EVP_BytesToKey"""
    dtot = b""
    d = b""

    while len(dtot) < (key_len + iv_len):
        d = MD5.new(d + password + salt).digest()
        dtot += d

    return dtot[:key_len], dtot[key_len:key_len + iv_len]


def decrypt(cipher_text_hex: str) -> str:
    cipher_text = unhexlify(cipher_text_hex)
    cypher_key = settings.CRYPTO_SECRET_KEY
    # OpenSSL salted format: Salted__ + 8 bytes salt
    if cipher_text.startswith(b"Salted__"):
        salt = cipher_text[8:16]
        cipher_text = cipher_text[16:]
    else:
        salt = b""

    key, iv = evp_bytes_to_key(
        cypher_key.encode("utf-8"),
        salt,
        32,  # AES-256 key length
        16   # IV length
    )

    cipher = AES.new(key, AES.MODE_CBC, iv)
    decrypted = cipher.decrypt(cipher_text)

    # Remove PKCS7 padding
    pad_len = decrypted[-1]
    return decrypted[:-pad_len].decode("utf-8")


def compute_file_hash(file_obj: BinaryIO, chunk_size: int = 8192) -> str:
    """Compute SHA256 hash from a file-like object using chunked streaming."""
    hasher = hashlib.sha256()
    file_obj.seek(0)

    for chunk in iter(lambda: file_obj.read(chunk_size), b""):
        hasher.update(chunk)

    file_obj.seek(0)  # Reset for subsequent reads
    return hasher.hexdigest()


def _status_priority(status: str) -> int:
    status = (status or "").lower()

    if status == "dismissed":
        return 0

    if status == "discharged":
        return 1

    return 2


def _extract_chapter(record_type: str) -> str | None:
    record_type = (record_type or "").lower()

    if re.search(r"(chapter\s*7|ch[-\s]*7)", record_type):
        return "Ch7"

    if re.search(r"(chapter\s*13|ch[-\s]*13)", record_type):
        return "Ch13"

    return None


#------------------------NEW FUNCTION-------------------------------#
def serialize_df(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.astype(object)
        .where(df.notna(), None)
        .map(
            lambda x: (
                x.strftime("%Y-%m-%d")
                if isinstance(x, (pd.Timestamp, datetime, date))
                else x
            )
        )
    )
    
    
def remove_leading_trailing_numbers(value):
    if value is None:
        return None

    value = str(value).strip()

    # Remove numbers at the beginning and end
    value = re.sub(r'^\d+\s*', '', value)
    value = re.sub(r'\s*\d+$', '', value)

    return value.strip() or None


def safe_lower(row, column):
    value = row[column]
    return "" if pd.isna(value) else str(value).lower()


@lru_cache(maxsize=1)
def get_canonical_lookup(filename: str) -> dict:
    path = os.path.join(settings.BASE_DIR, "data", filename)

    with open(path, encoding="utf-8") as f:
        mappings = json.load(f)

    lookup = {}

    for item in mappings:
        canonical_name = item["name"]
        account_type = item["type"]

        lookup[canonical_name.lower()] = {
            "canonical_name": canonical_name,
            "type": account_type,
        }

        for alias in item.get("aliases", []):
            lookup[alias.lower()] = {
                "canonical_name": canonical_name,
                "type": account_type,
            }

    return lookup


def get_mapping(account_name):
    if pd.isna(account_name):
        return pd.Series([None, None])

    lookup = get_canonical_lookup("canonical_entities.json")
    result = lookup.get(str(account_name).strip().lower())

    if result:
        return pd.Series([
            result["canonical_name"],
            result["type"]
        ])

    return pd.Series([None, None])


def is_student_loan(row, loan_types = ["private", "federal", "federal_private"]):
  if row["type"] in loan_types:
    return True

  atd = safe_lower(row, "account_type_details")
  at = safe_lower(row, "account_type")
  if "education" in atd or "education" in at:
      return True
  return False


def is_missing(value) -> bool:
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    return value.strip() in {"", "-", "—", "N/A", "NA", "null", "None"}


def normalize_key(row):
    account_number = row["account_number"]
    account_name = row["account_name"]
    date_opened = row["date_opened_month_year"]

    # 1 Hard validation (fail fast)
    if (
        is_missing(account_number)
        or is_missing(account_name)
        or is_missing(date_opened)
    ):
        return False

    # 2️ Normalization-safe fingerprint
    return (
        account_number,
        account_name,
        date_opened
    )
    

def normalize_text(text: str) -> str:
    """Lowercase and strip non-alphanumeric characters."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def is_canonical_name(row1, row2):
    return (pd.notna(row1["canonical_name"])
        and pd.notna(row2["canonical_name"])
        and row1["canonical_name"] == row2["canonical_name"]
    )
    

def credit_limit_match(a, b):
    """
    Matching priority:
    1. Credit limit (ONLY if > 0 for both)
    """
    def valid_credit_limit(value) -> bool:
        try:
            val = int(value)
            return val is not None and val > 0
        except Exception:
            return False

    a_limit = a["credit_limits"]
    b_limit = b["credit_limits"]

    a_valid = valid_credit_limit(a_limit)
    b_valid = valid_credit_limit(b_limit)

    # Strong anchor
    if a_valid and b_valid:
        return int(a_limit) == int(b_limit)

    return False


def name_similarity(a, b):
    """
    Simple similarity score for account names.
    """
    a, b = normalize_text(a), normalize_text(b)
    if not a or not b:
        return 0.0

    common = set(a) & set(b)
    return len(common) / max(len(set(a)), len(set(b)))


def number_similarity(a, b):
    """
    Similarity between account numbers.

    Rules
    -----
    1. Exact match -> 1.0
    2. Containment match -> 1.0
       - Not allowed if either value contains X, x or *
       - Not allowed if the contained value is all zeros
    3. Ignore X/x/* only when calculating sequence similarity.
    4. Keep all other letters (A-Z, a-z) as part of the comparison.
    """

    a = str(a or "").strip()
    b = str(b or "").strip()

    if not a or not b:
        return 0.0

    # Exact match
    if a == b:
        return 1.0

    # Containment allowed only if no masking characters exist
    if not re.search(r"[Xx*]", a) and not re.search(r"[Xx*]", b):

        shorter = a if len(a) <= len(b) else b
        longer = b if len(a) <= len(b) else a

        # Reject only all-zero values like 0, 00, 000
        if not re.fullmatch(r"0+", shorter):
            if shorter in longer:
                return 1.0

    # Ignore only X/x/* for sequence similarity
    a_clean = re.sub(r"[Xx*]", "", a)
    b_clean = re.sub(r"[Xx*]", "", b)

    return SequenceMatcher(None, a_clean, b_clean).ratio()


def fuzzy_account_match(row1, row2):
    date_match = (
        pd.notna(row1["date_opened_month_year"])
        and pd.notna(row2["date_opened_month_year"])
        and row1["date_opened_month_year"] == row2["date_opened_month_year"]
    )
    is_canonical_match = is_canonical_name(row1, row2)
    if any([
        is_student_loan(row1),
        is_student_loan(row2),
    ]):
        account_number_match = (
            pd.notna(row1["account_number"])
            and pd.notna(row2["account_number"])
            and row1["account_number"] == row2["account_number"]
        )

        return (account_number_match or is_canonical_match) and date_match

    cl_match = credit_limit_match(row1, row2)
    name_score = (1.0 if is_canonical_name(row1, row2) 
        else name_similarity(row1["account_name"], row2["account_name"]))
    acc_score = number_similarity(row1["account_number"], row2["account_number"])

    return ((name_score >= 0.6 and acc_score >= 0.5 and (cl_match or date_match))
        or (acc_score>= 0.8 and date_match)
        or (name_score > 0.95 and date_match))


def is_same_account(row1, row2):
    if row1 is None or row2 is None:
        return False

    nk_a = normalize_key(row1)
    nk_b = normalize_key(row2)

    return (nk_a and nk_b and nk_a == nk_b) or fuzzy_account_match(row1, row2)


def is_same_public_records(row1, row2):
    if row1["reference_number"] is None or row2["reference_number"] is None:
        return False

    if row1["reference_number"] == row2["reference_number"]:
        return True

    date_match = (
        pd.notna(row1["date_reported_month_year"])
        and pd.notna(row2["date_reported_month_year"])
        and row1["date_reported_month_year"] == row2["date_reported_month_year"]
    )

    if number_similarity(row1["reference_number"], row2["reference_number"]) >= 0.5 and date_match:
        return True

    return False


def assign_sort_order(df, df_type="accounts"):
    df = df.copy()
    df["sort_order"] = None

    sort_counter = 1

    for i in range(len(df)):
        if pd.notna(df.at[i, "sort_order"]):
            continue

        # Assign current row
        df.at[i, "sort_order"] = sort_counter

        # Track bureaus already assigned to this sort_order
        used_bureaus = {df.at[i, "bureau"]}

        # Find matching rows
        for j in range(i + 1, len(df)):
            if pd.notna(df.at[j, "sort_order"]):
                continue

            if (
                (is_same_public_records(df.iloc[i], df.iloc[j])
                  if df_type == "public_record"
                  else is_same_account(df.iloc[i], df.iloc[j]))
                and df.at[j, "bureau"] not in used_bureaus
            ):
                df.at[j, "sort_order"] = sort_counter
                used_bureaus.add(df.at[j, "bureau"])

        sort_counter += 1

    return df


def is_collection_account(account):
    if pd.notna(account["type"]) and account["type"] != "collection":
        return False
    elif account["type"] == "collection":
        return True
    else:
        at = (account["account_type"] or "").lower()
        atd = (account["account_type_details"] or "").lower()
        if (
            "unknown" not in at
            and "unknown" not in atd
            and ("collection" in at or "collection" in atd)
        ):
            return True

        if pd.notna(account["original_creditor"]) and account["original_creditor"].strip() and account["original_creditor"] != "-":
            return True

        comments = account["comments"] or ""
        if isinstance(comments, str) and "collection account" in comments.lower():
            return True

        return False


def is_late_payment(status: str) -> bool:
    status = (status or "").lower()
    late_patterns = ["30", "60", "90", "120", "150", "180"]
    for val in late_patterns:
        if re.search(rf'\b{val}\b', status) or status.startswith(val):
            return True
    return False


def get_latest_public_record(public_records_df: pd.DataFrame) -> dict | None:
    """
    Return the latest public record based on closing_date.
    Returns None if no valid closing_date exists.
    """

    filtered_df = public_records_df.dropna(subset=["closing_date"])

    if filtered_df.empty:
        return None

    return (
        filtered_df
        .sort_values("closing_date", ascending=False)
        .iloc[0]
        .to_dict()
    )


def get_report_date(score_df: pd.DataFrame):
    """
    Return the first valid credit_report_date from score_df.
    """

    if score_df.empty or "credit_report_date" not in score_df.columns:
        return None

    valid_dates = score_df.loc[
        score_df["credit_report_date"].notna()
        & (score_df["credit_report_date"] != "-"),
        "credit_report_date",
    ]

    return valid_dates.iloc[0] if not valid_dates.empty else None
