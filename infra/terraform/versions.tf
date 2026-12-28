terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # State is a local file for now (ignored by git). It moves to S3 before CI/CD
  # needs to share it (design.md, Phase 5).
}

provider "aws" {
  region  = "eu-north-1"
  profile = "bprs"

  default_tags {
    tags = {
      Project   = "bprs-data-platform"
      ManagedBy = "terraform"
    }
  }
}
