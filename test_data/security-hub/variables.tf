variable "region" {
  description = "AWS region where the test turns Security Hub on"
  type        = string
}

variable "role_arn" {
  description = "Optional IAM role ARN to assume. null uses the caller's credentials."
  type        = string
  default     = null
}
