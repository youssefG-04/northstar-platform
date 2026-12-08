# The production environment of one cell. State lives in the account's state bucket (bootstrap/); copy
# backend.hcl.example to backend.hcl and run: tofu init -backend-config=backend.hcl
terraform {
  required_version = ">= 1.13.0"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "6.75.0" }
    random = { source = "hashicorp/random", version = "3.9.1" }
  }
  backend "s3" {}
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { project = "northstar", cell = var.cell, environment = "production", managed_by = "opentofu" }
  }
}

provider "aws" {
  alias               = "us_east_1"
  region              = "us-east-1" # CloudFront's certificates and WAF
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { project = "northstar", cell = var.cell, environment = "production", managed_by = "opentofu" }
  }
}

module "cell" {
  source    = "../../modules/cell"
  providers = { aws = aws, aws.us_east_1 = aws.us_east_1 }

  cell                  = var.cell
  environment           = "production"
  staff_domain          = var.staff_domain
  portal_domain         = var.portal_domain
  certificates_ready    = var.certificates_ready
  email_from            = var.email_from
  alarm_email           = var.alarm_email
  image_pull_principals = var.image_pull_principals

  # Production uses the module's defaults: Multi-AZ database with 35 days of point-in-time recovery, a Valkey
  # replica, a NAT gateway per zone, two or more API tasks, deletion protection on.
}
