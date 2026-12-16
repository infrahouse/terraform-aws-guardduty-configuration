# terraform-aws-guardduty-configuration

Module that configures GuardDuty and email notifications, in one AWS account and Region.

It enables a GuardDuty detector with S3 data events, EBS malware protection, RDS login events, Lambda network logs
and Runtime Monitoring, and sends GuardDuty's findings by email through EventBridge and SNS. Inputs turn on EKS audit
logs, choose where GuardDuty manages Runtime Monitoring's agent (EC2 instances, EKS clusters, ECS Fargate tasks), and
set how often updates of a finding are sent.

## Quick start

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  notifications_email = "dev@infrahouse.com"
}
```

- [Configuration](configuration.md): every input, and what it sets in GuardDuty.
- [Kubernetes](kubernetes.md): EKS audit logs and GuardDuty's EKS add-on, what the add-on does to a cluster, how to
  limit it to chosen clusters, and how to tear down.
