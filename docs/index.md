# terraform-aws-guardduty-configuration

Module that configures GuardDuty in one AWS account and Region.

It enables a GuardDuty detector with S3 data events, EBS malware protection, RDS login events, Lambda network logs
and Runtime Monitoring. Inputs turn on EKS audit logs, choose where GuardDuty manages Runtime Monitoring's agent (EC2
instances, EKS clusters, ECS Fargate tasks), and set how often new observations of a finding are sent. The module
sends no notification: GuardDuty sends its findings to AWS Security Hub CSPM when that is enabled in the same account
and Region ([Integrating with AWS Security Hub CSPM][gd-securityhub]).

## Quick start

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"
}
```

- [Configuration](configuration.md): every input, and what it sets in GuardDuty.
- [Kubernetes](kubernetes.md): EKS audit logs and GuardDuty's EKS add-on, what the add-on does to a cluster, how to
  limit it to chosen clusters, and how to tear down.

[gd-securityhub]: https://docs.aws.amazon.com/guardduty/latest/ug/securityhub-integration.html
