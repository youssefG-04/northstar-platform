variable "name" {
  description = "Prefix for resource names, e.g. ns-staging."
  type        = string
}

variable "cidr" {
  description = "The VPC's address range."
  type        = string
  default     = "10.40.0.0/16"
}

variable "az_count" {
  description = "Availability zones to spread across (ADR-0010: three)."
  type        = number
  default     = 3
}

variable "single_nat_gateway" {
  description = "One NAT gateway for the VPC (cheaper, for staging) instead of one per zone."
  type        = bool
  default     = false
}

variable "kms_key_arn" {
  description = "The cell key, for the flow logs."
  type        = string
}

variable "flow_log_retention_days" {
  type    = number
  default = 90
}
