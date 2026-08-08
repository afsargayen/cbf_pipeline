import re
# from fastapi import status
from typing import Dict, List
from abc import ABC, abstractmethod
from datetime import datetime

from ..common import (
    parse_date,
    safe_float,
    format_address,
    get_positive_negative_account,
    get_appropriate_value_form_list,
    extract_names,
    get_appropriate_address_and_employer_value_form_list,
    name_format,
    payment_status_map,
    CustomException
)


class BaseReportBuilder(ABC):
    """
    Base class for all bureau report builders.
    Provides shared utilities and safe data extraction helpers.
    """

    # ---------------------------------------------------------
    # GENERAL HELPERS
    # ---------------------------------------------------------
    def _convert_timestamp(self, timestamp) -> str:
        """
        Converts multiple date formats / timestamps into YYYY-MM-DD
        """
        try:
            date = parse_date(timestamp)
            return str(date) if date and isinstance(date, int) else date.strftime("%Y-%m-%d")
        except Exception:
            return "-"

    def _ensure_list(self, value):
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return []
    
    def _ensure_dict(self, value):
        return value if isinstance(value, dict) else {}

    def _extract_provider_block(self) -> dict:
        """
        Extract TrueLinkCreditReportType from raw JSON.

        Returns:
            dict: provider block

        Raises:
            CustomException if block is missing
        """

        bundle_component = (
            self.raw_json
                .get("BundleComponents", {})
                .get("BundleComponent", [])
        )

        provider_block = None

        if isinstance(bundle_component, dict):
            provider_block = bundle_component.get("TrueLinkCreditReportType")

        elif isinstance(bundle_component, list):
            for item in bundle_component:
                if isinstance(item, dict) and "TrueLinkCreditReportType" in item:
                    provider_block = item["TrueLinkCreditReportType"]
                    break

        if not provider_block:
            raise CustomException(
                status_code=422,
                message=(
                    "We're sorry, but there was an error processing your request. "
                    "Due to invalid report format."
                )
            )

        return provider_block
    
    # ---------------------------------------------------------
    # PAYMENT HELPERS
    # ---------------------------------------------------------
    def _late_payment_count(self, payment_history: List[Dict], target: str) -> int:
        if not payment_history or not target:
            return 0

        count = 0
        for entry in payment_history:
            status = str(entry.get("status", "")).lower().strip()
            if re.search(rf"\b{target}\b", status) or status.startswith(target):
                count += 1

        return count

    # ---------------------------------------------------------
    # SCORE
    # ---------------------------------------------------------
    def _fill_score(self, block: dict, bureau_code: str):
        bureau = {
            "credit_score": "0",
            "credit_report_date": "-",
            "bureau": bureau_code
        }

        borrower = block.get("borrower") or {}
        scores = borrower.get("CreditScore")

        scores_list = self._ensure_list(scores)

        matched = get_appropriate_value_form_list(
            scores_list,
            bureau["bureau"],
            {"key": None, "value": "riskScore"}
        )

        if matched:
            bureau["credit_score"] = matched[0]

        sources = block.get("sources", {}).get("Source")
        for source in self._ensure_list(sources):
            if source.get("Bureau", {}).get("abbreviation") == bureau["bureau"]:
                inquiry = source.get("InquiryDate")
                bureau["credit_report_date"] = (
                    self._convert_timestamp(inquiry.get("$"))
                    if isinstance(inquiry, dict)
                    else self._convert_timestamp(inquiry)
                )
                break

        self.bureaus.get('scores').append(bureau)

    # ---------------------------------------------------------
    # PERSONAL INFO
    # ---------------------------------------------------------
    def _fill_personal_info(self, block: dict, bureau_code: str):
        DEFAULT = "-"

        bureau = {
            "name": DEFAULT,
            "also_known_as": DEFAULT,
            "c_address": DEFAULT,
            "p_address": DEFAULT,
            "c_employer": DEFAULT,
            "birth_year": DEFAULT,
            "bureau": bureau_code
        }

        # -------- Names --------
        borrower_names = block.get("BorrowerName")
        names = extract_names(self._ensure_list(borrower_names), bureau_code)

        if names.get("primary_name"):
            bureau["name"] = names["primary_name"]
            bureau["also_known_as"] = names.get("aka_name", DEFAULT)
        else:
            value = get_appropriate_value_form_list(
                self._ensure_list(borrower_names),
                bureau_code,
                {"key": None, "value": "Name"}
            )
            if value:
                bureau["name"] = name_format(value[0])

        # -------- Current Address --------
        addresses = self._ensure_list(block.get("BorrowerAddress"))
        current = get_appropriate_address_and_employer_value_form_list(
            addresses, bureau_code, {"key": None, "value": "CreditAddress"}
        )

        if current:
            bureau["c_address"] = format_address(current[0])

        # -------- Previous Address --------
        prev = self._ensure_list(block.get("PreviousAddress"))
        prev_vals = get_appropriate_address_and_employer_value_form_list(
            prev, bureau_code, {"key": None, "value": "CreditAddress"}
        )

        if prev_vals:
            bureau["p_address"] = [format_address(a) for a in prev_vals]

        # -------- Employer --------
        employers = self._ensure_list(block.get("Employer"))
        emp_vals = get_appropriate_address_and_employer_value_form_list(
            employers, bureau_code, {"key": None, "value": "name"}
        )

        if emp_vals:
            bureau["c_employer"] = emp_vals

        # -------- Birth --------
        birth = self._ensure_list(block.get("Birth"))
        birth_val = get_appropriate_value_form_list(
            birth, bureau_code, {"key": None, "value": "date"}
        )

        if birth_val:
            bureau["birth_year"] = self._convert_timestamp(birth_val[0])

        self.bureaus.get('personal_info').append(bureau)

    # ---------------------------------------------------------
    # ACCOUNTS
    # ---------------------------------------------------------
    def _fill_accounts(self, block: dict, bureau_code: str):
        for index, account in enumerate(self._ensure_list(block.get("TradeLinePartition")), start=1):
            tradelines = self._ensure_list(account.get("Tradeline"))

            bureau_account = get_appropriate_value_form_list(
                tradelines,
                bureau_code
            )

            if not bureau_account:
                continue
            
            try:
                ba = bureau_account[0]
                credit_limit = ba.get("GrantedTrade", {}).get("CreditLimit", "-")
                details = {
                    "account_type": ba.get("GrantedTrade", {})
                                      .get("CreditType", {})
                                      .get("abbreviation", "-"),
                    "account_number": ba.get("accountNumber") or "-",
                    "open_close": ba.get("OpenClosed", {}).get("symbol", "-"),
                    "account_designator": ba.get("AccountDesignator", {})
                                             .get("description", "-"),
                    "account_type_details": ba.get("GrantedTrade", {})
                                                .get("AccountType", {})
                                                .get("description", "-"),
                    "account_type_symbol": ba.get("GrantedTrade", {})
                                               .get("CreditType", {})
                                               .get("symbol", "-"),
                    "original_creditor": ba.get("CollectionTrade", {})
                                              .get("originalCreditor", "-"),
                    "account_status": ba.get("AccountCondition", {})
                                          .get("description", "-"),
                    "monthly_payment": ba.get("GrantedTrade", {})
                                           .get("monthlyPayment", "0"),
                    "date_opened": self._convert_timestamp(ba.get("dateOpened")),
                    "current_balance": ba.get("currentBalance", "0"),
                    "credit_limits": credit_limit.get("$", "-") \
                        if isinstance(credit_limit, dict) else credit_limit,
                    "no_of_months": ba.get("GrantedTrade", {})
                                        .get("termMonths", "-"),
                    "past_due": ba.get("GrantedTrade", {})
                                    .get("amountPastDue", "-"),
                    "pay_status": ba.get("PayStatus", {})
                                      .get("description", "-"),
                    "date_reported": self._convert_timestamp(ba.get("dateReported")),
                    "date_last_active": self._convert_timestamp(
                        ba.get("dateAccountStatus") or ba.get("dateReported")
                    ),
                    "last_30_count": ba.get("GrantedTrade", {}).get("late30Count", "0"),
                    "last_60_count": ba.get("GrantedTrade", {}).get("late60Count", "0"),
                    "last_90_count": ba.get("GrantedTrade", {}).get("late90Count", "0"),
                    "date_last_payment": self._convert_timestamp(
                        ba.get("GrantedTrade", {}).get("dateLastPayment")
                    ),
                    "account_name": ba.get("creditorName", "-").replace(",", ""),
                    "bureau": ba.get("bureau", "-"),
                    "derogatory": ba.get("AccountCondition", {})
                                    .get("description") == "Derogatory",
                }

                # -------- COMMENTS --------
                remarks = ba.get("Remark")
                if isinstance(remarks, dict):
                    details["comments"] = remarks.get("RemarkCode", {}).get("description", "-")
                elif isinstance(remarks, list):
                    details["comments"] = " ".join(
                        r.get("RemarkCode", {}).get("description", "")
                        for r in remarks
                    )
                else:
                    details["comments"] = "-"

                # -------- PAY HISTORY --------
                psh = ba.get("GrantedTrade", {}).get("PayStatusHistory")

                if isinstance(psh, dict):
                    report_date = (
                        self.bureaus.get("scores", [{}])[0].get("credit_report_date")
                        if self.bureaus.get("scores")
                        else None
                    )
                    report_date = datetime.strptime(report_date, "%Y-%m-%d") if report_date else None
                
                    if report_date:
                        details["pay_history"] = [
                            {k: payment_status_map.get(v, v) for k, v in row.items()}
                            for row in psh.get("MonthlyPayStatus", [])
                            if row.get("date")
                            and datetime.strptime(row["date"], "%Y-%m-%d") < report_date
                        ]
                    else:
                        details["pay_history"] = [
                            {k: payment_status_map.get(v, v) for k, v in row.items()}
                            for row in psh.get("MonthlyPayStatus", [])
                        ]
                else:
                    details["pay_history"] = []

                is_negative, reason = get_positive_negative_account(details)
                details["negative"] = is_negative
                details["negative_reason"] = reason

                self.bureaus.get('accounts').append(details)
            except Exception as e:
                print(e)
                continue

    # ---------------------------------------------------------
    # INQUIRIES
    # ---------------------------------------------------------
    def _fill_inquiries(self, block: dict, bureau_code: str):

        inquiries = get_appropriate_value_form_list(
            self._ensure_list(block.get("InquiryPartition")),
            bureau_code,
            {"key": "Inquiry", "value": "Inquiry"}
        )

        for inquiry in inquiries or []:
            self.bureaus.get('inquiries').append({
                "bureau": bureau_code,
                "inquiry_date": self._convert_timestamp(inquiry.get("inquiryDate")),
                "subscriber_name": inquiry.get("subscriberName", "-"),
                "business_type": inquiry.get("IndustryCode", {})
                                         .get("abbreviation", "-")
            })

    # ---------------------------------------------------------
    # PUBLIC RECORDS
    # ---------------------------------------------------------
    def _fill_public_records(self, block: dict, bureau_code: str):

        for index, pr in enumerate(self._ensure_list(block.get("PulblicRecordPartition")), start=1):

            pr_list = self._ensure_list(pr.get("PublicRecord"))

            matched = get_appropriate_value_form_list(
                pr_list, bureau_code
            )

            if not matched:
                continue

            try:
                pr = matched[0]

                self.bureaus.get('public_records').append({
                    "reference_number": pr.get("referenceNumber", "-"),
                    "classification": pr.get("Classification", {})
                                        .get("description", "-"),
                    "type": pr.get("Type", {}).get("description", "-"),
                    "status": pr.get("Status", {}).get("description", "-"),
                    "date_reported": self._convert_timestamp(pr.get("dateFiled")),
                    "closing_date": self._convert_timestamp(
                        pr.get("Bankruptcy", {}).get("dateResolved")
                    ),
                    "asset_amount": safe_float(pr.get("Bankruptcy", {})
                                       .get("assetAmount", "0")),
                    "liability": safe_float(pr.get("Bankruptcy", {})
                                     .get("liabilityAmount", "0")),
                    "exempt_amount": safe_float(pr.get("Bankruptcy", {})
                                         .get("exemptAmount", "0")),
                    "court_number": pr.get("Bankruptcy", {})
                                       .get("courtNumber", "-"),
                    "court_name": pr.get("courtName", "-"),
                    "bureau": bureau_code,
                })

            except Exception:
                continue

    # ---------------------------------------------------------
    # SUMMARY
    # ---------------------------------------------------------
    def _fill_summary(self, bureau_code):

        accounts = list(
            filter(lambda account: account.get("bureau") == bureau_code, self.bureaus.get('accounts', []))
        )

        self.bureaus.get('summary').append({
            "bureau": bureau_code,
            "TotalAccounts": len(accounts),
            "OpenAccounts": len([a for a in accounts if a["open_close"] == "O"]),
            "CloseAccounts": len([a for a in accounts if a["open_close"] == "C"]),
            "DerogatoryAccounts": len([a for a in accounts if a["derogatory"]]),
            "DelinquentAccounts": len([a for a in accounts if a["negative"]]),
            "TotalBalances": sum(float(a["current_balance"]) for a in accounts if str(a["current_balance"]).isdigit()),
            "TotalMonthlyPayments": sum(float(a["monthly_payment"]) for a in accounts if str(a["monthly_payment"]).isdigit()),
        })

    # ---------------------------------------------------------
    # Fill missing account_name using the same sort_order
    # ---------------------------------------------------------
    def _fill_missing_account_names(self):
        account_name_map = {}

        # Build lookup: sort_order -> account_name
        for bureau in self.bureaus.values():
            for accounts in bureau.get("account_history").values():
                for account in accounts:
                    account_name = (account.get("account_name") or "").strip()

                    if account_name:
                        account_name_map.setdefault(
                            account.get("sort_order"),
                            account_name,
                        )

        # Fill missing names
        for bureau in self.bureaus.values():
            for accounts in bureau.get("account_history").values():
                for account in accounts:
                    account_name = (account.get("account_name") or "").strip()

                    if account_name:
                        continue

                    account["account_name"] = account_name_map.get(
                        account.get("sort_order"),
                        ""
                    )
                
    # ---------------------------------------------------------
    # ABSTRACT
    # ---------------------------------------------------------
    @abstractmethod
    def build(self) -> Dict:
        pass
