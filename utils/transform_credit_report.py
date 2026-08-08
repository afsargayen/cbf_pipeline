import re
import pandas as pd

from utils.dispute_detector import PersonalInfoDisputeDetector, PublicRecordDisputeDetector, AccountDisputeDetector
from .common import (
    get_mapping,
    assign_sort_order,
    get_latest_public_record,
    remove_leading_trailing_numbers
)


def convert_to_dataframe(data):
    """
    Converts a list of dictionaries to a pandas DataFrame.
    """
    if isinstance(data, list):
        return pd.DataFrame(data)
    else:
        raise ValueError("Input data must be a list of dictionaries.")
    
    
def clean_identifier(value: str) -> str:
    """Convert a column, schema, database, or table name into a safe uppercase identifier."""
    cleaned_value = value.strip().lower().replace(" ", "_")
    cleaned_value = re.sub(r"[^a-z0-9_]", "_", cleaned_value)
    cleaned_value = re.sub(r"_+", "_", cleaned_value).strip("_")
    if not cleaned_value:
        raise ValueError(f"Identifier became empty after cleaning: {value!r}")
    if cleaned_value[0].isdigit():
        cleaned_value = f"COL_{cleaned_value}"
    return cleaned_value


def clean_dataframe_columns(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Uppercase every column name and replace spaces with underscores."""
    cleaned_columns = [clean_identifier(str(column)) for column in dataframe.columns]
    if len(cleaned_columns) != len(set(cleaned_columns)):
        raise ValueError(f"Duplicate column names after cleaning: {cleaned_columns}")
    dataframe.columns = cleaned_columns
    return dataframe
    

def clean_text_columns(dataframe: pd.DataFrame, columns: list) -> pd.DataFrame:
    """
    Cleans specified text columns in a DataFrame by removing leading and trailing whitespace.
    """
    for column in columns:
        if column in dataframe.columns:
            dataframe[column] = dataframe[column].apply(remove_leading_trailing_numbers)
            
    return dataframe


def convert_date_columns(dataframe: pd.DataFrame, columns: list) -> pd.DataFrame:
    """
    Converts specified columns in a DataFrame to numeric types, coercing errors to NaN.
    """
    for column in columns:
        if column in dataframe.columns:
            dataframe[column] = pd.to_datetime(dataframe[column], errors="coerce")
    return dataframe


def convert_int_columns(dataframe: pd.DataFrame, columns: list) -> pd.DataFrame:
    """
    Converts specified columns in a DataFrame to numeric types, coercing errors to NaN.
    """
    for column in columns:
        if column in dataframe.columns:
            dataframe[column] = pd.to_numeric(dataframe[column], errors="coerce").fillna(0).astype(int)
    return dataframe


def convert_float_columns(dataframe: pd.DataFrame, columns: list) -> pd.DataFrame:
    """
    Converts specified columns in a DataFrame to numeric types, coercing errors to NaN.
    """
    for column in columns:
        if column in dataframe.columns:
            dataframe[column] = pd.to_numeric(dataframe[column], errors="coerce").fillna(0).astype(float)
    return dataframe


def build_month_year_columns(dataframe: pd.DataFrame, columns: list, only_year: bool = False) -> pd.DataFrame:
    """
    Extracts the month and year from a given string.
    """
    for column in columns:
        if column in dataframe.columns:
            # Create month-year column
            dataframe[f"{column}_month_year"] = (
                dataframe[column].dt.strftime("%Y-%m") 
                if not only_year else dataframe[column].dt.strftime("%Y")
            )
    
    return dataframe
            

def prepare_score_dataframe(scores: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for scores from a list of score dictionaries.
    """
    if not isinstance(scores, list):
        raise ValueError("Scores must be a list of dictionaries.")
    
    scores_df = clean_dataframe_columns(convert_to_dataframe(scores))
    scores_df = convert_date_columns(scores_df, ["credit_report_date"])
    
    return scores_df


def prepare_personal_info_dataframe(personal_info: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for personal information from a list of personal info dictionaries.
    """
    if not isinstance(personal_info, list):
        raise ValueError("Personal info must be a list of dictionaries.")
    
    personal_info_df = clean_dataframe_columns(convert_to_dataframe(personal_info))
    personal_info_df = clean_text_columns(personal_info_df, ["name"])
    personal_info_df = convert_date_columns(personal_info_df, ["birth_year"])
    personal_info_df = build_month_year_columns(personal_info_df, ["birth_year"], only_year=True)
    
    return personal_info_df


def prepare_account_dataframe(accounts: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for accounts from a list of account dictionaries.
    """
    if not isinstance(accounts, list):
        raise ValueError("Accounts must be a list of dictionaries.")
    
    accounts_df = clean_dataframe_columns(convert_to_dataframe(accounts))
    accounts_df = clean_text_columns(accounts_df, ["account_name", "original_creditor"])
    accounts_df = convert_date_columns(accounts_df, ["date_opened", "date_last_active", "date_last_payment", "date_reported"])
    accounts_df = convert_float_columns(accounts_df, ["current_balance", "credit_limits", "past_due"])
    accounts_df = convert_int_columns(accounts_df, ["no_of_months", "monthly_payment", "last_30_count", "last_60_count", "last_90_count"])

    object_cols = accounts_df.select_dtypes(include=["object"]).columns
    accounts_df[object_cols] = accounts_df[object_cols].replace(
        {
            "-": None,
            r"^\s*$": None,
        },
        regex=True,
    )
    accounts_df = build_month_year_columns(accounts_df, ["date_opened", "date_last_active", "date_last_payment", "date_reported"])
    accounts_df[["canonical_name", "type"]] = (
        accounts_df["account_name"].apply(get_mapping)
    )
    accounts_df = assign_sort_order(accounts_df)
    
    return accounts_df
    

def prepare_inquiry_dataframe(inquiries: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for inquiries from a list of inquiry dictionaries.
    """
    if not isinstance(inquiries, list):
        raise ValueError("Inquiries must be a list of dictionaries.")
    
    inquiries_df = clean_dataframe_columns(convert_to_dataframe(inquiries))
    inquiries_df = convert_date_columns(inquiries_df, ["inquiry_date"])
    inquiries_df = build_month_year_columns(inquiries_df, ["inquiry_date"])
    
    return inquiries_df


def prepare_public_record_dataframe(public_records: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for public records from a list of public record dictionaries.
    """
    if not isinstance(public_records, list):
        raise ValueError("Public records must be a list of dictionaries.")
    
    public_records_df = clean_dataframe_columns(convert_to_dataframe(public_records))
    public_records_df = clean_text_columns(public_records_df, ["type", "court_name"])
    public_records_df = convert_date_columns(public_records_df, ["date_reported", "closing_date"])
    public_records_df = convert_float_columns(public_records_df, ["asset_amount", "liability", "exempt_amount"])
    public_records_df = build_month_year_columns(public_records_df, ["date_reported", "closing_date"])
    public_records_df = assign_sort_order(public_records_df, "public_record")
    
    return public_records_df


def prepare_summary_dataframe(summary: list) -> pd.DataFrame:
    """
    Prepares a pandas DataFrame for summary from a list of summary dictionaries.
    """
    if not isinstance(summary, list):
        raise ValueError("Summary must be a list of dictionaries.")
    
    summary_df = clean_dataframe_columns(convert_to_dataframe(summary))
    summary_df = convert_float_columns(summary_df, ["total_balance", "total_monthly_payments"])
    summary_df = convert_int_columns(summary_df, ["total_accounts", "open_accounts", "close_accounts", "derogatory_accounts", "delinquent_accounts"])
    
    return summary_df

 
def prepare_dataframes(credit_report):
    """
    Builds pandas DataFrames for accounts and public records from a credit report dictionary.
    """
    if not isinstance(credit_report, dict):
        raise ValueError("Credit report must be a dictionary.")

    score_df = prepare_score_dataframe(credit_report.get("scores", []))
    personal_info_df = prepare_personal_info_dataframe(credit_report.get("personal_info", []))
    accounts_df = prepare_account_dataframe(credit_report.get("accounts", []))
    inquiry_df = prepare_inquiry_dataframe(credit_report.get("inquiries", []))
    public_records_df = prepare_public_record_dataframe(credit_report.get("public_records", []))
    summary = prepare_summary_dataframe(credit_report.get("summary", []))
    
    # Dispute detection for personal info
    personal_info_detector = PersonalInfoDisputeDetector()
    personal_info_df["dispute_reason"] = personal_info_df.apply(
        lambda row: personal_info_detector.detect(
            row,
            filtered_df=personal_info_df.drop(index=row.name),
        ),
        axis=1,
    )    
    
    # Dispute detection for accounts
    account_detector = AccountDisputeDetector()
    latest_public_record = get_latest_public_record(public_records_df)
    accounts_df["dispute_reason"] = accounts_df.apply(
        lambda row: account_detector.detect(
            row,
            filtered_df=accounts_df.drop(index=row.name),
            latest_public_record=latest_public_record,
        ),
        axis=1,
    )
    
    # Dispute detection for accounts
    public_record_detector = PublicRecordDisputeDetector()
    public_records_df["dispute_reason"] = public_records_df.apply(
        lambda row: public_record_detector.detect(
            row,
            filtered_df=accounts_df,
        ),
        axis=1,
    )
    
    return score_df, personal_info_df, accounts_df, inquiry_df, public_records_df, summary