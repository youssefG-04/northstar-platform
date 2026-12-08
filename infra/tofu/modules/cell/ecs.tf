# The container runtime (ADR-0010): ECS on Fargate in the private subnets, one image for the backend processes,
# PgBouncer (ADR-0023) and ClamAV (S0.7) as their own services, found through private DNS.

resource "aws_ecr_repository" "backend" {
  name                 = "northstar/backend"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.cell.arn
  }
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy = jsonencode({ rules = [{
    rulePriority = 1, description = "Keep the last 100 builds (rollbacks)",
    selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 100 },
    action       = { type = "expire" }
  }] })
}

data "aws_iam_policy_document" "ecr_pull" {
  count = length(var.image_pull_principals) > 0 ? 1 : 0
  statement {
    sid     = "CopyToOtherEnvironments"
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    principals {
      type        = "AWS"
      identifiers = var.image_pull_principals
    }
  }
}

resource "aws_ecr_repository_policy" "backend" {
  count      = length(var.image_pull_principals) > 0 ? 1 : 0
  repository = aws_ecr_repository.backend.name
  policy     = data.aws_iam_policy_document.ecr_pull[0].json
}

resource "aws_ecs_cluster" "this" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "enhanced"
  }
  configuration {
    execute_command_configuration {
      kms_key_id = aws_kms_key.cell.arn
      logging    = "OVERRIDE"
      log_configuration {
        cloud_watch_encryption_enabled = true
        cloud_watch_log_group_name     = aws_cloudwatch_log_group.this["exec"].name
      }
    }
  }
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE"]
  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

resource "aws_cloudwatch_log_group" "this" {
  for_each = toset(concat(
    ["api", "beat", "relay", "migrate", "pgbouncer", "clamav", "db-bootstrap", "exec"],
    [for k, _ in var.workers : "worker-${k}"],
  ))
  name              = "/${local.name}/${each.key}"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.cell.arn
}

resource "aws_service_discovery_private_dns_namespace" "this" {
  name = local.namespace
  vpc  = module.network.vpc_id
}

resource "aws_service_discovery_service" "this" {
  for_each = toset(["pgbouncer", "clamav"])
  name     = each.key
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.this.id
    routing_policy = "MULTIVALUE"
    dns_records {
      type = "A"
      ttl  = 10
    }
  }
  health_check_custom_config {}
}

# Roles: the execution role pulls images, writes logs and reads the secrets; the task role is what the app may do.
data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "execution" {
  statement {
    sid       = "Secrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = concat([for s in aws_secretsmanager_secret.app : s.arn], [aws_db_instance.this.master_user_secret[0].secret_arn])
  }
  statement {
    sid       = "CellKey"
    actions   = ["kms:Decrypt"]
    resources = [aws_kms_key.cell.arn]
  }
}

resource "aws_iam_role_policy" "execution" {
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution.json
}

resource "aws_iam_role" "task" {
  name               = "${local.name}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    sid       = "Files"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:GetObjectTagging", "s3:PutObjectTagging"]
    resources = ["${aws_s3_bucket.this["files"].arn}/*"]
  }
  statement {
    sid       = "FilesList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.this["files"].arn]
  }
  statement {
    sid       = "TenantExports" # write-once: the app can add exports, not remove them
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.this["backups"].arn}/exports/*"]
  }
  statement {
    sid = "Queues"
    actions = [
      "sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility",
      "sqs:GetQueueUrl", "sqs:GetQueueAttributes", "sqs:CreateQueue", "sqs:PurgeQueue",
    ]
    resources = ["arn:${data.aws_partition.current.partition}:sqs:${local.region}:${local.account_id}:${local.name}-*"]
  }
  statement {
    sid       = "ListQueues"
    actions   = ["sqs:ListQueues"]
    resources = ["*"]
  }
  statement {
    sid       = "CellKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey", "kms:Encrypt"]
    resources = [aws_kms_key.cell.arn]
  }
  statement {
    sid       = "EcsExec" # operators' shell into a task (runbook), logged and encrypted
    actions   = ["ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel"]
    resources = ["*"]
  }
  statement {
    sid       = "ExecLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["${aws_cloudwatch_log_group.this["exec"].arn}:*"]
  }
}

resource "aws_iam_role_policy" "task" {
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

# What the deploy pipeline needs to know about the cell (infra/scripts/deploy.sh). Not secret.
resource "aws_ssm_parameter" "deploy" {
  name = "/${local.name}/deploy"
  type = "String"
  value = jsonencode({
    cluster        = aws_ecs_cluster.this.name
    subnets        = module.network.private_subnet_ids
    security_group = aws_security_group.app.id
    repository     = aws_ecr_repository.backend.repository_url
    migrate_family = aws_ecs_task_definition.migrate.family
    services       = [for k, s in aws_ecs_service.backend : s.name]
    static_buckets = { for k in ["staff", "portal"] : k => aws_s3_bucket.this[k].id }
    distributions  = var.certificates_ready ? { for k, d in aws_cloudfront_distribution.app : k => d.id } : {}
  })
}
