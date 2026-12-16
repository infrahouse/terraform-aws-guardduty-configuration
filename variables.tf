variable "enable_ec2_agent_management" {
  description = <<-EOT
    Whether GuardDuty installs and updates the Runtime Monitoring security agent on the account's
    SSM-managed EC2 instances (RUNTIME_MONITORING's EC2_AGENT_MANAGEMENT).
    Instances tagged GuardDutyManaged:false are left out; with false, only instances tagged
    GuardDutyManaged:true get the agent.
  EOT
  type        = bool
  default     = true
  nullable    = false
}

variable "enable_ecs_fargate_agent_management" {
  description = <<-EOT
    Whether GuardDuty adds the Runtime Monitoring security agent, as a sidecar container, to new
    Fargate tasks of the account's ECS clusters (RUNTIME_MONITORING's ECS_FARGATE_AGENT_MANAGEMENT).
    Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged
    GuardDutyManaged:true get the agent.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_eks_addon_management" {
  description = <<-EOT
    Whether GuardDuty installs and updates its security agent, the EKS add-on aws-guardduty-agent,
    on every EKS cluster of the account (RUNTIME_MONITORING's EKS_ADDON_MANAGEMENT).
    Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged
    GuardDutyManaged:true get the add-on. Tag the clusters to leave out before turning it on.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_eks_audit_logs" {
  description = <<-EOT
    Whether GuardDuty monitors the EKS audit logs of the account's clusters (the EKS_AUDIT_LOGS
    feature, EKS Protection).
    null, the default, leaves the feature as GuardDuty sets it: GuardDuty enables it on a new
    detector. true or false sets it. Setting null again after true or false leaves the last status
    in place.
  EOT
  type        = bool
  default     = null
}

variable "finding_publishing_frequency" {
  description = <<-EOT
    How often GuardDuty sends updates of an existing finding to EventBridge, and so to the
    notifications: FIFTEEN_MINUTES, ONE_HOUR or SIX_HOURS. New findings are sent in near real time
    whatever this is.
    null, the default, leaves it as GuardDuty sets it: SIX_HOURS on a new detector.
  EOT
  type        = string
  default     = null

  validation {
    condition = (
      var.finding_publishing_frequency == null
      ? true
      : contains(["FIFTEEN_MINUTES", "ONE_HOUR", "SIX_HOURS"], var.finding_publishing_frequency)
    )
    error_message = <<-EOT
      finding_publishing_frequency must be one of FIFTEEN_MINUTES, ONE_HOUR or SIX_HOURS, or null to
      leave it as GuardDuty sets it. Got: ${jsonencode(var.finding_publishing_frequency)}.
    EOT
  }
}

variable "notifications_email" {
  description = "Email to send GuardDuty finding notifications"
}

variable "tags" {
  description = "Tags to apply to resources created by the module."
  type        = map(string)
  default     = {}
}
