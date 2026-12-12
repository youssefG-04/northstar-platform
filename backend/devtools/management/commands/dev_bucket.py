"""Create the development bucket in the local S3 stand-in (SeaweedFS, ADR-0028) if it does not exist.

Development settings only: in a cell, the bucket, its encryption and its policies come from infrastructure code.
"""

from typing import Any

from botocore.exceptions import ClientError
from django.core.management.base import BaseCommand

from contexts.files import storage


class Command(BaseCommand):
    help = "Create the local development bucket if it is missing."

    def handle(self, *args: Any, **options: Any) -> None:
        s3, name = storage.client(), storage.bucket()
        try:
            s3.head_bucket(Bucket=name)
        except ClientError:
            try:
                s3.create_bucket(Bucket=name)
            except s3.exceptions.BucketAlreadyOwnedByYou:  # a slow store: the check failed, the bucket was there
                self.stdout.write(f"bucket {name} exists")
                return
            self.stdout.write(f"created bucket {name}")
        else:
            self.stdout.write(f"bucket {name} exists")
