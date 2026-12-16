module "guard_duty" {
  source              = "./../../"
  notifications_email = var.notifications_email

  enable_eks_audit_logs               = var.enable_eks_audit_logs
  enable_eks_addon_management         = var.enable_eks_addon_management
  enable_ec2_agent_management         = var.enable_ec2_agent_management
  enable_ecs_fargate_agent_management = var.enable_ecs_fargate_agent_management
  finding_publishing_frequency        = var.finding_publishing_frequency
}
