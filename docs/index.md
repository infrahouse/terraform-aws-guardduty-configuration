# terraform-aws-guardduty-configuration

A Terraform module that configures Amazon GuardDuty in one AWS account and Region.

It creates a GuardDuty detector in the provider's Region, and turns on S3 data events, EBS malware protection, RDS
login events, Lambda network logs and Runtime Monitoring. Inputs turn on EKS audit logs, choose where GuardDuty manages
Runtime Monitoring's agent (EC2 instances, EKS clusters, ECS Fargate tasks), and set how often new observations of a
finding are sent. The module sends no notification: GuardDuty sends its findings to Amazon EventBridge, and to AWS
Security Hub when that is enabled in the same account and Region ([Architecture](architecture.md#where-findings-go)).

![Diagram of what the module configures. Your Terraform calls the module in one AWS account and Region. The module
creates one GuardDuty detector. CloudTrail management events, VPC Flow Logs and DNS query logs are part of every
detector. The module turns on S3 data events, EBS malware protection, RDS login events and Lambda network logs.
enable_eks_audit_logs sets EKS audit logs. Runtime Monitoring is always on, and three inputs choose whether GuardDuty
manages its agent on EC2 instances, EKS clusters and ECS Fargate tasks. Findings go to GuardDuty, EventBridge and
Security Hub.](assets/architecture.svg)

## Features

- A GuardDuty detector in the provider's Region, with your `tags` and the tags `created_by_module` and
  `module_version`.
- S3 data events, EBS malware protection, RDS login events and Lambda network logs, always on.
- Runtime Monitoring, always on. GuardDuty installs and updates its security agent on EC2 instances (on by default),
  on EKS clusters as an EKS add-on and on ECS Fargate tasks as a sidecar container (both off by default). A resource
  tagged `GuardDutyManaged = false` is left out.
- EKS audit logs (EKS Protection), if you set `enable_eks_audit_logs`.
- How often GuardDuty sends updates of a finding to EventBridge and Security Hub, if you set
  `finding_publishing_frequency`.
- The outputs `detector_id` and `detector_arn`.
- With Runtime Monitoring's agent on an EKS cluster, GuardDuty's finding from a pod names the pod, its container and
  its process. A test proves it on every pull request, and a script checks it in your own account
  ([Kubernetes](kubernetes.md#what-the-runtime-finding-names)).

## Quick start

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"
}
```

In the provider's Region, which must have no GuardDuty detector yet, an apply creates 6 resources: the detector, its
four always-on features and Runtime Monitoring. GuardDuty then installs and updates its agent on the account's
SSM-managed EC2 instances. It also creates a VPC endpoint and a security group for the agent, and deletes them only
after Runtime Monitoring is disabled: until then they keep the VPC's subnets from being destroyed, unless
hashicorp/aws 6.43.0 or later destroys the VPC ([Using IaC with automated agents][gd-iac]).
[Teardown](kubernetes.md#teardown) says what to do before you destroy such a VPC, and
[Getting started](getting-started.md) goes through the first deployment.

## Where to go next

- [Getting started](getting-started.md): the prerequisites, the first deployment, how to see the result in GuardDuty,
  and how to cover another Region.
- [Architecture](architecture.md): what the module creates, what GuardDuty creates once an agent input is on, and
  where findings go.
- [Configuration](configuration.md): every input, what it sets in GuardDuty, and the outputs.
- [Kubernetes](kubernetes.md): EKS audit logs and GuardDuty's EKS add-on, what the add-on does to a cluster, what a
  runtime finding names, how to limit the add-on to chosen clusters, and how to tear down.
- [Examples](examples.md): the two examples, when to use each, and patterns for chosen clusters, chosen instances and
  other Regions.
- [Troubleshooting](troubleshooting.md): problems, their causes and their fixes.
- [Upgrading](upgrading.md): what to change when you upgrade from 0.3.0.
- [Testing](testing.md): what the tests do, and how to run them.
- [Changelog](changelog.md): what each release changed, made by git-cliff from Conventional Commits; entries start
  with the release after 0.3.0.

[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
