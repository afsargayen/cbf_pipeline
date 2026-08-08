from .base import BaseReportBuilder
from ..common import BureauTemplate, CustomException, remove_at_sign_from_keys


class IdentityIqBuilder(BaseReportBuilder):
    """
    Builder responsible for transforming IdentityIQ raw credit report JSON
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
        self.bureaus: dict = {}

    # -------------------------
    # BUILD
    # -------------------------
    async def build(self) -> dict:
        """
        Always returns 3 bureaus even if missing in source.
        """

        provider_block = self._extract_provider_block()

        # Normalize keys once
        provider_block = remove_at_sign_from_keys(provider_block)

        borrower_block = provider_block.get("Borrower", {}) or {}
        sources_block = provider_block.get("Sources", {}) or {}
        summary_block = provider_block.get("Summary", {}) or {}

        for bureau_name in self.BUREAU_MAP:
            bureau = BureauTemplate.empty()
            bureau["bureau"] = bureau_name

            try:
                # --------------------
                # Personal Info
                # --------------------
                self._fill_personal_info(bureau, borrower_block)

                # --------------------
                # Credit Score
                # --------------------
                self._fill_score(
                    bureau,
                    {
                        "borrower": borrower_block,
                        "sources": sources_block
                    }
                )

                # --------------------
                # Accounts
                # --------------------
                await self._fill_accounts(bureau, provider_block)

                # --------------------
                # Inquiries
                # --------------------
                self._fill_inquiries(bureau, provider_block)

                # --------------------
                # Public Records
                # --------------------
                self._fill_public_records(bureau, provider_block)

                # --------------------
                # Summary
                # --------------------
                bureau_summary = (
                    summary_block
                        .get("TradelineSummary", {})
                        .get(bureau_name, {})
                )

                self._fill_summary(bureau, bureau_summary)

            except Exception as e:
                # If anything breaks for this bureau,
                # we still return an empty valid bureau object
                print(f"[IdentityIqBuilder] Bureau build failed: {bureau_name} -> {e}")

            self.bureaus[bureau_name] = bureau

        self._fill_missing_account_names()
        
        return self.bureaus
