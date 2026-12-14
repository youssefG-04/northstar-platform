# Task definitions and services. The backend processes share one image and one environment; the deploy pipeline
# registers new revisions with a new image (infra/scripts/deploy.sh), so services ignore task-definition changes
# made outside OpenTofu. A change here reaches the services at the next deployment.

locals {
  image = "${aws_ecr_repository.backend.repository_url}:${var.image_tag}"

  environment = {
    DJANGO_ALLOWED_HOSTS     = "${var.staff_domain},${var.portal_domain}"
    NS_CSRF_TRUSTED_ORIGINS  = join(",", local.origins)
    NS_FRONTEND_URL          = local.origins[0]
    NS_PORTAL_URL            = local.origins[1]
    NS_DB_HOST               = "pgbouncer.${local.namespace}" # the application role, through PgBouncer
    NS_DB_PORT               = "5432"
    NS_DB_OWNER_HOST         = aws_db_instance.this.address # the owner role, straight to PostgreSQL
    NS_DB_OWNER_PORT         = "5432"
    NS_DB_NAME               = "northstar"
    NS_DB_USER               = "ns_app"
    NS_DB_OWNER_USER         = "ns_owner"
    NS_DB_TRANSACTION_POOLER = "1"
    NS_BROKER_URL            = "sqs://"
    NS_SQS_REGION            = local.region
    NS_SQS_SECURE            = "1"
    NS_QUEUE_PREFIX          = "${local.name}-"
    NS_S3_ENDPOINT_URL       = ""
    NS_S3_REGION             = local.region
    NS_S3_BUCKET             = aws_s3_bucket.this["files"].id
    NS_S3_SSE                = "aws:kms"
    NS_S3_KMS_KEY_ID         = aws_kms_key.cell.arn
    NS_CLAMAV_HOST           = "clamav.${local.namespace}"
    NS_CLAMAV_PORT           = "3310"
    NS_EMAIL_FROM            = var.email_from
    NS_SMTP_HOST             = "email-smtp.${local.region}.amazonaws.com"
    NS_SMTP_PORT             = "587"
    NS_SMTP_TLS              = "1"
    NS_CELL                  = var.cell
    NS_ENVIRONMENT           = var.environment
  }

  secret = { for k, s in aws_secretsmanager_secret.app : k => s.arn }
  secrets_common = {
    DJANGO_SECRET_KEY  = local.secret["django_secret_key"]
    NS_DB_PASSWORD     = local.secret["db_app_password"]
    NS_CACHE_URL       = local.secret["cache_url"]
    NS_FIELD_KEYS      = local.secret["field_keys"]
    NS_FIELD_INDEX_KEY = local.secret["field_index_key"]
    NS_SMTP_USER       = local.secret["smtp_user"]
    NS_SMTP_PASSWORD   = local.secret["smtp_password"]
    SENTRY_DSN         = local.secret["sentry_dsn"]
  }

  # The owner role's password only where the owner connection is used: migrations, the outbox relay (reads every
  # tenant's outbox) and the workers (the daily jobs list the organizations). The API and beat get none.
  processes = merge(
    {
      api = {
        command = ["api"], cpu = var.api.cpu, memory = var.api.memory, count = var.api.min, owner = false,
        extra   = { NS_ORG_IN_FLIGHT = tostring(var.org_in_flight), NS_ORG_WAITING = tostring(var.org_waiting) }, port = 8000
      }
      beat = {
        command = ["beat"], cpu = 256, memory = 512, count = 1, owner = false, extra = {}, port = null
      }
      relay = {
        command = ["relay"], cpu = 256, memory = 512, count = var.relay_count, owner = true, extra = {}, port = null
      }
    },
    { for k, w in var.workers : "worker-${k}" => {
      command = ["worker"], cpu = w.cpu, memory = w.memory, count = w.count, owner = true, port = null
      extra   = { NS_WORKER_QUEUES = w.queues, NS_WORKER_CONCURRENCY = tostring(w.concurrency) }
    } },
  )
}

