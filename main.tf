resource "aws_guardduty_detector" "main" {
  enable = true
  # null leaves the frequency to GuardDuty, as release 0.3.0 did: the attribute is optional and computed.
  finding_publishing_frequency = var.finding_publishing_frequency
  tags                         = local.default_module_tags
}

resource "aws_guardduty_detector_feature" "enabled" {
  for_each = toset(
    [
      "S3_DATA_EVENTS",
      "EBS_MALWARE_PROTECTION",
      "RDS_LOGIN_EVENTS",
      "LAMBDA_NETWORK_LOGS",
    ]
  )
  detector_id = aws_guardduty_detector.main.id
  name        = each.key
  status      = "ENABLED"
}

# Release 0.3.0 didn't declare EKS_AUDIT_LOGS, so its detectors have what GuardDuty gives a new one
# (ENABLED). The feature is managed only when the input is set, so an upgrade plans no change.
# Destroying a detector feature changes nothing in GuardDuty, so going back to null leaves the last status.
resource "aws_guardduty_detector_feature" "eks_audit_logs" {
  count       = var.enable_eks_audit_logs == null ? 0 : 1
  detector_id = aws_guardduty_detector.main.id
  name        = "EKS_AUDIT_LOGS"
  status      = var.enable_eks_audit_logs ? "ENABLED" : "DISABLED"
}

# This block to workaround a bug
# https://github.com/hashicorp/terraform-provider-aws/issues/36400
# Provider 5 compares additional_configuration as a list, so the blocks stay in the order GuardDuty
# returns them. Provider 6.18.0 fixed it; the module still supports provider 5.

resource "aws_guardduty_detector_feature" "RUNTIME_MONITORING" {
  detector_id = aws_guardduty_detector.main.id
  name        = "RUNTIME_MONITORING"
  status      = "ENABLED"
  additional_configuration {
    name   = "EKS_ADDON_MANAGEMENT"
    status = var.enable_eks_addon_management ? "ENABLED" : "DISABLED"
  }
  additional_configuration {
    name   = "ECS_FARGATE_AGENT_MANAGEMENT"
    status = var.enable_ecs_fargate_agent_management ? "ENABLED" : "DISABLED"
  }
  additional_configuration {
    name   = "EC2_AGENT_MANAGEMENT"
    status = var.enable_ec2_agent_management ? "ENABLED" : "DISABLED"
  }

}
