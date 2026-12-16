output "detector_id" {
  description = "The ID of the GuardDuty detector the module creates in the provider's Region."
  value       = aws_guardduty_detector.main.id
}

output "detector_arn" {
  description = "The ARN of the GuardDuty detector the module creates in the provider's Region."
  value       = aws_guardduty_detector.main.arn
}