resource "aws_ecs_task_definition" "backend" {
  for_each                 = local.processes
  family                   = "${local.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name                   = "app"
    image                  = local.image
    command                = each.value.command
    essential              = true
    readonlyRootFilesystem = false # gunicorn and celery beat write to /tmp
    user                   = "10001:10001"
    portMappings           = each.value.port == null ? [] : [{ containerPort = each.value.port, protocol = "tcp" }]
    environment = [for k, v in merge(local.environment, each.value.extra, each.value.owner ? {} : { NS_DB_OWNER_PASSWORD = "" }) :
    { name = k, value = v }]
    secrets = [for k, v in merge(local.secrets_common, each.value.owner ? { NS_DB_OWNER_PASSWORD = local.secret["db_owner_password"] } : {}) :
    { name = k, valueFrom = v }]
    healthCheck = each.key == "api" ? {
      command = ["CMD", "/app/docker/healthcheck.sh"], interval = 15, timeout = 5, retries = 3, startPeriod = 30
    } : null
    stopTimeout = each.key == "api" ? 30 : 120 # let workers finish the job in hand (acks late)
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this[each.key].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

# Migrations: a one-off task the pipeline runs before updating the services (ADR-0011: as the owner role).
resource "aws_ecs_task_definition" "migrate" {
  family                   = "${local.name}-migrate"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name        = "app"
    image       = local.image
    command     = ["migrate"]
    essential   = true
    user        = "10001:10001"
    environment = [for k, v in local.environment : { name = k, value = v }]
    secrets = [for k, v in merge(local.secrets_common, { NS_DB_OWNER_PASSWORD = local.secret["db_owner_password"] }) :
    { name = k, valueFrom = v }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this["migrate"].name, awslogs-region = local.region,
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

# Run once per environment, before the first migration: creates the owner and application roles as the local
# postgres-init script does (MULTI_TENANCY_DESIGN §3.1), with the generated passwords. Safe to run again.
resource "aws_ecs_task_definition" "db_bootstrap" {
  family                   = "${local.name}-db-bootstrap"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions = jsonencode([{
    name      = "psql"
    image     = "postgres:17.9-alpine3.23"
    essential = true
    # \gexec runs the statement each SELECT builds, so the roles are created once and their passwords kept current.
    command = ["sh", "-c", <<-EOT
      psql -v ON_ERROR_STOP=1 -v app="$APP" -v owner="$OWNER" <<'SQL'
      SELECT format('CREATE ROLE ns_owner LOGIN BYPASSRLS PASSWORD %L', :'owner') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ns_owner') \gexec
      SELECT format('CREATE ROLE ns_app LOGIN NOBYPASSRLS PASSWORD %L', :'app') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ns_app') \gexec
      SELECT format('ALTER ROLE ns_owner PASSWORD %L', :'owner') \gexec
      SELECT format('ALTER ROLE ns_app PASSWORD %L', :'app') \gexec
      GRANT ns_owner TO CURRENT_USER;
      ALTER DATABASE northstar OWNER TO ns_owner;
      ALTER SCHEMA public OWNER TO ns_owner;
      GRANT USAGE ON SCHEMA public TO ns_app;
      ALTER DEFAULT PRIVILEGES FOR ROLE ns_owner IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ns_app;
      ALTER DEFAULT PRIVILEGES FOR ROLE ns_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ns_app;
      SQL
    EOT
    ]
    environment = [
      { name = "PGHOST", value = aws_db_instance.this.address },
      { name = "PGDATABASE", value = "northstar" },
      { name = "PGUSER", value = "ns_master" },
      { name = "PGSSLMODE", value = "require" },
    ]
    secrets = [
      { name = "PGPASSWORD", valueFrom = "${aws_db_instance.this.master_user_secret[0].secret_arn}:password::" },
      { name = "APP", valueFrom = local.secret["db_app_password"] },
      { name = "OWNER", valueFrom = local.secret["db_owner_password"] },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this["db-bootstrap"].name, awslogs-region = local.region,
        awslogs-stream-prefix = "psql"
      }
    }
  }])
}

resource "aws_ecs_service" "backend" {
  for_each               = local.processes
  name                   = each.key
  cluster                = aws_ecs_cluster.this.id
  task_definition        = aws_ecs_task_definition.backend[each.key].arn
  desired_count          = each.value.count
  launch_type            = "FARGATE"
  enable_execute_command = true
  propagate_tags         = "SERVICE"
  # Exactly one beat: stop the old task before starting the new one. The others roll with no gap.
  deployment_minimum_healthy_percent = each.key == "beat" ? 0 : 100
  deployment_maximum_percent         = each.key == "beat" ? 100 : 200
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = module.network.private_subnet_ids
    security_groups  = [aws_security_group.app.id]
    assign_public_ip = false
  }
  dynamic "load_balancer" {
    for_each = each.key == "api" && var.certificates_ready ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "app"
      container_port   = 8000
    }
  }
  health_check_grace_period_seconds = each.key == "api" && var.certificates_ready ? 60 : null
  depends_on                        = [aws_lb_listener_rule.from_cloudfront]
  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }
}

