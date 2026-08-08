import re
import pandas as pd

from utils.common import (is_student_loan, is_collection_account, is_same_account, name_similarity, number_similarity, is_late_payment)
from .base_dispute_detector import BaseDisputeDetector


class PersonalInfoDisputeDetector(BaseDisputeDetector):

    def __init__(self):
        self.checks = [
            self.is_mixed_file,
        ]
    
    def _normalize_name(self, name):
        """
        Normalize a person's name for comparison.
        """
        if not name:
            return ""

        name = str(name).lower()

        # Remove punctuation
        name = re.sub(r"[^\w\s]", " ", name)

        # Split into words
        words = [w for w in name.split() if len(w) > 1]

        # Ignore order
        words.sort()

        return " ".join(words)
    
    
    def _is_same_person_name(self, name1, name2, threshold=0.90):
        """
        Returns True if two names likely belong to the same person.
        """

        n1 = self._normalize_name(name1)
        n2 = self._normalize_name(name2)

        if not n1 or not n2:
            return True  # Don't raise dispute if one name is missing

        return name_similarity(n1, n2) >= threshold
    
    
    def is_mixed_file(self, row, filtered_df):
        for _, other in filtered_df.iterrows():

            # Compare only across different bureaus
            if row["bureau"] == other["bureau"]:
                continue

            # Name mismatch
            if not self._is_same_person_name(
                row.get("name"),
                other.get("name"),
            ):
                return "Mixed File"

            # Birth year mismatch
            year1 = row.get("birth_year_month_year")
            year2 = other.get("birth_year_month_year")

            if (
                pd.notna(year1)
                and pd.notna(year2)
                and int(year1) != int(year2)
            ):
                return "Mixed File"

        return None
    