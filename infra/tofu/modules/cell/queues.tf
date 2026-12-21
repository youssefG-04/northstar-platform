# Celery's queues over SQS (ADR-0007), each with a dead-letter queue. Names carry the prefix the app is given
# (NS_QUEUE_PREFIX), so "default" is ns-staging-default.
locals {
  queues = toset(["default", "notify", "files", "einvoice", "ai"])
}

resource "aws_sqs_queue" "dead" {
  for_each                  = local.queues
  name                      = "${local.name}-${each.key}-dead"
  kms_master_key_id         = aws_kms_key.cell.arn
  message_retention_seconds = 1209600 # 14 days to look into a failed job
}

resource "aws_sqs_queue" "this" {
  for_each                   = local.queues
  name                       = "${local.name}-${each.key}"
  kms_master_key_id          = aws_kms_key.cell.arn
  visibility_timeout_seconds = 900 # matches CELERY_BROKER_TRANSPORT_OPTIONS
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 10
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead[each.key].arn
    maxReceiveCount     = 5
  })
}
