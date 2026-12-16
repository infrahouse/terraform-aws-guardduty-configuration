# Configuration

The module manages one GuardDuty detector, in the provider's Region. Besides `tags`, its inputs
choose what the detector monitors. Every input added after release 0.3.0 defaults to what 0.3.0 did, so a
root on 0.3.0 that upgrades and sets no new input plans no change to the detector or its features.

Releases after 0.3.0 require hashicorp/aws 6.70 or later; 0.3.0 allowed 5.56. Older providers plan a change on every
run once GuardDuty reports a setting the module doesn't declare, such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`,
and 6.70.0 fixed that ([hashicorp/terraform-provider-aws#50445][provider-50445]). Upgrade the provider first.

Releases after 0.3.0 also have no `notifications_email` and send no email: remove the input from the module call. The
plan then destroys the 7 resources that sent the email (an EventBridge rule and its target, an SNS topic and its
subscription, an IAM role, policy and attachment), and changes nothing on the detector. GuardDuty sends its findings
to AWS Security Hub CSPM when that is enabled in the same account and Region
([Integrating with AWS Security Hub CSPM][gd-securityhub]). [Upgrading](upgrading.md) lists what to change.

| Input | Default | GuardDuty setting |
|-------|---------|-------------------|
| `enable_eks_audit_logs` | `null` | Feature `EKS_AUDIT_LOGS` |
| `enable_eks_addon_management` | `false` | `RUNTIME_MONITORING`'s `EKS_ADDON_MANAGEMENT` |
| `enable_ec2_agent_management` | `true` | `RUNTIME_MONITORING`'s `EC2_AGENT_MANAGEMENT` |
| `enable_ecs_fargate_agent_management` | `false` | `RUNTIME_MONITORING`'s `ECS_FARGATE_AGENT_MANAGEMENT` |
| `finding_publishing_frequency` | `null` | The detector's `FindingPublishingFrequency` |
| `tags` | `{}` | The detector's tags |

The module always enables `S3_DATA_EVENTS`, `EBS_MALWARE_PROTECTION`, `RDS_LOGIN_EVENTS`, `LAMBDA_NETWORK_LOGS` and
`RUNTIME_MONITORING`. GuardDuty sets the features the module doesn't declare.

## Example

A call that sets every input:

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  # EKS Protection: GuardDuty analyzes the audit logs of the account's EKS clusters.
  enable_eks_audit_logs = true

  # Where GuardDuty manages Runtime Monitoring's agent: EKS clusters and EC2 instances, not ECS Fargate tasks.
  enable_eks_addon_management         = true
  enable_ec2_agent_management         = true
  enable_ecs_fargate_agent_management = false

  # Send updates of a finding every 15 minutes instead of every 6 hours.
  finding_publishing_frequency = "FIFTEEN_MINUTES"

  # The detector's tags, beside the module's created_by_module and module_version.
  tags = {
    environment = "production"
  }
}
```

## `enable_eks_audit_logs`

EKS Protection: GuardDuty analyzes the audit logs of the account's EKS clusters ([EKS Protection][gd-eks-protection]).

- `null`, the default, leaves the feature as GuardDuty sets it, as release 0.3.0 did: it didn't declare the feature.
  GuardDuty enables it on a new detector. The detectors 0.3.0 created in InfraHouse's test account had it enabled, and
  AWS says GuardDuty enables EKS Protection when it is enabled in a Region for the first time
  ([EKS Protection][gd-eks-protection]).
- `true` or `false` sets it.
- Setting `null` again after `true` or `false` stops managing it, and leaves the last status in place: removing a
  detector feature from Terraform changes nothing in GuardDuty.

## Runtime Monitoring's agents

Runtime Monitoring is always enabled. These three inputs decide, for each kind of resource, whether GuardDuty installs
and updates its security agent itself. A resource tagged `GuardDutyManaged = false` is left out; with an input off,
GuardDuty manages the agent only on the resources tagged `GuardDutyManaged = true`.

- `enable_eks_addon_management`: the EKS add-on `aws-guardduty-agent`, on every EKS cluster
  ([Deploying the security agent to Amazon EKS][gd-eks-agent]). Read [Kubernetes](kubernetes.md) before you turn it
  on.
- `enable_ec2_agent_management`: the agent on the account's SSM-managed EC2 instances, through an SSM association
  ([Deploying the security agent to Amazon EC2][gd-ec2-agent]).
- `enable_ecs_fargate_agent_management`: a sidecar container with the agent in each new Fargate task of the account's
  ECS clusters ([Deploying the security agent to Amazon ECS on Fargate][gd-fargate-agent]).

Turning an input off doesn't remove agents already installed
([Disabling, uninstalling, and resource cleanup][gd-cleanup]).

## `finding_publishing_frequency`

GuardDuty sends a new finding to EventBridge in near real time. It gathers the later occurrences of a finding and
sends them every six hours by default, or every 15 minutes or every hour
([EventBridge notification frequency][gd-frequency]). It sends new observations of a finding to Security Hub CSPM on
the same setting ([Integrating with AWS Security Hub CSPM][gd-securityhub]).

- `null`, the default, leaves the frequency as GuardDuty sets it: `SIX_HOURS` on a new detector.
- `FIFTEEN_MINUTES`, `ONE_HOUR` or `SIX_HOURS` sets it. Any other value fails at plan.

## `tags`

The tags go on the detector, the module's only resource that takes tags. The module adds two tags of its own:
`created_by_module`, which is `infrahouse/guardduty-configuration/aws`, and `module_version`, the module's version.
It merges `tags` over them, so a tag of yours with the same key wins. With the example above, the detector has three
tags: `created_by_module`, `module_version` and `environment`.

## Outputs

| Output | Value |
|--------|-------|
| `detector_id` | The detector's ID, as GuardDuty's `ListDetectors` returns it |
| `detector_arn` | The detector's ARN, `arn:aws:guardduty:<region>:<account>:detector/<detector-id>` |

The module's test asserts the ID against the detector GuardDuty's API lists in the Region, and the ARN against that
ID, the account and the Region.

[gd-eks-protection]: https://docs.aws.amazon.com/guardduty/latest/ug/kubernetes-protection.html
[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-ec2-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-ec2.html
[gd-fargate-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-ecs-fargate.html
[gd-cleanup]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-resource-clean-up.html
[gd-frequency]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html
[provider-50445]: https://github.com/hashicorp/terraform-provider-aws/issues/50445
[gd-securityhub]: https://docs.aws.amazon.com/guardduty/latest/ug/securityhub-integration.html
