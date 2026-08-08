from .base_dispute_detector import BaseDisputeDetector


class PublicRecordDisputeDetector(BaseDisputeDetector):

    def __init__(self):
        self.checks = [
            self.is_bankruptcy_discharge,
        ]
        
    def is_bankruptcy_discharge(self, row, filtered_df):
        if filtered_df is None:
            return None

        # Only check first public record
        if row.get("sort_order") != 1:
            return None

        bankruptcy_found = filtered_df["dispute_reason"].eq(
            "Debt discharged in bankruptcy, reporting a balance"
        ).any()

        if not bankruptcy_found:
            return "Bankruptcy Discharge or Dismissal"

        return None    
    