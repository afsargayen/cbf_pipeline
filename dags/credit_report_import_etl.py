"""Airflow DAG that extracts a JSON from Amazon S3, transforms it with Pandas, and loads it into DB."""

from __future__ import annotations

import logging
import os
import re
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import boto3
import pandas as pd
from airflow import DAG
from pymongo import MongoClient
from airflow.operators.python import PythonOperator

from config.settings import settings
from utils.s3_service import S3Service
from utils.common import get_report_date, serialize_df
from utils.action_plan_generator import ActionPlanGenerator
from utils.pdf_builder import get_pdf_builder
from utils.report_downloader import get_report_downloader
from utils.report_builder.smart_credit_builder import SmartCreditBuilder
from utils.transform_credit_report import (
    convert_to_dataframe,
    prepare_dataframes,
)


LOGGER = logging.getLogger(__name__)


def download_report(**context: Any) -> str:
    """Download the source CSV file from Amazon S3 into the Airflow container."""
    try:
        dag_run = context["dag_run"]

        conf = dag_run.conf

        client_id = conf.get("client_id")
        provider = conf.get("service_provider")
        user_name = conf.get("user_name")
        password = conf.get("password")
        ssn = conf.get("ssn", None)
        
        if not settings.IS_REPORT_SCRAPPED_FROM_JSON_FILE:
            downloader = get_report_downloader(provider)(
                str(client_id),
                user_name,
                password,
                ssn,
                False,
            )

            json_path = downloader.download()
        else:
            source = os.path.join(settings.BASE_DIR, "data", "credit_report.json")

            destination_dir = os.path.join(os.getcwd(), "data", "reports", client_id)
            os.makedirs(destination_dir, exist_ok=True)

            json_path = os.path.join(destination_dir, "credit_report.json")

            shutil.copy2(source, json_path)
            
        return {"json_path": str(json_path), "client_id": client_id, "provider": provider}
    except Exception:
        LOGGER.exception("Extract task failed while downloading the CSV from S3")
        raise


def transform_report(**context: Any) -> str:
    """Clean the downloaded CSV with Pandas and save a transformed CSV file."""
    try:
        task_instance = context["ti"]  # Read the current Airflow task instance from the PythonOperator context.
        data = task_instance.xcom_pull(task_ids="download_report") # Get the raw file path produced by extract.
        json_path = data["json_path"]
        if not json_path:
            raise ValueError("Extract task did not return a raw file path")
        LOGGER.info("Reading raw json from %s", json_path)
        
        with open(json_path) as jsonfile:
            report_data = json.load(jsonfile)
        
        builder = SmartCreditBuilder(report_data)
        credit_report = builder.build()
        if isinstance(credit_report, str):
            credit_report = json.loads(credit_report)
        
        score_df, personal_info_df, accounts_df, inquiry_df, public_records_df, summary_df = prepare_dataframes(credit_report)
        
        result = {
            "client_id": data["client_id"],
            "provider": data["provider"],
            "scores": serialize_df(score_df).to_dict("records"),
            "personal_info": serialize_df(personal_info_df).to_dict("records"),
            "accounts": serialize_df(accounts_df).to_dict("records"),
            "inquiries": serialize_df(inquiry_df).to_dict("records"),
            "public_records": serialize_df(public_records_df).to_dict("records"),
            "summary": serialize_df(summary_df).to_dict("records"),
        }

        return result

    except Exception as e:  # Catch every unexpected error so the full traceback lands in task logs.
        print(e)
        LOGGER.exception("Transform task failed while cleaning the CSV", e)  # Log the transform failure with traceback.
        raise  # Re-raise the error so Airflow marks the task as failed and can retry it.


