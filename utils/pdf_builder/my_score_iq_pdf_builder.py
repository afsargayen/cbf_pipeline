import json
from typing import Optional

from .base import BasePDFBuilder
from ..common import (
    parse_date,
    is_same_account
)


class MyScoreIqPDFBuilder(BasePDFBuilder):

    def _ensure_list(self, value):
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return []
    
    def get_provider_name(self) -> str:
        return "MyScoreIQ"
    
    def __convert_timestamp(self, timestamp) -> str:
        """
        Converts multiple date formats / timestamps into YYYY-MM-DD
        """
        try:
            date = parse_date(timestamp)
            return date.strftime("%Y-%m-%d") if date else "-"
        except Exception:
            return "-"
    
    def __is_duplicate_creditor(
        self,
        creditors: list[dict],
        name: str,
        telephone: str
    ) -> bool:
        if not name or not telephone:
            return False

        key = (name.strip().lower(), telephone.strip())

        seen = {
            (
                c.get("name", "").strip().lower(),
                c.get("telephone", "").strip()
            )
            for c in creditors
            if isinstance(c, dict)
        }

        return key in seen

    def __is_account_duplicate(self, current: dict, previous: dict) -> bool:
        return is_same_account(
            {
                "account_number": current.get("number", ""),
                "account_name": current.get("name", ""),
                "account_type_details": current.get(
                        "type_definition_flags", {}
                    ).get("industry_and_account_type", "-"),
                "account_type": current.get("type", ""),
                "date_opened": self.__convert_timestamp(current.get("date_opened", "")),
                "credit_limits": (
                    current.get("limit", {}).get("$")
                    if isinstance(current.get("limit"), dict)
                    else current.get("limit", "-")
                )
            }, {
                "account_number": previous.get("number", ""),
                "account_name": previous.get("name", ""),
                "account_type_details": previous.get(
                        "type_definition_flags", {}
                    ).get("industry_and_account_type", "-"),
                "account_type": previous.get("type", ""),
                "date_opened": self.__convert_timestamp(previous.get("date_opened", "")),
                "credit_limits": (
                    previous.get("limit", {}).get("$")
                    if isinstance(previous.get("limit"), dict)
                    else previous.get("limit", "-")
                )
            }
        )
        
    def _get_creditor_details(self) -> Optional[list[dict]]:
        if not self.credit_report.json_path:
            return None

        try:
            with open(
                f"{self.credit_report.json_path}/credit_report.json", "r"
            ) as file:
                raw_data = json.load(file)
        except Exception:
            return None

        creditors: list[dict] = []
        seen_accounts: list[dict] = []

        provider_views = self._ensure_list(raw_data.get("data")) or []
        
        for provider_block in provider_views:
            accounts = self._ensure_list(provider_block.get("accounts")) or []

            for account in accounts:
                if not isinstance(account, dict):
                    continue

                creditor = account.get("creditor")
                if not isinstance(creditor, dict):
                    continue
                
                if not creditor.get("name") and not creditor.get("address") and not creditor.get("phone"):
                    continue
                
                # -------- DUPLICATE CHECK --------
                is_duplicate = False
                for seen in seen_accounts:
                    if (self.__is_account_duplicate(account, seen) or 
                        self.__is_duplicate_creditor(
                            creditors, creditor.get("name", "-"), 
                            creditor.get("phone", "-")
                        )
                    ):
                        is_duplicate = True
                        break

                if is_duplicate:
                    continue

                seen_accounts.append(account)

                # -------- SAFE EXTRACTION --------
                creditors.append({
                    "name": creditor.get("name", "-"),
                    "CreditAddress": {
                        "unparsedStreet": creditor.get("address", "-"),
                        "city": creditor.get("city", "-"),
                        "stateCode": creditor.get("state", "-"),
                        "postalCode": creditor.get("zipcode", "-"),
                    },
                    "telephone": creditor.get("phone", "-"),
                })

        return creditors or None
    