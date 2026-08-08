import pandas as pd
from datetime import datetime, timedelta, timezone

from utils.common import (is_student_loan, is_collection_account, is_same_account, name_similarity, number_similarity, is_late_payment)
from .base_dispute_detector import BaseDisputeDetector


class AccountDisputeDetector(BaseDisputeDetector):

    def __init__(self):
        self.checks = [
            self.is_duplicate_account,
            self.is_debt_buyer_and_original_creditor,
            self.is_outdated_account,
            self.is_authorized_user,
            self.is_bankruptcy_account,
            self.is_cares_act_student_loan,
        ]
        
    def is_duplicate_account(self, row, filtered_df):
        if not row["negative"] or is_student_loan(row) or not row["current_balance"] > 0:
            return None

        for index, account_row in filtered_df.iterrows():
            if (
                row["bureau"] != account_row["bureau"]
                or row["sort_order"] == account_row["sort_order"]
                or not account_row["negative"]
                or is_student_loan(account_row)
                or row["current_balance"] != account_row["current_balance"]
            ):
                continue

            if (
                is_same_account(row, account_row)
                or (
                    pd.notna(row["original_creditor"])
                    and pd.notna(account_row["original_creditor"])
                    and is_collection_account(row)
                    and is_collection_account(account_row)
                    and name_similarity(row["original_creditor"], account_row["original_creditor"]) >= 0.8
                )
            ):
                return "Duplicate Accounts"

        return None

    def is_debt_buyer_and_original_creditor(self, row, filtered_df):
        if not row["negative"] or is_student_loan(row) or not row["current_balance"] > 0:
            return None

        for index, account_row in filtered_df.iterrows():
            if (
                row["sort_order"] == account_row["sort_order"]
                or not account_row["negative"]
                or row["current_balance"] != account_row["current_balance"]
                or is_student_loan(account_row)
                or is_collection_account(row) == is_collection_account(account_row)
            ):
                continue

            if (
                name_similarity(row["original_creditor"], account_row["account_name"]) > 0.7
                or name_similarity(row["account_name"], account_row["original_creditor"]) > 0.7
                or number_similarity(row["account_number"], account_row["account_number"]) > 0.85
                or (number_similarity(row["account_number"], account_row["account_number"]) > 0.55
                    and pd.notna(row["date_opened_month_year"])
                    and pd.notna(account_row["date_opened_month_year"])
                    and row["date_opened_month_year"] == account_row["date_opened_month_year"]
                ) or (pd.notna(row["date_last_active_month_year"])
                and pd.notna(account_row["date_last_active_month_year"])
                and row["date_last_active_month_year"] == account_row["date_last_active_month_year"]
                ) or (pd.notna(row["date_last_payment_month_year"])
                and pd.notna(account_row["date_last_payment_month_year"])
                and row["date_last_payment_month_year"] == account_row["date_last_payment_month_year"]
                )
            ):
                return "Debt buyer and original creditor reporting a balance"

        return None

    def is_outdated_account(self, row):
        if not row["negative"] or is_student_loan(row):
            return None

        if pd.notna(row["date_last_payment"]):
            date_of_last_payment = row["date_last_payment"]
            seven_years_ago = datetime.now(timezone.utc) - timedelta(days=7 * 365)
            if date_of_last_payment.replace(tzinfo=timezone.utc) < seven_years_ago:
                return "Outdated Account"

        return None

    def is_authorized_user(self, row):
        if not row["negative"]:
            return None

        pay_status = (row["pay_status"] or "").lower()
        current_balance = float(row["current_balance"] or 0)
        account_designator = (row["account_designator"] or "").lower()

        if ("charge" in pay_status and "off" in pay_status
            and current_balance != 0 and account_designator == "authorized user"):
            return "Authorized User"

        return None

    def is_bankruptcy_account(self, row, latest_public_record):
        if (
            not row["negative"]
            or latest_public_record is None
            or not row["current_balance"] > 0
            or (
                not pd.notna(row["date_last_active"]) and not pd.notna(row["date_last_payment"])
            )
        ):
          return None

        discharge_date = latest_public_record.get("closing_date")
        date_last_payment = row["date_last_payment"]
        last_active_date = row["date_last_active"]

        if not discharge_date:
            return None

        if (
            (date_last_payment and date_last_payment < discharge_date)
            or (last_active_date and last_active_date < discharge_date)
        ):
          return "Debt discharged in bankruptcy, reporting a balance"

        return None

    def is_cares_act_student_loan(self, row):
        if not row["negative"] or not is_student_loan(row, ["federal"]):
            return None

        pay_history = row["pay_history"] or []
        start_date = datetime(2020, 3, 1, tzinfo=timezone.utc)
        end_date = datetime(2024, 9, 1, tzinfo=timezone.utc)

        has_cares_late_payment = False

        for late in pay_history:
            if not isinstance(late, dict):
                continue

            status = (late.get("status") or "").lower()
            if not is_late_payment(status):
                continue

            date_str = late.get("date")
            if not date_str:
                continue

            try:
                d = datetime.strptime(date_str, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                )
            except Exception:
                continue

            if start_date <= d <= end_date:
                has_cares_late_payment = True
                break

        if has_cares_late_payment:
          return "Cares Act - Student Loan"

        return None