def upload_credit_report(**context:Any):
    payload = context["ti"].xcom_pull(task_ids="transform_report")
    
    file_dir = os.path.join(settings.BASE_DIR, "data", "reports", payload["client_id"])
    report_date = get_report_date(convert_to_dataframe(payload["scores"]))
    pdf_builder = get_pdf_builder(
        payload["provider"]
    )({
        "scores": payload["scores"],
        "personal_info": payload["personal_info"],
        "accounts": payload["accounts"],
        "inquiries": payload["inquiries"],
        "public_records": payload["public_records"],
    }, file_dir)
    
    pdf_builder.build(report_date)
    
    s3 = S3Service()

    uploaded_files = {}

    for filename in os.listdir(file_dir):
        file_path = os.path.join(file_dir, filename)

        if not os.path.isfile(file_path):
            continue

        s3_url = s3.upload_file(
            local_file_path=file_path,
            s3_key=f"{payload['client_id']}/{report_date}/{filename}",
        )

        uploaded_files[filename] = s3_url
        
    shutil.rmtree(file_dir)
    
    result = {
        "client_id": payload["client_id"],
        "provider": payload["provider"],
        "scores": payload["scores"],
        "personal_info": payload["personal_info"],
        "accounts": payload["accounts"],
        "inquiries": payload["inquiries"],
        "public_records": payload["public_records"],
        "summary": payload["summary"],
        "json_path": uploaded_files.get("credit_report.json", None),
        "pdf_path": uploaded_files.get("credit_report.pdf", None)
    }

    return result      
        

def generate_action_plan(**context:Any):
    payload = context["ti"].xcom_pull(task_ids="upload_credit_report")
    
    report_date = get_report_date(convert_to_dataframe(payload["scores"]))
    generator = ActionPlanGenerator(report_date)
    action_df = generator.generate(
        convert_to_dataframe(payload["accounts"])
    )
    action_df = action_df.query("action_plans.notna()").drop_duplicates(
        subset=["sort_order"],
        keep="first"
    ).reset_index(drop=True)
    
    result = {
        "client_id": payload["client_id"],
        "provider": payload["provider"],
        "scores": payload["scores"],
        "personal_info": payload["personal_info"],
        "accounts": payload["accounts"],
        "inquiries": payload["inquiries"],
        "public_records": payload["public_records"],
        "summary": payload["summary"],
        "action_plan": serialize_df(action_df).to_dict("records"),
        "json_path": payload["json_path"],
        "pdf_path": payload["pdf_path"]
    }

    return result


def save_report(**context:Any):
    """
    Save transformed report into DocumentDB.
    """

    try:
        ti = context["ti"]

        payload = ti.xcom_pull(task_ids="transform_report")

        client = MongoClient(
            settings.DOCUMENT_DB_URI,
            tls=True,
            tlsAllowInvalidHostnames=True,
        )

        db = client[settings.DOCUMENT_DB_NAME]

        report_collection = db.credit_reports

        report_document = {
            "client_id": payload["client_id"],
            "scores": payload["scores"],
            "personal_info": payload["personal_info"],
            "accounts": payload["accounts"],
            "inquiries": payload["inquiries"],
            "public_records": payload["public_records"],
            "summary": payload["summary"],
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

        result = report_collection.insert_one(report_document)

        client.close()

        return {
            "client_id": payload["client_id"],
            "credit_report_id": str(result.inserted_id),
        }

    except Exception:
        LOGGER.exception("Failed to save report into DocumentDB")
        raise


default_args = {
    "owner": "data-engineering-team",
    "depends_on_past": False,
    "email": [os.getenv("ALERT_EMAIL", "admin@example.com")],
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 0,
    "retry_delay": timedelta(minutes=5),
}


with DAG(
    dag_id="credit_report_pipeline",
    description="Fetch credit reports from providers, generate disputes and action plans, and store the results in AWS DocumentDB.",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule=None,          # Triggered by Node.js via Airflow REST API
    catchup=False,
    max_active_runs=5,      # How many clients (DAG runs) can be processed at the same time
    max_active_tasks=10,    # How many individual tasks across those clients can run at the same time.
    tags=[
        "credit-report",
        "disputes",
        "action-plans",
        "documentdb",
    ],
) as dag:  # Bind the DAG to the variable Airflow expects.
    download = PythonOperator(
        task_id="download_report",
        python_callable=download_report,
    )

    transform = PythonOperator(
        task_id="transform_report",
        python_callable=transform_report,
    )
    
    upload_report = PythonOperator(
        task_id="upload_credit_report",
        python_callable=upload_credit_report,
    )

    action_plan = PythonOperator(
        task_id="generate_action_plan",
        python_callable=generate_action_plan,
    )

    save = PythonOperator(
        task_id="save",
        python_callable=save_report,
    )

    download >> transform >> upload_report >> action_plan >> save