resource "aws_appautoscaling_target" "api" {
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.backend["api"].name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = var.api.min
  max_capacity       = var.api.max
}

resource "aws_appautoscaling_policy" "api_cpu" {
  name               = "${local.name}-api-cpu"
  service_namespace  = aws_appautoscaling_target.api.service_namespace
  resource_id        = aws_appautoscaling_target.api.resource_id
  scalable_dimension = aws_appautoscaling_target.api.scalable_dimension
  policy_type        = "TargetTrackingScaling"
  target_tracking_scaling_policy_configuration {
    target_value       = 60
    scale_in_cooldown  = 300
    scale_out_cooldown = 60
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

# PgBouncer in transaction mode (ADR-0023), for the application role only.
resource "aws_ecs_task_definition" "pgbouncer" {
  family                   = "${local.name}-pgbouncer"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions = jsonencode([{
    name         = "pgbouncer"
    image        = "edoburu/pgbouncer:v1.26.1-p0"
    essential    = true
    portMappings = [{ containerPort = 5432, protocol = "tcp" }]
    environment = [
      { name = "DB_HOST", value = aws_db_instance.this.address },
      { name = "DB_PORT", value = "5432" },
      { name = "DB_USER", value = "ns_app" },
      { name = "AUTH_TYPE", value = "scram-sha-256" },
      { name = "POOL_MODE", value = "transaction" },
      { name = "MAX_PREPARED_STATEMENTS", value = "200" },
      { name = "DEFAULT_POOL_SIZE", value = tostring(var.pgbouncer_pool_size) },
      { name = "MAX_CLIENT_CONN", value = "1000" },
      { name = "SERVER_TLS_SSLMODE", value = "require" },
    ]
    secrets = [{ name = "DB_PASSWORD", valueFrom = local.secret["db_app_password"] }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this["pgbouncer"].name, awslogs-region = local.region,
        awslogs-stream-prefix = "pgbouncer"
      }
    }
  }])
}

# ClamAV (S0.7): the files worker sends uploads here before releasing them. Its signatures update on start and
# through freshclam, out through NAT.
resource "aws_ecs_task_definition" "clamav" {
  family                   = "${local.name}-clamav"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 4096
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions = jsonencode([{
    name         = "clamav"
    image        = "clamav/clamav:1.5.5-debian"
    essential    = true
    portMappings = [{ containerPort = 3310, protocol = "tcp" }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this["clamav"].name, awslogs-region = local.region,
        awslogs-stream-prefix = "clamav"
      }
    }
  }])
}

resource "aws_ecs_service" "support" {
  for_each = {
    pgbouncer = { definition = aws_ecs_task_definition.pgbouncer.arn, count = var.pgbouncer_count }
    clamav    = { definition = aws_ecs_task_definition.clamav.arn, count = var.clamav_count }
  }
  name            = each.key
  cluster         = aws_ecs_cluster.this.id
  task_definition = each.value.definition
  desired_count   = each.value.count
  launch_type     = "FARGATE"
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = module.network.private_subnet_ids
    security_groups  = [aws_security_group.app.id]
    assign_public_ip = false
  }
  service_registries {
    registry_arn = aws_service_discovery_service.this[each.key].arn
  }
}
