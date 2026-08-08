import os

import boto3
from botocore.exceptions import ClientError

from config.settings import settings


class S3Service:
    def __init__(self):
        self.bucket = settings.S3_BUCKET_NAME
        self.region = settings.AWS_DEFAULT_REGION
        self.base_folder = "reports"

        self.client = boto3.client(
            "s3",
            region_name=self.region,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        )

    def upload_file(self, local_file_path: str, s3_key: str) -> str:
        """
        Upload a local file to S3.

        Args:
            local_file_path: Local file path.
            s3_key: Object key in S3.
                    Example: reports/123/credit_report.json
        """
        key = f"{self.base_folder}/{s3_key}".lstrip("/")

        try:
            self.client.upload_file(
                Filename=local_file_path,
                Bucket=self.bucket,
                Key=key,
            )

            return f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}"

        except ClientError as e:
            raise RuntimeError(f"Failed to upload file: {e}") from e

    def download_file(self, s3_key: str, local_file_path: str) -> str:
        """
        Download an S3 object to a local file.

        Args:
            s3_key: Object key in S3.
            local_file_path: Destination path.
        """
        key = f"{self.base_folder}/{s3_key}".lstrip("/")

        os.makedirs(os.path.dirname(local_file_path), exist_ok=True)

        try:
            self.client.download_file(
                Bucket=self.bucket,
                Key=key,
                Filename=local_file_path,
            )

            return local_file_path

        except ClientError as e:
            raise RuntimeError(f"Failed to download file: {e}") from e