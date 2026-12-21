# Alarms (ADR-0012, RELIABILITY_AND_DR_PLAN): errors, latency, the database, job lag and failed jobs, and
# processes that should always run. They go to one topic; OpenTelemetry and Sentry come with the app's
# instrumentation (decision to confirm in docs/delivery/slices/S0.2.md).

resource "aws_sns_topic" "alarms" {
  name              = "${local.name}-alarms"
  kms_master_key_id = aws_kms_key.cell.arn
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

locals {
  lb = { LoadBalancer = aws_lb.api.arn_suffix }
  alarms = merge(
    {
      api-5xx = {
        namespace  = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", stat = "Sum", threshold = 20,
        dimensions = merge(local.lb, { TargetGroup = aws_lb_target_group.api.arn_suffix }), period = 300
      }
      api-latency = {
        namespace  = "AWS/ApplicationELB", metric = "TargetResponseTime", stat = "p95", threshold = 1, period = 300,
        dimensions = merge(local.lb, { TargetGroup = aws_lb_target_group.api.arn_suffix })
      }
      db-cpu = {
        namespace  = "AWS/RDS", metric = "CPUUtilization", stat = "Average", threshold = 80, period = 300,
        dimensions = { DBInstanceIdentifier = aws_db_instance.this.identifier }
      }
      db-connections = {
        namespace  = "AWS/RDS", metric = "DatabaseConnections", stat = "Maximum", threshold = 300, period = 300,
        dimensions = { DBInstanceIdentifier = aws_db_instance.this.identifier }
      }
    },
    { for q in local.queues : "job-lag-${q}" => {
      namespace = "AWS/SQS", metric = "ApproximateAgeOfOldestMessage", stat = "Maximum", threshold = 300,
      period    = 300, dimensions = { QueueName = aws_sqs_queue.this[q].name }
    } },
    { for q in local.queues : "failed-jobs-${q}" => {
      namespace = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible", stat = "Maximum", threshold = 0,
      period    = 300, dimensions = { QueueName = aws_sqs_queue.dead[q].name }
    } },
  )
}

resource "aws_cloudwatch_metric_alarm" "high" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = contains(["Sum", "Average", "Maximum", "Minimum"], each.value.stat) ? each.value.stat : null
  extended_statistic  = contains(["Sum", "Average", "Maximum", "Minimum"], each.value.stat) ? null : each.value.stat
  period              = each.value.period
  evaluation_periods  = 2
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "low_storage" {
  alarm_name          = "${local.name}-db-storage"
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.this.identifier }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 10 * 1024 * 1024 * 1024
  comparison_operator = "LessThanThreshold"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

# Processes that must always run: beat (daily jobs), the relay (events), PgBouncer and ClamAV.
resource "aws_cloudwatch_metric_alarm" "not_running" {
  for_each            = toset(["beat", "relay", "pgbouncer", "clamav"])
  alarm_name          = "${local.name}-${each.key}-not-running"
  namespace           = "ECS/ContainerInsights"
  metric_name         = "RunningTaskCount"
  dimensions          = { ClusterName = aws_ecs_cluster.this.name, ServiceName = each.key }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 5
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

# A job that gave up: every retry failed (backend/kernel/failures.py). Celery acknowledges such a job, so the
# dead-letter queues above never see it; the worker logs "job gave up" and keeps it for `manage.py failed_jobs`.
resource "aws_cloudwatch_log_metric_filter" "job_gave_up" {
  for_each       = { for k, _ in var.workers : k => aws_cloudwatch_log_group.this["worker-${k}"].name }
  name           = "${local.name}-job-gave-up-${each.key}"
  log_group_name = each.value
  pattern        = "\"job gave up\""
  metric_transformation {
    name          = "JobsGaveUp"
    namespace     = "Northstar/${local.name}"
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "job_gave_up" {
  alarm_name          = "${local.name}-job-gave-up"
  namespace           = "Northstar/${local.name}"
  metric_name         = "JobsGaveUp"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.job_gave_up]
}
