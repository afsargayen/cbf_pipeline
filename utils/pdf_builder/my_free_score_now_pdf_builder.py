import json
from typing import Optional

from .base import BasePDFBuilder


class MyFreeScoreNowPDFBuilder(BasePDFBuilder):

    def _ensure_list(self, value):
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return []
    
    def get_provider_name(self) -> str:
        return "MyFreeScoreNow"
    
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
    
    def _get_creditor_details(self) -> Optional[list[dict]]:
        if not self.directory:
            return None

        try:
            with open(
                f"{self.directory}/credit_report.json", "r"
            ) as file:
                raw_data = json.load(file)
        except Exception:
            return None

        if 'providerViews' in raw_data: 
            creditors: list[dict] = []
            seen_ids: set = set()

            provider_views = raw_data.get("providerViews") or []
            if not isinstance(provider_views, list):
                return None

            for provider_block in provider_views:
                all_accounts = (
                    self._ensure_list(provider_block.get("revolvingAccounts")) +
                    self._ensure_list(provider_block.get("installmentAccounts")) +
                    self._ensure_list(provider_block.get("mortgageAccounts")) +
                    self._ensure_list(provider_block.get("otherAccounts"))
                )

                for account in all_accounts:
                    if not isinstance(account, dict):
                        continue

                    acc_id = account.get("id")
                    if not acc_id or acc_id in seen_ids:
                        continue

                    contact = account.get("contactInformation") or {}
                    if not isinstance(contact, dict):
                        continue
                    
                    if not contact.get("contactName") and not contact.get("address") and not contact.get("phone"):
                        continue
                    
                    address = contact.get("address") or {}
                    phone = contact.get("phone") or {}

                    # Build phone safely
                    telephone = "".join(
                        str(phone.get(k, ""))
                        for k in ("areaCode", "exchange", "extension")
                        if phone.get(k)
                    ) or "-"
                    
                    if self.__is_duplicate_creditor(creditors, contact.get("contactName"), telephone):
                        continue
                    
                    creditor = {
                        "name": contact.get("contactName", "-"),
                        "CreditAddress": {
                            "unparsedStreet": address.get("line1") or "-",
                            "city": address.get("line3") or "-",
                            "stateCode": address.get("line4") or "-",
                            "postalCode": address.get("line5") or "-",
                        },
                        "telephone": telephone,
                    }

                    seen_ids.add(acc_id)
                    creditors.append(creditor)

            return creditors or None
        else:
            return super()._get_creditor_details()
    