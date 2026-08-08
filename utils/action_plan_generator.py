import pandas as pd
from datetime import datetime

from .common import (safe_lower, is_student_loan, is_collection_account)


class ActionPlanGenerator:
    def __init__(self, report_date):
        self.report_date = report_date
        self.rules = [
            self.revolving_account,
            self.pay_settle_account,
            self.installment_account,
            self.student_loan_account,
            self.default_student_loan_account,
        ]

    def generate(self, accounts_df):
        action_df = accounts_df.copy()

        action_df["action_plans"] = action_df.apply(
            self.detect,
            axis=1
        )

        return action_df


    def detect(self, account):
      for rule in self.rules:
          try:
              result = rule(account)

              if result:
                  return result

          except Exception as e:
              print(
                  f"Action plan '{rule.__name__}' failed "
                  f"for account '{account.get('account_name', 'Unknown')}': {e}"
              )

      return None


    def get_credit_limit(self, account):
        limit = pd.to_numeric(
            account.get("credit_limits"),
            errors="coerce",
        )

        if pd.isna(limit):
            return 0

        return limit


    def get_balance(self, account):
        balance = pd.to_numeric(
            account.get("current_balance"),
            errors="coerce",
        )

        if pd.isna(balance):
            return 0

        return balance


    def revolving_account(self, account):
        account_type_details = safe_lower(account, "account_type_details")
        account_type = safe_lower(account, "account_type")
        account_designator = safe_lower(account, "account_designator")
        account_status = safe_lower(account, "account_status")
        open_close = safe_lower(account, "open_close")

        is_revolving = (
            "revolving" in account_type
            or account_type == "credit line"
            or account_type_details in {
                "revolving account",
                "revolving",
                "credit card",
            }
        )

        is_open = (
            account_status == "open"
            or open_close == "o"
        )

        is_not_terminated = (
            account_designator != "terminated"
        )

        if (
            is_revolving
            and self.get_credit_limit(account) > 0
            and is_open
            and is_not_terminated
        ):
            return "utilization_ratio"

        return None


    def pay_settle_account(self, account):
        if (
            account["current_balance"] > 0
            and pd.notna(account["pay_status"])
        ):
          pay_status = safe_lower(account, "pay_status")

          if "charge" in pay_status and "off" in pay_status:
            return "pay_settle_account"

          if is_collection_account(account) and "paid" not in pay_status:
            date_opened = account["date_opened"]
            date_reported = account["date_reported"]

            if pd.isna(date_opened) or pd.isna(date_reported):
                return None

            years = (date_reported - date_opened).days / 365

            if not (years > 2):
              return "pay_settle_account"

        return None


    def installment_account(self, account):
        account_type_details = safe_lower(account, "account_type_details")
        account_type = safe_lower(account, "account_type")
        account_status = safe_lower(account, "account_status")
        open_close = safe_lower(account, "open_close")

        is_installment = (
            "installment" in account_type
            or account_type == "auto loan"
            or account_type_details in {
                "installment",
                "auto loan"
            }
        )

        is_open = (
            account_status == "open"
            or open_close == "o"
        )

        if (
            is_installment
            and self.get_credit_limit(account) < 1
            and is_open
            and self.get_balance(account) > 0
        ):
            return "installment_account"

        return None


    def student_loan_account(self, account):
        if is_student_loan(account) and self.get_balance(account) > 0:
            if isinstance(self.report_date, str):
                report_date = datetime.strptime(self.report_date, "%Y-%m-%d")
            else:
                report_date = self.report_date

            sorted_pay_history = sorted(
                [
                    item
                    for item in account["pay_history"]
                    if item.get("date")
                    and datetime.strptime(item["date"], "%Y-%m-%d") < report_date
                ],
                key=lambda x: datetime.strptime(x["date"], "%Y-%m-%d"),
                reverse=True,
            )

            if len(sorted_pay_history) > 0:
                late_payments = []
                for late_pay in sorted_pay_history:
                    status = late_pay.get('status', '').lower()
                    if (status in ['ok'] or
                            datetime(2020, 3, 1) <=
                            datetime.strptime(late_pay['date'], "%Y-%m-%d") <= datetime(2024, 9, 1)):
                        break
                    status = late_pay.get("status")

                    try:
                        late_payments.append(int(status))
                    except (TypeError, ValueError):
                        late_payments.append(0)

                if sum(late_payments) >= 90:
                    return "student_loan"

        return None


    def default_student_loan_account(self, account):
        if is_student_loan(account) and self.get_balance(account) > 0:
          account_type_details = safe_lower(account, "account_type_details")
          account_type = safe_lower(account, "account_type")
          pay_status = safe_lower(account, "pay_status")
          account_status = safe_lower(account, "account_status")

          if any(
              "collection" in str(x).lower() for x in [account_type_details, account_type, account_status, pay_status]
          ):
              return "default_student_loan"

        return None
