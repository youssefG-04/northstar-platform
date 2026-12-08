# Run once per AWS account (non-production and production), by an administrator, with local state:
# the bucket that holds OpenTofu's state for the account, its key, and the role GitHub Actions assumes to deploy.
# Afterwards the environment roots use the bucket (envs/*/backend.hcl).
terraform {
  required_version = ">= 1.13.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "6.75.0" }
  }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { project = "northstar", managed_by = "opentofu", part = "bootstrap" }
  }
}

variable "region" {
  type = string
}

variable "account_id" {
  type = string
}

variable "environment" {
  description = "The environment this account deploys: staging or production."
  type        = string
}

variable "github_repository" {
  description = "owner/name of the repository whose workflows may deploy here."
  type        = string
}

variable "pull_from_repositories" {
  description = "ECR repository ARNs this role may pull from: for production, the staging repository its images are copied from."
  type        = list(string)
  default     = []
}

data "aws_partition" "current" {}

locals {
  name = "ns-${var.environment}"
  arn  = "arn:${data.aws_partition.current.partition}"
}

resource "aws_kms_key" "state" {
  description         = "OpenTofu state"
  enable_key_rotation = true
}

resource "aws_s3_bucket" "state" {
  bucket = "ns-tfstate-${var.account_id}"
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.state.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "state" {
  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = data.aws_iam_policy_document.state.json
}

# GitHub Actions signs in with OpenID Connect: no stored AWS keys (ADR-0042).
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "deploy_trust" {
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
    # Only jobs that run in this GitHub environment (production needs a reviewer's approval there).
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repository}:environment:${var.environment}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name                 = "${local.name}-deploy"
  assume_role_policy   = data.aws_iam_policy_document.deploy_trust.json
  max_session_duration = 3600
}

# What infra/scripts/deploy.sh does, and nothing else: push images, run the migration task, roll the services,
# publish the apps. Infrastructure changes are applied by an operator with OpenTofu, not by the pipeline.
data "aws_iam_policy_document" "deploy" {
  statement {
    sid       = "Registry"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "PushImages"
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:DescribeImages",
      "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart",
    ]
    resources = ["${local.arn}:ecr:${var.region}:${var.account_id}:repository/northstar/*"]
  }
  dynamic "statement" {
    for_each = length(var.pull_from_repositories) > 0 ? [1] : []
    content {
      sid       = "PullPromotedImages" # the staging repository also has to allow this role (image_pull_principals)
      actions   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
      resources = var.pull_from_repositories
    }
  }
  statement {
    sid       = "ReadDeploySettings"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.arn}:ssm:${var.region}:${var.account_id}:parameter/${local.name}/deploy"]
  }
  statement {
    sid = "Ecs"
    actions = [
      "ecs:DescribeTaskDefinition", "ecs:RegisterTaskDefinition", "ecs:DescribeServices", "ecs:UpdateService",
      "ecs:RunTask", "ecs:DescribeTasks", "ecs:ListTasks", "ecs:TagResource",
    ]
    resources = ["*"] # task-definition registration cannot be scoped by name
  }
  statement {
    sid       = "PassTaskRoles"
    actions   = ["iam:PassRole"]
    resources = ["${local.arn}:iam::${var.account_id}:role/${local.name}-ecs-*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }
  statement {
    sid       = "StaticApps"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = ["${local.arn}:s3:::${local.name}-staff-*", "${local.arn}:s3:::${local.name}-staff-*/*", "${local.arn}:s3:::${local.name}-portal-*", "${local.arn}:s3:::${local.name}-portal-*/*"]
  }
  statement {
    sid       = "StaticAppsKey" # the app buckets are encrypted with the cell key
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = ["*"]
    condition {
      test     = "ForAnyValue:StringLike"
      variable = "kms:ResourceAliases"
      values   = ["alias/${local.name}"]
    }
  }
  statement {
    sid       = "Invalidate"
    actions   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "deploy" {
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}

output "state_bucket" {
  value = aws_s3_bucket.state.id
}

output "state_key_arn" {
  value = aws_kms_key.state.arn
}

output "deploy_role_arn" {
  description = "Set as the AWS_DEPLOY_ROLE_ARN variable of the matching GitHub environment."
  value       = aws_iam_role.deploy.arn
}
