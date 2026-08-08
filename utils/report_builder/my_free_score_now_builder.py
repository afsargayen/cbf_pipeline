from fastapi import status
from datetime import datetime

from .base import BaseReportBuilder
from ..common import (
    BureauTemplate,
    month_map,
    payment_status_map,
    get_positive_negative_account,
    CustomException
)


class MyFreeScoreNowBuilder(BaseReportBuilder):
    """
    Builder responsible for transforming MyFreeScoreNow raw credit report JSON
    into normalized bureau-wise datasets (TransUnion, Experian, Equifax).
    
    Ensures:
    - All bureaus always exist in output
    - Missing bureau data produces empty templates
    - Parent helper methods are reused
    """

    BUREAU_MAP = {
        "TU": "TransUnion",
        "EXP": "Experian",
        "EFX": "Equifax"
    }

    OLD_BUREAU_MAP = {"TransUnion", "Experian", "Equifax"}
    # -------------------------
    # CONSTRUCTOR
    # -------------------------
    def __init__(self, raw_json: dict):
        self.raw_json = raw_json or {}
        self.bureaus: dict = {}

    def __get_original_creditor(self, account: dict, collection_block: list) -> str:
        """
        Extract original creditor from collection block.
        """
        original_creditor = account.get("originalCreditor") or ""
        if original_creditor and original_creditor != "":
            return original_creditor
        
        account_number = account.get("accountNumber")
        for collection in collection_block or []:
            if collection.get("accountNumber") == account_number:
                return collection.get("originalCreditorName") or "-"

        return "-"
    
    # ---------------------------------------------------------
    # PERSONAL INFO
    # ---------------------------------------------------------
    def _fill_personal_info(self, bureau: dict, block: dict):
        """
        Populate consumer personal information.
        """

        subject = self._ensure_dict(block.get("subject", {}) or {})

        name = subject.get("currentName", {}) or {}
        bureau["name"] = f"{name.get('firstName','')} {name.get('lastName','')}".strip() or "-"

        bureau["also_known_as"] = ", ".join(
            a.get("lastName", "")
            for a in self._ensure_list(subject.get("aliases") or [])
            if isinstance(a, dict) and a.get("lastName")
        ) or "-"

        bureau["birth_year"] = (
            self._convert_timestamp(subject.get("dateOfBirth"))
            if subject.get("dateOfBirth") else "-"
        )

        # Current Address
        c_address = self._ensure_dict(subject.get("currentAddress", {}) or {})
        bureau["c_address"] = " ".join(
            str(c_address.get(k, ""))
            for k in ["line1", "line3", "line4", "line5"]
            if c_address.get(k)
        ) or "-"

        # Previous Address
        bureau["p_address"] = []
        p_addresses = subject.get("previousAddresses")

        if isinstance(p_addresses, dict):
            p_addresses = [p_addresses]

        for addr in p_addresses or []:
            address = " ".join(
                str(addr.get(k, ""))
                for k in ["line1", "line3", "line4", "line5"]
                if addr.get(k)
            )
            if address:
                bureau["p_address"].append(address)

        # Employer
        bureau["c_employer"] = []
        employments = subject.get("employmentHistory")

        if isinstance(employments, dict):
            employments = [employments]

        if employments:
            employments.sort(
                key=lambda x: x.get("startDate", 0),
                reverse=True
            )
            for emp in employments:
                name = emp.get("employerName")
                if name:
                    bureau["c_employer"].append(name)

    # ---------------------------------------------------------
    # SCORE
    # ---------------------------------------------------------
    def _fill_score(self, bureau: dict, block: dict):
        """
        Fill credit score & report date.
        """
        bureau["credit_report_date"] = (
            self._convert_timestamp(block.get("reportGenerated"))
            if block.get("reportGenerated") else "-"
        )

        bureau["credit_score"] = (
            self._ensure_dict(block.get("creditScore", {})).get("score", 0)
        )

    # ---------------------------------------------------------
    # ACCOUNTS
    # ---------------------------------------------------------
    async def _fill_accounts(self, bureau: dict, block: dict):
        """
        Populate trade lines and calculate positives / negatives.
        """

        accounts = (
            self._ensure_list(block.get("revolvingAccounts") or []) +
            self._ensure_list(block.get("installmentAccounts") or []) +
            self._ensure_list(block.get("mortgageAccounts") or []) +
            self._ensure_list(block.get("otherAccounts") or [])
        )

        positives = 0
        negatives = 0

        for account in accounts or []:
            try:
                account_details = {}

                account_details["sort_order"] = account.get("id")
                account_details["account_id"] = account.get("id")
                account_details["account_type"] = account.get("accountType", "-") or "-"
                account_details["account_number"] = account.get("accountNumber", "-") or "-"
                account_details["open_close"] = "O" if account.get("accountOpen") else "C"
                account_details["account_designator"] = account.get("activityDesignator", "-")
                account_details["account_type_details"] = account.get("accountType", "-")
                account_details["account_type_symbol"] = (account.get("accountType", "-") or "-")[0]
                account_details["original_creditor"] = self.__get_original_creditor(
                    account, self._ensure_list(block.get("collections") or [])
                )
                account_details["account_status"] = account.get("accountStatus", "-")
                account_details["monthly_payment"] = account.get("monthlyPayment", {}).get("amount", "0")
                account_details["date_opened"] = self._convert_timestamp(account.get("dateOpened"))
                account_details["current_balance"] = account.get("balanceAmount", {}).get("amount", "0")
                account_details["credit_limits"] = account.get("creditLimitAmount", {}).get("amount", "0")
                account_details["no_of_months"] = account.get("termDurationMonths", "0")
                account_details["past_due"] = account.get("pastDueAmount", {}).get("amount", "0")
                account_details["pay_status"] = account.get("paymentResponsibility", "-")
                account_details["date_reported"] = self._convert_timestamp(account.get("reportedDate"))
                account_details["date_last_active"] = self._convert_timestamp(account.get("lastActivityDate"))
                account_details["date_last_payment"] = self._convert_timestamp(account.get("lastPaymentDate", "-"))
                account_details["account_name"] = (
                    account.get("accountName", "-").replace(",", "")
                )
                account_details["bureau_code"] = bureau["bureau"]

                # ------------------
                # Comments
                # ------------------
                comments = "-"

                if isinstance(account.get("comments"), dict):
                    comments = account["comments"].get("description", "-")
                elif isinstance(account.get("comments"), list):
                    comments = " ".join(
                        c.get("description", "")
                        for c in account["comments"]
                    )

                account_details["comments"] = comments

                account_details["derogatory"] = (
                    "derogatory" in comments.lower()
                )

                # ------------------
                # Payment History
                # ------------------
                pay_history = []
                report_date = bureau.get("credit_report_date", None)
                report_date = datetime.strptime(report_date, "%Y-%m-%d") if report_date else None
                
                for entry in self._ensure_list(account.get("paymentHistory", [])):
                    year = entry.get("year")
                    for month, status_obj in entry.items():
                        if month == "year":
                            continue
                        
                        month_num = month_map.get(month.lower())
                        if not month_num:
                            continue
                        
                        status_val = status_obj.get("value", "")
                        status = payment_status_map.get(status_val, status_val)
                        if report_date:
                            if datetime.strptime(f"{year}-{month_num}-28", "%Y-%m-%d") < report_date:
                                pay_history.append({
                                    "date": f"{year}-{month_num}-15",
                                    "status": status
                                })
                        else:
                            pay_history.append({
                                "date": f"{year}-{month_num}-01",
                                "status": status
                            })

                pay_history.sort(
                    key=lambda x: x["date"],
                    reverse=True
                )

                account_details["pay_history"] = pay_history

                # ------------------
                # Positive / Negative
                # ------------------
                is_negative, reason = await get_positive_negative_account(account_details)

                account_details["negative"] = is_negative
                account_details["negative_reason"] = reason
                account_details["last_30_count"] = self._late_payment_count(pay_history, "30")
                account_details["last_60_count"] = self._late_payment_count(pay_history, "60")
                account_details["last_90_count"] = self._late_payment_count(pay_history, "90")

                if is_negative:
                    negatives += 1
                else:
                    positives += 1

                bureau["account_history"].setdefault(
                    account_details["account_name"], []
                ).append(account_details)

            except Exception as e:
                print(f"MyFreeScoreNow account parse error: {e}")

        bureau["positive"] = positives
        bureau["negative"] = negatives

    # ---------------------------------------------------------
    # INQUIRIES
    # ---------------------------------------------------------
    def _fill_inquiries(self, bureau: dict, block: dict):
        for inquiry in block.get("inquiries", []) or []:
            bureau["inquiry"].append({
                "inquiry_date": self._convert_timestamp(inquiry.get("reportedDate")),
                "subscriber_name": inquiry.get("contactInformation", {}).get("contactName", "-"),
                "business_type": self._ensure_dict(inquiry.get("prefix", {})).get("description", "-")
            })

    # ---------------------------------------------------------
    # PUBLIC RECORDS
    # ---------------------------------------------------------
    def _fill_public_records(self, bureau: dict, block: dict):
        public = self._ensure_dict(block.get("publicRecords") or {})

        for record in self._ensure_list(public.get("bankruptcies", [])):
            bureau["public_record"].append({
                "sort_order": None,
                "reference_number": record.get("referenceNumber", "-"),
                "classification": (record.get("dispositionStatus") or {}).get("description", "-"),
                "type": "Bankruptcy",
                "status": (record.get("dispositionStatus") or {}).get("description", "-"),
                "date_reported": self._convert_timestamp(record.get("filedDate")),
                "closing_date": "-",
                "asset_amount": (record.get("assetAmount") or {}).get("amount", "0"),
                "liability": (record.get("liability") or {}).get("amount", "0"),
                "court_name": record.get("courtName", "-")
            })

        for record in self._ensure_list(public.get("judgments", [])):
            bureau["public_record"].append({
                "sort_order": None,
                "reference_number": record.get("caseDocumentNumber", "-"),
                "classification": (record.get("status") or {}).get("description", "-"),
                "type": "Judgment",
                "status": (record.get("status") or {}).get("description", "-"),
                "date_reported": self._convert_timestamp(record.get("reportedDate")),
                "closing_date": self._convert_timestamp(record.get("satisfiedDate")),
                "liability": (record.get("amount") or {}).get("amount", "0"),
                "court_name": record.get("courtName", "-")
            })

        for record in self._ensure_list(public.get("liens", [])):
            bureau["public_record"].append({
                "sort_order": None,
                "reference_number": record.get("caseDocumentNumber", "-"),
                "classification": record.get("status", "-"),
                "type": "Lien",
                "status": record.get("status", "-"),
                "date_reported": self._convert_timestamp(record.get("reportedDate")),
                "liability": (record.get("lienAmount") or {}).get("amount", "0"),
                "court_name": record.get("courtName", "-")
            })

    # ---------------------------------------------------------
    # SUMMARY
    # ---------------------------------------------------------
    def _fill_summary(self, bureau: dict, block: dict):
        summary = block.get("summary", {}) or {}

        bureau["summary"]["TotalAccounts"] = len(bureau["account_history"])
        bureau["summary"]["OpenAccounts"] = summary.get("totalOpenAccounts", {}).get("totalAccounts", 0)
        bureau["summary"]["CloseAccounts"] = (
            bureau["summary"]["TotalAccounts"] - bureau["summary"]["OpenAccounts"]
        )
        bureau["summary"]["DerogatoryAccounts"] = sum(
            acc["derogatory"]
            for lst in bureau["account_history"].values()
            for acc in lst
        )
        bureau["summary"]["DelinquentAccounts"] = sum(
            acc["negative"]
            for lst in bureau["account_history"].values()
            for acc in lst
        )

     # -------------------------
    
    # Update sort order for public records
    # -------------------------
    def __update_sort_order(self, public_records: list):
        sort_counter = 1

        for i, current in enumerate(public_records):

            if current.get("sort_order") is not None:
                continue

            # assign to current
            current["sort_order"] = sort_counter

            # assign same order to duplicates
            for j in range(i + 1, len(public_records)):
                other = public_records[j]

                if (
                    other.get("sort_order") is None and
                    current.get('reference_number') is not None and
                    other.get('reference_number') is not None and
                    current.get('reference_number') == other.get('reference_number')
                ):
                    other["sort_order"] = sort_counter

            sort_counter += 1
      
    # ---------------------------------------------------------
    # BUILD
    # ---------------------------------------------------------
    async def build(self) -> dict:
        """
        Build all bureaus from providerViews.

        Always returns all 3 bureaus even if missing.
        """

        if 'providerViews' in self.raw_json:
            provider_views = self.raw_json.get("providerViews", [])

            if not provider_views:
                raise CustomException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    message="We're sorry, but there was an error processing your request. "
                            "Due to invalid report format."
                )

            # Pre-create empty bureaus
            for name in self.BUREAU_MAP.values():
                bureau = BureauTemplate.empty()
                bureau["bureau"] = name
                self.bureaus[name] = bureau

            for provider_block in provider_views:
                code = provider_block.get("provider")
                bureau_name = self.BUREAU_MAP.get(code)

                if not bureau_name:
                    continue

                bureau = self.bureaus[bureau_name]

                try:
                    self._fill_personal_info(bureau, provider_block.get("summary", {}))
                    self._fill_score(bureau, provider_block.get("summary", {}))
                    await self._fill_accounts(bureau, provider_block)
                    self._fill_inquiries(bureau, provider_block)
                    self._fill_public_records(bureau, provider_block)
                    self._fill_summary(bureau, provider_block)

                except Exception as e:
                    print(f"MyFreeScoreNow bureau build failed: {bureau_name} -> {e}")

            self.__update_sort_order(
                [record for report in self.bureaus.values()
                    for record in report['public_record']]
            )
            
        else:
            provider_block = self._extract_provider_block()

            borrower_block = provider_block.get("Borrower", {}) or {}
            sources_block = provider_block.get("Sources", {}) or {}
            summary_block = provider_block.get("Summary", {}) or {}

            for bureau_name in self.OLD_BUREAU_MAP:
                bureau = BureauTemplate.empty()
                bureau["bureau"] = bureau_name

                try:
                    # -------------------
                    # Personal Info
                    # -------------------
                    super()._fill_personal_info(bureau, borrower_block)

                    # -------------------
                    # Score
                    # -------------------
                    super()._fill_score(
                        bureau,
                        {
                            "borrower": borrower_block,
                            "sources": sources_block
                        }
                    )

                    # -------------------
                    # Accounts
                    # -------------------
                    await super()._fill_accounts(bureau, provider_block)

                    # -------------------
                    # Inquiries
                    # -------------------
                    super()._fill_inquiries(bureau, provider_block)

                    # -------------------
                    # Public Records
                    # -------------------
                    super()._fill_public_records(bureau, provider_block)

                    # -------------------
                    # Summary
                    # -------------------
                    bureau_summary = (
                        summary_block
                            .get("TradelineSummary", {})
                            .get(bureau_name, {})
                    )

                    super()._fill_summary(bureau, bureau_summary)

                except Exception as e:
                    # Do not break entire report for one bureau
                    print(f"[MyFreeScoreNow] Bureau build failed: {bureau_name} -> {e}")

                self.bureaus[bureau_name] = bureau
        
        self._fill_missing_account_names()
        
        return self.bureaus
