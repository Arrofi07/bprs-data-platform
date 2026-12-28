# Lets our GitHub Actions jobs use AWS without a stored key (design.md §7.2).
#
# GitHub gives every job a signed note saying which repository and branch it belongs to.
# AWS checks the note and hands out access that ends by itself.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # The numbers are GitHub's fixed ids of the owner and the repository. If the repository is
  # ever deleted, nobody can get this access by creating one with the same name.
  github_main = "repo:Arrofi07@85993222/bprs-data-platform@1514580393:ref:refs/heads/main"
}

# Who may use the role: only jobs on the main branch of our repository.
data "aws_iam_policy_document" "github_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.github_main]
    }
  }
}

resource "aws_iam_role" "github" {
  name                 = "bprs-${local.env}-github"
  description          = "GitHub Actions: build gold with dbt and check what is due"
  assume_role_policy   = data.aws_iam_policy_document.github_trust.json
  max_session_duration = 3600
}

# dbt builds and tests here first, so that a bad change never reaches the dashboard.
resource "aws_glue_catalog_database" "gold_test" {
  name = "bprs_test_gold"
}

# What the role may do. It cannot change bronze, silver or the state of a bank-quarter.
data "aws_iam_policy_document" "github" {
  statement {
    sid = "RunQueries"
    actions = [
      "athena:StartQueryExecution", "athena:StopQueryExecution", "athena:GetQueryExecution",
      "athena:GetQueryResults", "athena:GetWorkGroup",
    ]
    resources = [aws_athena_workgroup.dev.arn]
  }

  statement {
    sid       = "ReadTableDescriptions"
    actions   = ["glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables", "glue:GetPartitions"]
    resources = ["${local.glue_arn}:catalog", "${local.glue_arn}:database/*", "${local.glue_arn}:table/*"]
  }

  statement {
    sid = "ChangeGoldTables"
    actions = [
      "glue:CreateTable", "glue:UpdateTable", "glue:DeleteTable",
      "glue:GetTableVersions", "glue:DeleteTableVersion", # dbt clears old view versions
    ]
    resources = concat(["${local.glue_arn}:catalog"], flatten([
      for database in [aws_glue_catalog_database.gold.name, aws_glue_catalog_database.gold_test.name] :
      ["${local.glue_arn}:database/${database}", "${local.glue_arn}:table/${database}/*"]
    ]))
  }

  statement {
    sid       = "ReadSilver"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/${local.env}/silver/*"]
  }

  statement {
    sid       = "WriteGoldAndQueryResults"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.data.arn}/${local.env}/gold/*", "${aws_s3_bucket.athena_results.arn}/*"]
  }

  statement {
    sid       = "ListSilverAndGold"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.data.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.env}/silver/*", "${local.env}/gold/*"]
    }
  }

  statement {
    sid       = "FindBuckets"
    actions   = ["s3:GetBucketLocation"]
    resources = [aws_s3_bucket.data.arn, aws_s3_bucket.athena_results.arn]
  }

  statement {
    sid       = "ListQueryResults"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.athena_results.arn]
  }

  statement {
    sid       = "ReadState"
    actions   = ["dynamodb:GetItem", "dynamodb:Query"]
    resources = [aws_dynamodb_table.ingestion_state.arn]
  }

  statement {
    sid       = "UpdateOnlyThePipelineNotes"
    actions   = ["dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.ingestion_state.arn]
    condition {
      test     = "ForAllValues:StringEquals"
      variable = "dynamodb:LeadingKeys"
      values   = ["_pipeline"]
    }
  }

  statement {
    sid       = "SendSignOfLife"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"] # AWS allows no narrower choice here, only the condition below
    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = ["BPRS"]
    }
  }
}

resource "aws_iam_role_policy" "github" {
  name   = "build-gold"
  role   = aws_iam_role.github.name
  policy = data.aws_iam_policy_document.github.json
}

output "github_role" {
  description = "Role for the GitHub Actions jobs"
  value       = aws_iam_role.github.arn
}
