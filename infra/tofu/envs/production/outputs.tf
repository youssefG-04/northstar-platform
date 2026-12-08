output "cell" {
  value = {
    certificate_validation_records = module.cell.certificate_validation_records
    dns_targets                    = module.cell.dns_targets
    deploy_parameter               = module.cell.deploy_parameter
    ecr_repository_url             = module.cell.ecr_repository_url
    secrets_to_set_by_hand         = module.cell.secrets_to_set_by_hand
    db_bootstrap_task              = module.cell.db_bootstrap_task
  }
}
