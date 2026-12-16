variable "region" {
  description = <<-EOT
    The AWS Region to configure GuardDuty in, where the EKS clusters are. It must have no GuardDuty
    detector yet.
  EOT
  type        = string
}
