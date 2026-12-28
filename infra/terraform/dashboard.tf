# Read-only access for the public dashboard, which runs outside AWS (design.md §7.2).
# Its access key is created by hand, so that it never ends up in the Terraform state.
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  dashboard_table   = "fct_bank_quarter_metrics"
  dashboard_results = "${aws_s3_bucket.athena_results.arn}/dashboard"
  glue_arn          = "arn:aws:glue:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}"
}

# Own workgroup: a much lower limit than ours, and its own folder for results.
resource "aws_athena_workgroup" "dashboard" {
  name = "bprs_${local.env}_dashboard"

  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 10485760 # stop a query at 10 MB, the lowest AWS allows

    result_configuration {
      output_location = "s3://${aws_s3_bucket.athena_results.id}/dashboard/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

resource "aws_iam_user" "dashboard" {
  name          = "bprs-${local.env}-dashboard"
  force_destroy = true # allow deleting the user together with its key
}

data "aws_iam_policy_document" "dashboard" {
  statement {
    sid       = "RunQueriesInOwnWorkgroup"
    actions   = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults"]
    resources = [aws_athena_workgroup.dashboard.arn]
  }

  statement {
    sid     = "ReadTableDescription"
    actions = ["glue:GetDatabase", "glue:GetTable"]
    resources = [
      "${local.glue_arn}:catalog",
      "${local.glue_arn}:database/${aws_glue_catalog_database.gold.name}",
      "${local.glue_arn}:table/${aws_glue_catalog_database.gold.name}/${local.dashboard_table}",
    ]
  }

  statement {
    sid       = "ReadTableFiles"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/${local.env}/gold/${aws_glue_catalog_database.gold.name}/${local.dashboard_table}/*"]
  }

  statement {
    sid       = "SaveAndReadOwnResults"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.dashboard_results}/*"]
  }

  statement {
    sid       = "FindResultsBucket"
    actions   = ["s3:GetBucketLocation"]
    resources = [aws_s3_bucket.athena_results.arn]
  }
}

resource "aws_iam_user_policy" "dashboard" {
  name   = "read-gold-metrics"
  user   = aws_iam_user.dashboard.name
  policy = data.aws_iam_policy_document.dashboard.json
}
