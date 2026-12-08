terraform {
  required_version = ">= 1.13.0"
  required_providers {
    aws = {
      source                = "hashicorp/aws"
      version               = "6.75.0"
      configuration_aliases = [aws.us_east_1] # CloudFront certificates and the CloudFront WAF live in us-east-1
    }
    random = { source = "hashicorp/random", version = "3.9.1" }
  }
}
