variable "region" {
  description = "The cell's AWS region. Blocked: me-central-1 for mena-1 waits on the Egyptian legal opinion (ADR-0010)."
  type        = string
}

variable "account_id" {
  description = "The AWS account this environment lives in; OpenTofu refuses to run against any other."
  type        = string
}

variable "cell" {
  type    = string
  default = "mena-1"
}

variable "staff_domain" {
  type = string
}

variable "portal_domain" {
  type = string
}

variable "certificates_ready" {
  type    = bool
  default = false
}

variable "email_from" {
  type = string
}

variable "alarm_email" {
  type    = string
  default = ""
}

variable "image_pull_principals" {
  type    = list(string)
  default = []
}
