# Remembers for every bank-quarter whether it is loaded, missing or failed.
resource "aws_dynamodb_table" "ingestion_state" {
  name                        = "bprs_${local.env}_ingestion_state"
  billing_mode                = "PAY_PER_REQUEST" # pay per use, nothing when idle
  hash_key                    = "bank_code"
  range_key                   = "period"
  deletion_protection_enabled = true

  attribute {
    name = "bank_code"
    type = "S"
  }
  attribute {
    name = "period"
    type = "S"
  }
}
