output "detector_id" {
  description = "The ID of the GuardDuty detector, for aws guardduty commands."
  value       = module.guard_duty.detector_id
}

output "detector_arn" {
  description = "The ARN of the GuardDuty detector."
  value       = module.guard_duty.detector_arn
}
