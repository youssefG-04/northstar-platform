output "certificate_validation_records" {
  description = "DNS records to add at the domain's provider before applying with certificates_ready = true."
  value = distinct([for o in concat(tolist(aws_acm_certificate.regional.domain_validation_options), tolist(aws_acm_certificate.edge.domain_validation_options)) : {
    name = o.resource_record_name, type = o.resource_record_type, value = o.resource_record_value
  }])
}

output "dns_targets" {
  description = "Point each app domain (CNAME or alias) at its distribution."
  value       = { for k, d in aws_cloudfront_distribution.app : k => d.domain_name }
}

output "deploy_parameter" {
  description = "SSM parameter the deploy pipeline reads."
  value       = aws_ssm_parameter.deploy.name
}

output "ecr_repository_url" {
  value = aws_ecr_repository.backend.repository_url
}

output "secrets_to_set_by_hand" {
  description = "Secrets created empty: set their values once (docs/operations/DEPLOYMENT_RUNBOOK.md)."
  value       = [for k in ["field_keys", "field_index_key", "smtp_user", "smtp_password", "sentry_dsn"] : aws_secretsmanager_secret.app[k].name]
}

output "db_bootstrap_task" {
  value = aws_ecs_task_definition.db_bootstrap.family
}

output "alarm_topic_arn" {
  value = aws_sns_topic.alarms.arn
}
