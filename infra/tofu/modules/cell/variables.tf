# One cell environment (ADR-0010): staging or production of a cell such as mena-1. Nothing here names a real
# account, domain or secret; the environment roots pass them in.

variable "cell" {
  description = "The cell, e.g. mena-1."
  type        = string
}

variable "environment" {
  description = "staging or production."
  type        = string
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment is staging or production."
  }
}

variable "staff_domain" {
  description = "The staff app's host name, e.g. app.example.com (blocked: domains not chosen yet)."
  type        = string
}

variable "portal_domain" {
  description = "The client portal's host name, e.g. portal.example.com."
  type        = string
}

variable "certificates_ready" {
  description = <<-EOT
    False on the first apply: the certificates are requested and their DNS validation records are output. Add the
    records at the DNS provider, then apply again with true to create the load balancer listener, CloudFront and WAF.
  EOT
  type        = bool
  default     = false
}

variable "image_tag" {
  description = "Backend image tag the task definitions start with; the deploy pipeline sets the running one."
  type        = string
  default     = "bootstrap"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "single_nat_gateway" {
  type    = bool
  default = false
}

# Database (RELIABILITY_AND_DR_PLAN: PITR, RPO <= 15 min, RTO <= 4 h)
variable "db_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 50
}

variable "db_max_allocated_storage_gb" {
  type    = number
  default = 500
}

variable "db_multi_az" {
  type    = bool
  default = true
}

variable "db_backup_retention_days" {
  description = "Point-in-time recovery window: 35 days in production (RELIABILITY_AND_DR_PLAN §3)."
  type        = number
  default     = 35
}

variable "deletion_protection" {
  description = "Protects the database, the load balancer and the buckets from deletion."
  type        = bool
  default     = true
}

# Cache
variable "cache_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "cache_nodes" {
  description = "Nodes in the Valkey replication group; 2 or more gives a replica and automatic failover."
  type        = number
  default     = 2
}

# Containers: CPU units and MiB per process; counts per service.
variable "api" {
  type    = object({ cpu = number, memory = number, min = number, max = number })
  default = { cpu = 1024, memory = 2048, min = 2, max = 6 }
}

variable "workers" {
  description = "Worker services per queue class (BACKEND_ARCHITECTURE §8). queues is Celery's -Q list."
  type        = map(object({ queues = string, cpu = number, memory = number, count = number, concurrency = number }))
  default = {
    default = { queues = "default,einvoice", cpu = 1024, memory = 2048, count = 1, concurrency = 4 }
    notify  = { queues = "notify", cpu = 512, memory = 1024, count = 1, concurrency = 4 }
    files   = { queues = "files", cpu = 512, memory = 1024, count = 1, concurrency = 2 }
    # the assistant's answers (ADR-0045): minutes each, mostly waiting on the model, so kept off the other queues
    ai = { queues = "ai", cpu = 512, memory = 1024, count = 1, concurrency = 4 }
  }
}

variable "relay_count" {
  description = "Outbox relays (safe to run several)."
  type        = number
  default     = 1
}

variable "pgbouncer_count" {
  type    = number
  default = 2
}

variable "pgbouncer_pool_size" {
  description = "Server connections per database and user, per PgBouncer task."
  type        = number
  default     = 20
}

variable "clamav_count" {
  type    = number
  default = 1
}

variable "log_retention_days" {
  type    = number
  default = 90
}

variable "alarm_email" {
  description = "Where alarms are e-mailed (the subscription must be confirmed from the e-mail). Empty: none."
  type        = string
  default     = ""
}

variable "email_from" {
  description = "Sender of the platform's e-mails, on a domain verified in SES."
  type        = string
}

variable "org_in_flight" {
  description = "Requests one organization may have served at once across the cell (ST-DOS-02, kernel/ratelimit.py, ADR-0055); measured in PT-4. 0 turns it off."
  type        = number
  default     = 4
}

variable "org_waiting" {
  description = "Requests of one organization that may wait a moment for a place when org_in_flight are being served (ADR-0055); measured in PT-1 and PT-4."
  type        = number
  default     = 8
}

variable "waf_rate_limit" {
  description = "Requests per 5 minutes from one IP address before WAF blocks it."
  type        = number
  default     = 2000
}

variable "image_pull_principals" {
  description = "Other accounts' roles that may pull the backend image (staging lets production's deploy role copy it)."
  type        = list(string)
  default     = []
}

variable "content_security_policy" {
  description = "Enforced on both apps (ST-WEB-01). The same policy as frontend/tools/security-headers.mjs, which the browser tests run under (frontend/tools/check-csp.mjs)."
  type        = string
  default     = "default-src 'self'; img-src 'self' data: blob: https://*.amazonaws.com; style-src 'self'; font-src 'self'; connect-src 'self' https://*.amazonaws.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'; require-trusted-types-for 'script'; trusted-types 'none'"
}
