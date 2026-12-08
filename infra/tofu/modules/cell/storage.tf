# Buckets (ADR-0009, RELIABILITY_AND_DR_PLAN §3): files, the two apps, tenant exports (write-once) and the load
# balancer's logs. All private, TLS only.

resource "aws_s3_bucket" "this" {
  for_each      = toset(["files", "staff", "portal", "backups", "lb-logs"])
  bucket        = "${local.name}-${each.key}-${local.account_id}"
  force_destroy = !var.deletion_protection && each.key != "backups"
  # Exports are kept unchangeable for their retention (Object Lock), which must be on from the start.
  object_lock_enabled = each.key == "backups"
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = { for k, v in aws_s3_bucket.this : k => v if k != "lb-logs" }
  bucket   = each.value.id
  versioning_configuration {
    status = "Enabled"
  }
}

# The load balancer can only write its logs with S3-managed keys; everything else uses the cell key.
resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = each.key == "lb-logs" ? "AES256" : "aws:kms"
      kms_master_key_id = each.key == "lb-logs" ? null : aws_kms_key.cell.arn
    }
    bucket_key_enabled = each.key != "lb-logs"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    id     = "tidy"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
    dynamic "noncurrent_version_expiration" {
      for_each = each.key == "lb-logs" ? [] : [1]
      content {
        noncurrent_days = 30
      }
    }
    dynamic "expiration" {
      for_each = each.key == "lb-logs" ? [1] : []
      content {
        days = var.log_retention_days
      }
    }
  }
  # Old app builds are kept 90 days so a rollback can bring them back (infra/scripts/deploy.sh).
  dynamic "rule" {
    for_each = contains(["staff", "portal"], each.key) ? [1] : []
    content {
      id     = "old-releases"
      status = "Enabled"
      filter {
        prefix = "releases/"
      }
      expiration {
        days = 90
      }
    }
  }
}

resource "aws_s3_bucket_object_lock_configuration" "backups" {
  bucket = aws_s3_bucket.this["backups"].id
  rule {
    default_retention {
      mode = "GOVERNANCE" # removing a copy early needs a separate, audited permission (two people, §4)
      days = 28           # four weekly exports
    }
  }
}

# Uploads go from the browser straight to S3 with a signed POST (S0.7), so the apps' origins may post there.
resource "aws_s3_bucket_cors_configuration" "files" {
  bucket = aws_s3_bucket.this["files"].id
  cors_rule {
    allowed_methods = ["POST", "GET", "HEAD"]
    allowed_origins = local.origins
    allowed_headers = ["*"]
    max_age_seconds = 3000
  }
}

# Every bucket refuses plain HTTP.
data "aws_iam_policy_document" "tls_only" {
  for_each = aws_s3_bucket.this
  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"]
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

# The load-balancer log bucket has its own policy: the load balancer needs it before it is created, and the
# app buckets' policies need CloudFront, which needs the load balancer.
data "aws_iam_policy_document" "lb_logs" {
  source_policy_documents = [data.aws_iam_policy_document.tls_only["lb-logs"].json]
  statement {
    sid       = "LoadBalancerLogs"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this["lb-logs"].arn}/alb/AWSLogs/${local.account_id}/*"]
    principals {
      type        = "Service"
      identifiers = ["logdelivery.elasticloadbalancing.amazonaws.com"]
    }
  }
}

resource "aws_s3_bucket_policy" "lb_logs" {
  bucket     = aws_s3_bucket.this["lb-logs"].id
  policy     = data.aws_iam_policy_document.lb_logs.json
  depends_on = [aws_s3_bucket_public_access_block.this]
}

data "aws_iam_policy_document" "bucket" {
  for_each                = { for k, b in aws_s3_bucket.this : k => b if k != "lb-logs" }
  source_policy_documents = [data.aws_iam_policy_document.tls_only[each.key].json]
  dynamic "statement" {
    for_each = contains(["staff", "portal"], each.key) && var.certificates_ready ? [1] : []
    content {
      sid       = "CloudFrontReads"
      actions   = ["s3:GetObject"]
      resources = ["${each.value.arn}/live/*"]
      principals {
        type        = "Service"
        identifiers = ["cloudfront.amazonaws.com"]
      }
      condition {
        test     = "StringEquals"
        variable = "AWS:SourceArn"
        values   = [aws_cloudfront_distribution.app[each.key].arn]
      }
    }
  }
}

resource "aws_s3_bucket_policy" "this" {
  for_each   = data.aws_iam_policy_document.bucket
  bucket     = aws_s3_bucket.this[each.key].id
  policy     = each.value.json
  depends_on = [aws_s3_bucket_public_access_block.this]
}
