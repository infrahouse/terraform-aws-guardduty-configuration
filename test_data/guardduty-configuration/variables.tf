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
