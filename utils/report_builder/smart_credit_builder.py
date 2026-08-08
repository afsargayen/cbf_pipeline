import json
from .base import BaseReportBuilder


class SmartCreditBuilder(BaseReportBuilder):
    """
    Builder responsible for transforming SmartCredit raw credit report JSON
    into normalized bureau-wise datasets (TransUnion, Experian, Equifax).

    Ensures:
    - All bureaus always exist in output
    - Missing bureau data produces empty templates
    - Parent helper methods are reused
    """

    BUREAU_MAP = {"TransUnion", "Experian", "Equifax"}

    # -------------------------
    # CONSTRUCTOR
    # -------------------------
    def __init__(self, raw_json: dict):
        self.raw_json = raw_json or {}
        self.bureaus: dict = {
            "scores": [],
            "personal_info": [],
            "accounts": [],
            "inquiries": [],
            "public_records": [],
            "summary": [],
        }

    # -------------------------
    # BUILD
    # -------------------------
    def build(self) -> dict:
        """
        Always returns 3 bureaus even if missing in source.
        """

        provider_block = self._extract_provider_block()

        borrower_block = provider_block.get("Borrower", {}) or {}
        sources_block = provider_block.get("Sources", {}) or {}
        summary_block = provider_block.get("Summary", {}) or {}

        for bureau_name in self.BUREAU_MAP:
            try:
                # -------------------
                # Personal Info
                # -------------------
                self._fill_personal_info(borrower_block, bureau_name)

                # -------------------
                # Score
                # -------------------
                self._fill_score(
                    {
                        "borrower": borrower_block,
                        "sources": sources_block
                    },
                    bureau_name
                )

                # -------------------
                # Accounts
                # -------------------
                self._fill_accounts(provider_block, bureau_name)

                # -------------------
                # Inquiries
                # -------------------
                self._fill_inquiries(provider_block, bureau_name)

                # -------------------
                # Public Records
                # -------------------
                self._fill_public_records(provider_block, bureau_name)

                # -------------------
                # Summary
                # -------------------
                self._fill_summary(bureau_name)

            except Exception as e:
                # Do not break entire report for one bureau
                print(f"[SmartCreditBuilder] Bureau build failed: {bureau_name} -> {e}")

            # self.bureaus[bureau_name] = bureau

        # self._fill_missing_account_names()
        return json.dumps(self.bureaus)
