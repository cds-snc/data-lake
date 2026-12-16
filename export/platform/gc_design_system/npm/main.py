import json
import boto3
import logging
import os
import requests
from datetime import datetime

logger = logging.getLogger()
logger.setLevel("INFO")

# Environment variables
S3_BUCKET_NAME_TRANSFORMED = os.environ.get("S3_BUCKET_NAME_TRANSFORMED")
S3_BUCKET_NAME_RAW = os.environ.get("S3_BUCKET_NAME_RAW")
S3_OBJECT_PREFIX = os.environ.get("S3_OBJECT_PREFIX")
GLUE_CRAWLER_NAME = os.environ.get("GLUE_CRAWLER_NAME")

# NPM package configuration: package name -> first year to fetch download data for.
# The NPM API zero-fills days before a package existed, so start years prevent
# fetching meaningless history. @gcds-core packages start at the GCDS v1 launch.
NPM_PACKAGES = {
    "@cdssnc/gcds-components-react": 2023,
    "@cdssnc/gcds-components-vue": 2023,
    "@cdssnc/gcds-components-angular": 2023,
    "@cdssnc/gcds-components-react-ssr": 2023,
    "@gcds-core/components": 2026,
    "@gcds-core/components-angular": 2026,
    "@gcds-core/components-vue": 2026,
    "@gcds-core/components-react": 2026,
    "@gcds-core/tokens": 2026,
    "@gcds-core/css-shortcuts": 2026,
    "@gcds-core/fonts": 2026,
    "@gcds-core/create-app": 2026,
}


def fetch_npm_downloads_for_year(year, package_name):
    """Fetch NPM download statistics for a specific year and package."""
    start_date = f"{year}-01-01"
    end_date = f"{year}-12-31"

    # Adjust end date for current year to avoid future dates
    current_year = datetime.now().year
    if year == current_year:
        end_date = datetime.now().strftime("%Y-%m-%d")

    url = (
        f"https://api.npmjs.org/downloads/range/{start_date}:{end_date}/{package_name}"
    )

    response = requests.get(url)
    response.raise_for_status()
    return response.json()


def fetch_all_npm_data():
    """Fetch NPM download data for all packages and years from package start to current year."""
    current_year = datetime.now().year
    all_data = []

    for package_name, start_year in NPM_PACKAGES.items():
        for year in range(start_year, current_year + 1):
            try:
                year_data = fetch_npm_downloads_for_year(year, package_name)

                # Add metadata to each download record
                for download in year_data.get("downloads", []):
                    download["package"] = year_data.get("package", package_name)
                    download["year"] = year
                    download["fetched_at"] = datetime.utcnow().isoformat()
                    all_data.append(download)

            except Exception as e:
                error_msg = f"Failed to fetch NPM data for package {package_name}, year {year}: {str(e)}"
                logger.error(error_msg)
                # Continue with other packages/years instead of failing completely
                continue

        logger.info("Fetched NPM data for package %s", package_name)

    return all_data


def handler(event, context):
    try:
        records = fetch_all_npm_data()
    except Exception as e:
        return {"statusCode": 500, "body": f"Failed to fetch from NPM API: {str(e)}"}

    if not records:
        return {"statusCode": 200, "body": "No NPM download data found"}

    # Convert records to newline-delimited JSON (JSONL) for Athena
    lines = [json.dumps(record) for record in records]

    date_suffix = datetime.utcnow().strftime("%Y-%m-%d")
    s3_key_transformed = f"{S3_OBJECT_PREFIX}/npm_downloads.json"
    s3_key_raw = f"{S3_OBJECT_PREFIX}/npm_downloads_{date_suffix}.json"

    try:
        s3 = boto3.client("s3")
        s3.put_object(
            Bucket=S3_BUCKET_NAME_TRANSFORMED,
            Key=s3_key_transformed,
            Body="\n".join(lines).encode("utf-8"),
            ContentType="application/json",
        )

        s3.put_object(
            Bucket=S3_BUCKET_NAME_RAW,
            Key=s3_key_raw,
            Body="\n".join(lines).encode("utf-8"),
            ContentType="application/json",
        )
        logger.info(
            "Successfully uploaded NPM download data to S3: %s and %s",
            s3_key_transformed,
            s3_key_raw,
        )

        # Trigger Glue crawler to update table schema
        try:
            glue = boto3.client("glue")
            glue.start_crawler(Name=GLUE_CRAWLER_NAME)
        except Exception as crawler_error:
            # Don't fail the whole job if crawler fails
            logger.warning(f"Failed to start crawler: {crawler_error}")

    except Exception as e:
        return {"statusCode": 500, "body": f"Failed to upload to S3: {str(e)}"}

    return {
        "statusCode": 200,
        "body": f"Saved {len(lines)} NPM download records to s3://{S3_BUCKET_NAME_RAW}/{s3_key_raw} and s3://{S3_BUCKET_NAME_TRANSFORMED}/{s3_key_transformed}",
    }
