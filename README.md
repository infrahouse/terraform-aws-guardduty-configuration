# terraform-aws-guardduty-configuration

Amazon GuardDuty in one AWS account and Region, with Runtime Monitoring and inputs for Kubernetes on EKS.

[![Need Help?](https://img.shields.io/badge/Need%20Help%3F-Contact%20Us-0066CC)](https://infrahouse.com/contact)
[![Docs](https://img.shields.io/badge/docs-github.io-blue)](https://infrahouse.github.io/terraform-aws-guardduty-configuration/)
[![Registry](https://img.shields.io/badge/Terraform-Registry-purple?logo=terraform)](https://registry.terraform.io/modules/infrahouse/guardduty-configuration/aws/latest)
[![Release](https://img.shields.io/github/release/infrahouse/terraform-aws-guardduty-configuration.svg)](https://github.com/infrahouse/terraform-aws-guardduty-configuration/releases/latest)
[![Amazon GuardDuty](https://img.shields.io/badge/AWS-GuardDuty-orange?logo=amazonaws)](https://aws.amazon.com/guardduty/)
[![Security](https://img.shields.io/github/actions/workflow/status/infrahouse/terraform-aws-guardduty-configuration/vuln-scanner-pr.yml?label=Security)](https://github.com/infrahouse/terraform-aws-guardduty-configuration/actions/workflows/vuln-scanner-pr.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

The module creates a GuardDuty detector in the provider's Region, and turns on S3 data events, EBS malware protection,
RDS login events, Lambda network logs and Runtime Monitoring. Inputs turn on EKS audit logs, choose where GuardDuty
manages Runtime Monitoring's security agent (EC2 instances, EKS clusters, ECS Fargate tasks), and set how often
GuardDuty sends updates of a finding.

It exists so that a finding from a pod says which pod it was. GuardDuty's finding from DNS logs,
`Backdoor:EC2/C&CActivity.B!DNS`, names the EC2 instance that queried the domain ([EC2 finding types][gd-ec2-findings]),
and one Kubernetes node can run many pods. With Runtime Monitoring's agent on an EKS cluster, GuardDuty's finding names
the pod, its container and its process, as this repository's test shows ([Kubernetes][kubernetes]). The defaults
don't put the agent on EKS clusters: set `enable_eks_addon_management = true`, or tag each cluster to monitor
`GuardDutyManaged = true`.

![Diagram of what the module configures. Your Terraform calls the module in one AWS account and Region. The module
creates one GuardDuty detector. CloudTrail management events, VPC Flow Logs and DNS query logs are part of every
detector. The module turns on S3 data events, EBS malware protection, RDS login events and Lambda network logs.
enable_eks_audit_logs sets EKS audit logs. Runtime Monitoring is always on, and three inputs choose whether GuardDuty
manages its agent on EC2 instances, EKS clusters and ECS Fargate tasks. Findings go to GuardDuty, EventBridge and
Security Hub.](docs/assets/architecture.svg)

## Why This Module?

What the module gives you over writing `aws_guardduty_detector` and its `aws_guardduty_detector_feature` resources
yourself:

- One call turns on the detector, S3 data events, EBS malware protection, RDS login events, Lambda network logs and
  Runtime Monitoring.
- An input left at `null` (`enable_eks_audit_logs`, `finding_publishing_frequency`) leaves GuardDuty's own setting
  alone.
- It requires hashicorp/aws 6.70 or later, the first release that doesn't plan a change on every run when GuardDuty
  reports a setting the module doesn't declare, such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`. The tests apply the
  module with 6.70.0, the oldest provider it allows, and with the latest, and assert that a second plan is empty.
- Inputs for EKS audit logs and GuardDuty's EKS add-on, with a [page][kubernetes] on what the add-on does to a cluster
  and how to tear down.
- On every pull request, a test builds an EKS cluster, makes GuardDuty report from a pod, and asserts that the finding
  names the pod, its container and its process. [scripts/check_finding_shape.py](scripts/check_finding_shape.py)
  checks the same in your own account.
- It creates nothing but GuardDuty resources, and sends no notification.

It is not for GuardDuty across an AWS Organization, with a delegated administrator and member accounts
([GuardDuty with AWS Organizations][gd-organizations]). The module manages one account's detector, in the provider's
Region.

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

## Quick Start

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
[Getting Started][getting-started] goes through the first deployment, and [examples/basic](examples/basic) is a
complete root module.

## Kubernetes on EC2

For EKS clusters whose nodes are EC2 instances: GuardDuty analyzes the clusters' audit logs, and installs and updates
its security agent on every cluster as an EKS add-on.

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  enable_eks_audit_logs       = true
  enable_eks_addon_management = true

  # Optional: send updates of a finding every 15 minutes instead of every 6 hours.
  finding_publishing_frequency = "FIFTEEN_MINUTES"
}
```

- GuardDuty deploys its agent, the EKS add-on `aws-guardduty-agent`, to every EKS cluster in the account and Region,
  new ones included ([Deploying the security agent to Amazon EKS][gd-eks-agent]). To leave a cluster out, tag it
  `GuardDutyManaged = false` before the apply ([Managing security agent automatically][gd-eks-tags]).
- The agent runs on each node as the DaemonSet `aws-guardduty-agent`, by default with requests of 200m CPU and 256Mi
  memory ([Configure EKS add-on parameters][gd-eks-addon-parameters]).
- GuardDuty creates a VPC endpoint and a security group for the agent, and deletes them only after Runtime Monitoring
  is disabled. Until then they keep the VPC's subnets from being destroyed, unless hashicorp/aws 6.43.0 or later
  destroys the VPC: it removes them itself ([Using IaC with automated agents][gd-iac]).

Read the [Kubernetes][kubernetes] page before you turn the add-on on: it says what the add-on does to a cluster, how to
limit it to chosen clusters, and how to tear down. [examples/kubernetes](examples/kubernetes) is a complete root
module.

## Documentation

The documentation is on [GitHub Pages](https://infrahouse.github.io/terraform-aws-guardduty-configuration/):

- [Getting Started][getting-started]: the prerequisites, the first deployment, and another Region
- [Architecture][architecture]: what the module creates, what GuardDuty creates, and where findings go
- [Configuration][configuration]: every input and output
- [Kubernetes][kubernetes]: EKS audit logs, GuardDuty's EKS add-on, what a runtime finding names, and teardown
- [Examples][examples]: the examples, and patterns for chosen clusters, chosen instances and other Regions
- [Troubleshooting][troubleshooting]: problems, their causes and their fixes
- [Upgrading][upgrading]: what to change when you upgrade from 0.3.0
- [Testing][testing]: what the tests do, and how to run them
- [Changelog][changelog]: what each release changed, made by git-cliff from Conventional Commits; entries start with
  the release after 0.3.0

<!-- BEGIN_TF_DOCS -->

## Requirements

| Name | Version |
|------|---------|
| <a name="requirement_terraform"></a> [terraform](#requirement\_terraform) | ~> 1.5 |
| <a name="requirement_aws"></a> [aws](#requirement\_aws) | >= 6.70, < 7.0 |

## Providers

| Name | Version |
|------|---------|
| <a name="provider_aws"></a> [aws](#provider\_aws) | >= 6.70, < 7.0 |

## Modules

No modules.

## Resources

| Name | Type |
|------|------|
| [aws_guardduty_detector.main](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector) | resource |
| [aws_guardduty_detector_feature.RUNTIME_MONITORING](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |
| [aws_guardduty_detector_feature.eks_audit_logs](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |
| [aws_guardduty_detector_feature.enabled](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_enable_ec2_agent_management"></a> [enable\_ec2\_agent\_management](#input\_enable\_ec2\_agent\_management) | Whether GuardDuty installs and updates the Runtime Monitoring security agent on the account's<br/>SSM-managed EC2 instances (RUNTIME\_MONITORING's EC2\_AGENT\_MANAGEMENT).<br/>Instances tagged GuardDutyManaged:false are left out; with false, only instances tagged<br/>GuardDutyManaged:true get the agent. | `bool` | `true` | no |
| <a name="input_enable_ecs_fargate_agent_management"></a> [enable\_ecs\_fargate\_agent\_management](#input\_enable\_ecs\_fargate\_agent\_management) | Whether GuardDuty adds the Runtime Monitoring security agent, as a sidecar container, to new<br/>Fargate tasks of the account's ECS clusters (RUNTIME\_MONITORING's ECS\_FARGATE\_AGENT\_MANAGEMENT).<br/>Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged<br/>GuardDutyManaged:true get the agent. | `bool` | `false` | no |
| <a name="input_enable_eks_addon_management"></a> [enable\_eks\_addon\_management](#input\_enable\_eks\_addon\_management) | Whether GuardDuty installs and updates its security agent, the EKS add-on aws-guardduty-agent,<br/>on every EKS cluster of the account (RUNTIME\_MONITORING's EKS\_ADDON\_MANAGEMENT).<br/>Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged<br/>GuardDutyManaged:true get the add-on. Tag the clusters to leave out before turning it on. | `bool` | `false` | no |
| <a name="input_enable_eks_audit_logs"></a> [enable\_eks\_audit\_logs](#input\_enable\_eks\_audit\_logs) | Whether GuardDuty monitors the EKS audit logs of the account's clusters (the EKS\_AUDIT\_LOGS<br/>feature, EKS Protection).<br/>null, the default, leaves the feature as GuardDuty sets it: GuardDuty enables it on a new<br/>detector. true or false sets it. Setting null again after true or false leaves the last status<br/>in place. | `bool` | `null` | no |
| <a name="input_finding_publishing_frequency"></a> [finding\_publishing\_frequency](#input\_finding\_publishing\_frequency) | How often GuardDuty sends new observations of an existing finding to EventBridge and to Security<br/>Hub: FIFTEEN\_MINUTES, ONE\_HOUR or SIX\_HOURS. A new finding is sent in near real time whatever this is.<br/>null, the default, leaves it as GuardDuty sets it: SIX\_HOURS on a new detector. | `string` | `null` | no |
| <a name="input_tags"></a> [tags](#input\_tags) | Tags to apply to resources created by the module. | `map(string)` | `{}` | no |

## Outputs

| Name | Description |
|------|-------------|
| <a name="output_detector_arn"></a> [detector\_arn](#output\_detector\_arn) | The ARN of the GuardDuty detector the module creates in the provider's Region. |
| <a name="output_detector_id"></a> [detector\_id](#output\_detector\_id) | The ID of the GuardDuty detector the module creates in the provider's Region. |
<!-- END_TF_DOCS -->

## Examples

- [examples/basic](examples/basic): the module with its defaults.
- [examples/kubernetes](examples/kubernetes): EKS audit logs and GuardDuty's EKS add-on, for EKS clusters whose nodes
  are EC2 instances.

Each is a complete root module, and the test suite runs `terraform init` and `terraform validate` on each against this
checkout. The [Examples][examples] page says when to use each, and has more patterns.

## Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, see
[SECURITY.md](SECURITY.md).

## License

This module is licensed under the Apache License 2.0: see [LICENSE](LICENSE).

[getting-started]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/getting-started/
[architecture]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/architecture/
[configuration]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/configuration/
[kubernetes]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/kubernetes/
[examples]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/examples/
[troubleshooting]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/troubleshooting/
[upgrading]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/upgrading/
[testing]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/testing/
[changelog]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/changelog/
[gd-organizations]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_organizations.html
[gd-ec2-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-ec2.html
[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-eks-tags]: https://docs.aws.amazon.com/guardduty/latest/ug/managing-gdu-agent-eks-automatically.html
[gd-eks-addon-parameters]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty-configure-security-agent-eks-addon.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
