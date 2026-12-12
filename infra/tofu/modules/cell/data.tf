# PostgreSQL 17 (ADR-0005) and Valkey (ADR-0008), in the private subnets, reachable from the cell's tasks only.

resource "aws_security_group" "app" {
  name        = "${local.name}-app"
  description = "The cell's tasks"
  vpc_id      = module.network.vpc_id
}

# Out of the cell: HTTPS (AWS APIs and endpoints, the AI and e-invoicing providers, ClamAV's signature updates) and
# SES's SMTP port, through the NAT gateways. Any address, until the egress proxy (ST-SSRF-02, R2) names the hosts;
# `.trivyignore` records why. Inside the cell: everything the tasks talk to (PostgreSQL, PgBouncer, Valkey, ClamAV).
resource "aws_vpc_security_group_egress_rule" "app" {
  for_each          = { https = 443, smtp = 587 }
  security_group_id = aws_security_group.app.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = each.value
  to_port           = each.value
  description       = "Out: ${each.key}"
}

resource "aws_vpc_security_group_egress_rule" "app_in_cell" {
  security_group_id = aws_security_group.app.id
  cidr_ipv4         = var.vpc_cidr
  ip_protocol       = "tcp"
  from_port         = 0
  to_port           = 65535
  description       = "Within the cell: PostgreSQL, PgBouncer, Valkey, ClamAV"
}

# Tasks reach each other only on the ports below (PgBouncer, ClamAV).
resource "aws_vpc_security_group_ingress_rule" "app_internal" {
  for_each                     = { pgbouncer = 5432, clamav = 3310 }
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
  description                  = each.key
}

resource "aws_security_group" "db" {
  name        = "${local.name}-db"
  description = "PostgreSQL, from the cell's tasks"
  vpc_id      = module.network.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "db" {
  security_group_id            = aws_security_group.db.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "PgBouncer, migrations and the owner role"
}

resource "aws_db_subnet_group" "this" {
  name       = local.name
  subnet_ids = module.network.private_subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name   = "${local.name}-pg17"
  family = "postgres17"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  # No statement text in the logs (ADR-0012: no personal data); slow statements are found in Performance Insights.
  parameter {
    name  = "log_min_duration_statement"
    value = "-1"
  }
  parameter {
    name  = "idle_in_transaction_session_timeout"
    value = "60000"
  }
}

resource "aws_db_instance" "this" {
  identifier                            = local.name
  engine                                = "postgres"
  engine_version                        = "17"
  auto_minor_version_upgrade            = true
  instance_class                        = var.db_instance_class
  allocated_storage                     = var.db_allocated_storage_gb
  max_allocated_storage                 = var.db_max_allocated_storage_gb
  storage_type                          = "gp3"
  storage_encrypted                     = true
  kms_key_id                            = aws_kms_key.cell.arn
  db_name                               = "northstar"
  username                              = "ns_master"
  manage_master_user_password           = true # rotated by RDS in Secrets Manager; used only to create the roles
  master_user_secret_kms_key_id         = aws_kms_key.cell.arn
  multi_az                              = var.db_multi_az
  db_subnet_group_name                  = aws_db_subnet_group.this.name
  vpc_security_group_ids                = [aws_security_group.db.id]
  publicly_accessible                   = false
  parameter_group_name                  = aws_db_parameter_group.this.name
  ca_cert_identifier                    = "rds-ca-rsa2048-g1"
  backup_retention_period               = var.db_backup_retention_days
  backup_window                         = "00:00-01:00"
  maintenance_window                    = "fri:02:00-fri:03:00" # the Egyptian weekend
  copy_tags_to_snapshot                 = true
  deletion_protection                   = var.deletion_protection
  skip_final_snapshot                   = false
  final_snapshot_identifier             = "${local.name}-final"
  performance_insights_enabled          = true
  performance_insights_kms_key_id       = aws_kms_key.cell.arn
  performance_insights_retention_period = 7
  enabled_cloudwatch_logs_exports       = ["postgresql", "upgrade"]
  apply_immediately                     = false
}

resource "aws_security_group" "cache" {
  name        = "${local.name}-cache"
  description = "Valkey, from the cell's tasks"
  vpc_id      = module.network.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "cache" {
  security_group_id            = aws_security_group.cache.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
  description                  = "The cell's tasks"
}

resource "aws_elasticache_subnet_group" "this" {
  name       = local.name
  subnet_ids = module.network.private_subnet_ids
}

resource "aws_elasticache_replication_group" "cache" {
  replication_group_id       = local.name
  description                = "${var.cell} ${var.environment}: cache, rate limits, sessions' side data"
  engine                     = "valkey"
  engine_version             = "8.1"
  parameter_group_name       = "default.valkey8"
  node_type                  = var.cache_node_type
  num_cache_clusters         = var.cache_nodes
  automatic_failover_enabled = var.cache_nodes > 1
  multi_az_enabled           = var.cache_nodes > 1
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [aws_security_group.cache.id]
  at_rest_encryption_enabled = true
  kms_key_id                 = aws_kms_key.cell.arn
  transit_encryption_enabled = true
  auth_token                 = random_password.generated["cache_token"].result
  snapshot_retention_limit   = 1 # the cache is rebuilt from PostgreSQL; a day's snapshot only shortens a restart
}
