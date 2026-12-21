# The staging environment of one cell. State lives in the account's state bucket (bootstrap/); copy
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
    tags = { project = "northstar", cell = var.cell, environment = "staging", managed_by = "opentofu" }
  }
}

provider "aws" {
  alias               = "us_east_1"
  region              = "us-east-1" # CloudFront's certificates and WAF
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { project = "northstar", cell = var.cell, environment = "staging", managed_by = "opentofu" }
  }
}

module "cell" {
  source    = "../../modules/cell"
  providers = { aws = aws, aws.us_east_1 = aws.us_east_1 }

  cell                  = var.cell
  environment           = "staging"
  staff_domain          = var.staff_domain
  portal_domain         = var.portal_domain
  certificates_ready    = var.certificates_ready
  email_from            = var.email_from
  alarm_email           = var.alarm_email
  image_pull_principals = var.image_pull_principals

  # Smaller and cheaper than production; the same shape.
  single_nat_gateway       = true
  db_instance_class        = "db.t4g.small"
  db_multi_az              = false
  db_backup_retention_days = 7
  cache_nodes              = 1
  api                      = { cpu = 512, memory = 1024, min = 1, max = 2 }
  pgbouncer_count          = 1
  log_retention_days       = 30
  deletion_protection      = false
  workers = {
    default = { queues = "default,einvoice", cpu = 512, memory = 1024, count = 1, concurrency = 2 }
    notify  = { queues = "notify", cpu = 256, memory = 512, count = 1, concurrency = 2 }
    files   = { queues = "files", cpu = 256, memory = 512, count = 1, concurrency = 1 }
    ai      = { queues = "ai", cpu = 256, memory = 512, count = 1, concurrency = 2 }
  }
}
