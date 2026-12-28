terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Terraform's list of what it built. It is kept in the data bucket, where every change
  # leaves an old version behind, so it survives a lost laptop.
  backend "s3" {
    bucket       = "bprs-data-2751f97e2802ea608019a1e1f2"
    key          = "terraform/dev.tfstate"
    region       = "eu-north-1"
    profile      = "bprs"
    encrypt      = true
    use_lockfile = true # two people cannot change AWS at the same time
  }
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
