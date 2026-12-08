# Secrets (SECURITY_ARCHITECTURE §6): in Secrets Manager, encrypted with the cell key, passed to the tasks as
# environment variables by ECS. Never in the repository, the images or the pipeline.
#
# Generated here (their values are in the state, which is encrypted and private to the account): the Django key,
# the two database role passwords, the cache token and the CloudFront-to-balancer header. Set by hand after the
# first apply (docs/operations/DEPLOYMENT_RUNBOOK.md): the field-encryption keys, the SES SMTP login, Sentry's DSN.

resource "random_password" "generated" {
  for_each = toset(["django_secret_key", "db_app_password", "db_owner_password", "cache_token", "origin_header"])
  length   = 50
  special  = false # safe inside URLs, connection strings and HTTP headers
}

resource "aws_secretsmanager_secret" "app" {
  for_each = toset([
    "django_secret_key", "db_app_password", "db_owner_password", "cache_url",
    "field_keys", "field_index_key", "smtp_user", "smtp_password", "sentry_dsn",
  ])
  name                    = "${local.name}/${each.key}"
  kms_key_id              = aws_kms_key.cell.arn
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "generated" {
  for_each      = toset(["django_secret_key", "db_app_password", "db_owner_password"])
  secret_id     = aws_secretsmanager_secret.app[each.key].id
  secret_string = random_password.generated[each.key].result
}

resource "aws_secretsmanager_secret_version" "cache_url" {
  secret_id     = aws_secretsmanager_secret.app["cache_url"].id
  secret_string = "rediss://:${random_password.generated["cache_token"].result}@${aws_elasticache_replication_group.cache.primary_endpoint_address}:6379/0"
}
