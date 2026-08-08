from fastapi import status
from typing import Dict, List
from abc import ABC
from datetime import datetime

from .base import BaseReportBuilder
from ..common import (
    BureauTemplate,
    month_map,
    payment_status_map,
    get_positive_negative_account,
    safe_int,
    CustomException,
    is_same_account
)


class MyScoreIqBuilder(BaseReportBuilder):
    """
    Builder responsible for transforming MyScoreIQ raw credit report JSON
    into normalized bureau-wise datasets (TransUnion, Experian, Equifax).
    
    Ensures:
    - All bureaus always exist in output
    - Missing bureau data produces empty templates
    - Parent helper methods are reused
    """

    BUREAU_MAP = {
        "TransUnion": "TransUnion",
        "Experian": "Experian",
        "Equifax": "Equifax"
    }

    # -------------------------
    # CONSTRUCTOR
    # -------------------------
    def __init__(self, raw_json: dict):
        self.raw_json = raw_json
        self.bureaus: Dict[str, dict] = {}

    # -------------------------
    # PERSONAL INFO
    # -------------------------
    def _fill_personal_info(self, bureau: dict, block: dict):
        if not block:
            return

        names = block.get("names", [])
        addresses = block.get("addresses", [])
        employers = block.get("employers", [])

        bureau["name"] = (
            " ".join(v for v in names[0].values() if v).strip()
            if len(names) > 0 else "-"
        )

        bureau["also_known_as"] = (
            " ".join(v for v in names[1].values() if v).strip()
            if len(names) > 1 else "-"
        )

        bureau["c_address"] = (
            " ".join(v for k, v in addresses[0].items()
                     if "date" not in k and "residence_type" != k and v).strip()
            if len(addresses) > 0 else "-"
        )

        bureau["p_address"] = [
            " ".join(v for k, v in addr.items()
                     if "date" not in k and "residence_type" != k and v).strip()
            for addr in addresses[1:]
            if isinstance(addr, dict)
        ]

        bureau["c_employer"] = [
            " ".join(v for k, v in emp.items()
                     if "date" not in k and v).strip()
            for emp in employers
            if isinstance(emp, dict)
        ]

        birth_year = block.get("year_of_birth")
        bureau["birth_year"] = (
            self._convert_timestamp(birth_year)
            if birth_year else "-"
        )

    # -------------------------
    # SCORE
    # -------------------------
    def _fill_score(self, bureau: dict, block: dict):
        bureau["credit_report_date"] = self._convert_timestamp(
            block.get("report_date")
        )

        bureau["credit_score"] = (
            block.get("score_details", [{}])[0].get("score", "-")
        )

    # -------------------------
    # ACCOUNTS
    # -------------------------
    async def _fill_accounts(self, bureau: dict, block: dict):
        accounts = block.get("accounts") or []

        positives = 0
        negatives = 0

        for index, account in enumerate(accounts, start=1):

            account_details = {
                "sort_order": None,
                "account_type": account.get("type", "-"),
                "account_name": account.get("name", "-").replace(",", ""),
                "account_number": account.get("number", "-"),
                "open_close": (
                    "O"
                    if account.get("type_definition_flags", {})
                    .get("account_status") == "Open"
                    else "C"
                ),
                "account_designator": account.get("responsibility", "-"),
                "account_type_details": account.get(
                    "type_definition_flags", {}
                ).get("industry_and_account_type", "-"),
                "original_creditor": account.get("original_creditor", "-"),
                "account_type_symbol": account.get("type_raw", "-"),
                "account_status": account.get(
                    "type_definition_flags", {}
                ).get("account_status", "-"),
                "monthly_payment": account.get("monthly_payment", "0"),
                "date_opened": self._convert_timestamp(
                    account.get("date_opened")
                ),
                "current_balance": account.get("balance", "0"),
                "credit_limits": (
                    account.get("limit", {}).get("$")
                    if isinstance(account.get("limit"), dict)
                    else account.get("limit", "-")
                ),
                "no_of_months": account.get("terms") or "-",
                "past_due": account.get("past_due_amount", "0"),
                "pay_status": account.get("payment_status", "-"),
                "date_reported": self._convert_timestamp(
                    account.get("status_date") or
                    account.get("balance_date")
                ),
                "date_last_active": self._convert_timestamp(
                    account.get("status_date") or
                    account.get("balance_date")
                ),
                "last_30_count": account.get("delinquent_30_days_count", "0"),
                "last_60_count": account.get("delinquent_60_days_count", "0"),
                "last_90_count": account.get("delinquent_90_days_count", "0"),
                "date_last_payment": self._convert_timestamp(
                    account.get("last_payment_date")
                ),
                "bureau_code": bureau["bureau"],
                "derogatory": (
                    account.get("payment_status_class", "")
                    .lower() == "derogatory"
                )
            }

            # -------- COMMENTS --------
            comments = "-"
            if account.get("comments"):
                if isinstance(account["comments"], dict):
                    comments = account["comments"].get("comment_text", "-")
                else:
                    comments = "\n".join(
                        c.get("comment_text", "")
                        for c in account["comments"]
                    )
            account_details["comments"] = comments

            # -------- PAYMENT HISTORY --------
            history = []
            report_date = bureau.get("credit_report_date", None)
            report_date = datetime.strptime(report_date, "%Y-%m-%d") if report_date else None
            
            payment_histories = (
                account["paymentHistory"]
                if "paymentHistory" in account and account["paymentHistory"]
                else account["payment_histories"]
                if "payment_histories" in account and account["payment_histories"]
                else []
            )
            for entry in payment_histories:
                year = entry.get("calendar_year")
                for month, val in entry.items():
                    if month == "calendar_year":
                        continue
                    month_num = month_map.get(month.lower())
                    if month_num:
                        if report_date:
                            if datetime.strptime(f"{year}-{month_num}-28", "%Y-%m-%d") < report_date:
                                history.append({
                                    "date": f"{year}-{month_num}-15",
                                    "status": payment_status_map.get(
                                        val, val
                                    )
                                })
                        else:
                            history.append({
                                "date": f"{year}-{month_num}-01",
                                "status": payment_status_map.get(
                                    val, val
                                )
                            })

            history.sort(
                key=lambda x: self._convert_timestamp(x["date"]),
                reverse=True
            )

            account_details["pay_history"] = history

            # -------- NEGATIVE / POSITIVE --------
            is_negative, reason = await get_positive_negative_account(
                account_details
            )

            account_details["negative"] = is_negative
            account_details["negative_reason"] = reason

            if is_negative:
                negatives += 1
            else:
                positives += 1

            bureau.setdefault("account_history", {})
            bureau["account_history"].setdefault(
                account_details["account_name"], []
            ).append(account_details)

        bureau["positive"] = positives
        bureau["negative"] = negatives

    # -------------------------
    # INQUIRIES
    # -------------------------
    def _fill_inquiries(self, bureau: dict, block: dict):
        for inquiry in self._ensure_list(block.get("inquiries")):
            bureau["inquiry"].append({
                "inquiry_date": self._convert_timestamp(
                    inquiry.get("date_of_inquiry")
                ),
                "subscriber_name": inquiry.get("company_name", "-"),
                "business_type": inquiry.get("company_type", "-")
            })

    # -------------------------
    # PUBLIC RECORDS
    # -------------------------
    def _fill_public_records(self, bureau: dict, block: dict):
        records = block.get("public_records") or {}
        for rec in records.get("bankruptcies", []):
            bureau["public_record"].append({
                "sort_order": rec.get("id"),
                "reference_number": rec.get("referenceNumber", "-"),
                "classification": rec.get("dispositionStatus", {})
                                   .get("description", "-"),
                "type": "Bankruptcy",
                "status": rec.get("dispositionStatus", {})
                              .get("description", "-"),
                "date_reported": self._convert_timestamp(
                    rec.get("reportedDate")
                ),
                "asset_amount": rec.get("assetAmount", {})
                                   .get("amount", "0"),
                "liability": rec.get("liability", {})
                                 .get("amount", "0"),
                "court_name": rec.get("courtName", "-")
            })

    # -------------------------
    # SUMMARY
    # -------------------------
    def _fill_summary(self, bureau: dict, block: dict):

        accounts = [
            acc
            for group in bureau.get("account_history", {}).values()
            for acc in group
        ]

        bureau["summary"] = {
            "TotalAccounts": len(accounts),
            "OpenAccounts": len([a for a in accounts if a["open_close"] == "O"]),
            "CloseAccounts": len([a for a in accounts if a["open_close"] == "C"]),
            "DerogatoryAccounts": len([a for a in accounts if a["derogatory"]]),
            "TotalBalances": sum(
                safe_int(a["current_balance"]) for a in accounts
            ),
            "TotalMonthlyPayments": sum(
                safe_int(a["monthly_payment"]) for a in accounts
            )
        }

    # -------------------------
    # Update sort order for accounts
    # -------------------------
    async def __update_sort_order(self, accounts: list):
        sort_counter = 1

        for i, current in enumerate(accounts):

            if current.get("sort_order") is not None:
                continue

            # assign to current
            current["sort_order"] = sort_counter

            # assign same order to duplicates
            for j in range(i + 1, len(accounts)):
                other = accounts[j]

                if (
                    other.get("sort_order") is None and
                    await is_same_account(current, other)
                ):
                    other["sort_order"] = sort_counter

            sort_counter += 1
                
    # -------------------------
    # BUILD
    # -------------------------
    async def build(self) -> dict:
        """
        Always returns 3 bureaus even if missing in source.
        """

        provider_views = self.raw_json.get("data") or []
        
        if not provider_views:
            raise CustomException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                message="We're sorry, but there was an error processing your request. "
                        "Due to invalid report format."
            )
            
        self.bureaus = {
            "TransUnion": BureauTemplate.empty(),
            "Experian": BureauTemplate.empty(),
            "Equifax": BureauTemplate.empty()
        }

        for name, bureau in self.bureaus.items():
            bureau["bureau"] = name

        for block in provider_views:
            try:
                bureau_name = self.BUREAU_MAP.get(block.get("bureau"))
                if not bureau_name:
                    continue

                bureau = self.bureaus[bureau_name]
                
                self._fill_personal_info(bureau, block)
                self._fill_score(bureau, block)
                await self._fill_accounts(bureau, block)
                self._fill_inquiries(bureau, block)
                self._fill_public_records(bureau, block)
                self._fill_summary(bureau, block)
            except Exception as e:
                # Do not break entire report for one bureau
                print(f"[MyScoreIqBuilder] Bureau build failed: {bureau_name} -> {e}")

        await self.__update_sort_order(
            [account for report in self.bureaus.values()
                for accounts in report['account_history'].values() for account in accounts]
        )
        
        self._fill_missing_account_names()
        
        return self.bureaus
