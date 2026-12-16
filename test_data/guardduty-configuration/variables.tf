variable "environment" {
  default = "development"
}
variable "region" {}
variable "role_arn" {
  default = null
}
variable "notifications_email" {
  description = "Where the findings topic sends email. Set TF_VAR_notifications_email to receive the test's mail."
  type        = string
  default     = "dev@infrahouse.com"
}

# The module's inputs the test sets. null leaves one unset, so the module's default applies.
variable "enable_eks_audit_logs" {
  description = "Passed to the module's enable_eks_audit_logs."
  type        = bool
  default     = null
}
variable "enable_eks_addon_management" {
  description = "Passed to the module's enable_eks_addon_management."
  type        = bool
  default     = null
}
variable "enable_ec2_agent_management" {
  description = "Passed to the module's enable_ec2_agent_management."
  type        = bool
  default     = null
}
variable "enable_ecs_fargate_agent_management" {
  description = "Passed to the module's enable_ecs_fargate_agent_management."
  type        = bool
  default     = null
}
variable "finding_publishing_frequency" {
  description = "Passed to the module's finding_publishing_frequency."
  type        = string
  default     = null
}
