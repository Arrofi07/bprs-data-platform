# Makes the silver files queryable with SQL: Glue describes the table, Athena runs it.
locals {
  env    = "dev"
  config = yamldecode(file("${path.module}/../../config/pipeline.yml"))

  # Every possible partition, so new files are found without a crawler.
  bank_codes = [for bank in local.config.banks : bank.code]
  periods = flatten([
    for year in range(2020, 2031) : [
      for quarter_end in ["03-31", "06-30", "09-30", "12-31"] : "${year}-${quarter_end}"
    ]
  ])
  silver_url = "s3://${aws_s3_bucket.data.id}/${local.env}/silver/report_line"
}

resource "aws_glue_catalog_database" "silver" {
  name = "bprs_${local.env}_silver"
}

# Tables in here are created by dbt, not by Terraform.
resource "aws_glue_catalog_database" "gold" {
  name = "bprs_${local.env}_gold"
}

resource "aws_glue_catalog_table" "report_line" {
  database_name = aws_glue_catalog_database.silver.name
  name          = "report_line"
  description   = "One row per line of an OJK report, values exactly as reported"
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    EXTERNAL                      = "TRUE"
    classification                = "parquet"
    "projection.enabled"          = "true"
    "projection.period.type"      = "enum"
    "projection.period.values"    = join(",", local.periods)
    "projection.bank_code.type"   = "enum"
    "projection.bank_code.values" = join(",", local.bank_codes)
    "storage.location.template"   = "${local.silver_url}/period=$${period}/bank=$${bank_code}"
  }

  partition_keys {
    name = "period"
    type = "date"
  }
  partition_keys {
    name = "bank_code"
    type = "string"
  }

  storage_descriptor {
    location      = local.silver_url
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    # Same columns as SCHEMA in src/bprs/silver.py.
    dynamic "columns" {
      for_each = [
        ["report_code", "string"],
        ["line_no", "int"],
        ["account_label", "string"],
        ["account_key", "string"],
        ["metric", "string"],
        ["value", "double"],
        ["unit", "string"],
        ["bank_name_in_report", "string"],
        ["source_file", "string"],
        ["ingested_at", "timestamp"],
      ]
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }
}

# Athena saves every query result as a file. They are temporary: deleted after 14 days.
resource "aws_s3_bucket" "athena_results" {
  bucket_prefix = "bprs-athena-results-"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "athena_results" {
  bucket                  = aws_s3_bucket.athena_results.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "athena_results" {
  bucket = aws_s3_bucket.athena_results.id

  rule {
    id     = "delete-old-results"
    status = "Enabled"
    filter {}
    expiration {
      days = 14
    }
  }
}

resource "aws_athena_workgroup" "dev" {
  name = "bprs_${local.env}"

  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 1073741824 # stop a query at 1 GB (about $0.005)

    result_configuration {
      output_location = "s3://${aws_s3_bucket.athena_results.id}/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
