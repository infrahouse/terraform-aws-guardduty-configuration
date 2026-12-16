# Basic example

GuardDuty in one AWS account and Region, with the module's defaults.

## What this example creates

The module's 6 resources:

- the GuardDuty detector, `aws_guardduty_detector.main`;
- the four features the module always turns on, `S3_DATA_EVENTS`, `EBS_MALWARE_PROTECTION`, `RDS_LOGIN_EVENTS` and
  `LAMBDA_NETWORK_LOGS` (`aws_guardduty_detector_feature.enabled`);
- Runtime Monitoring (`aws_guardduty_detector_feature.RUNTIME_MONITORING`), with GuardDuty managing its security agent
  on EC2 instances, and not on EKS clusters or ECS Fargate tasks.

EKS audit logs and the finding publishing frequency stay as GuardDuty sets them on a new detector: EKS audit logs
enabled, and `SIX_HOURS`.

With `enable_ec2_agent_management` at its default, `true`, GuardDuty itself installs and updates its security agent on
the account's SSM-managed EC2 instances, through an SSM association
([Deploying the security agent to Amazon EC2][gd-ec2-agent]), and creates a VPC endpoint and a security group for the
agent ([Using IaC with automated agents][gd-iac]). Instances tagged `GuardDutyManaged = false` are left out.

## Prerequisites

- Terraform 1.5 or later (`~> 1.5`), and credentials for the account that may create a GuardDuty detector.
- A Region with no GuardDuty detector: GuardDuty allows one per account and Region ([GuardDuty quotas][gd-quotas]).
  `aws guardduty list-detectors --region us-west-2` lists the Region's detectors; `"DetectorIds": []` means it has
  none.

## Usage

Create a `terraform.tfvars`:

```hcl
region = "us-west-2"
```

Then apply it:

```bash
terraform init
terraform apply
```

The plan has 6 resources to add. After the apply, read the detector back with GuardDuty's API
([GetDetector][gd-get-detector]); it returns the detector's status, its features and its finding publishing frequency:

```bash
aws guardduty get-detector --region us-west-2 --detector-id "$(terraform output -raw detector_id)"
```

## Remove it

```bash
terraform destroy
```

This deletes the detector ([DeleteDetector][gd-delete-detector]). Turning GuardDuty's agent management off doesn't
remove the agents it installed, and its VPC endpoint can keep a VPC from being destroyed: see
[Disabling, uninstalling, and resource cleanup][gd-cleanup] and the documentation's [Teardown][teardown].

## Outputs

| Name | Description |
|------|-------------|
| `detector_id` | The ID of the GuardDuty detector |
| `detector_arn` | The ARN of the GuardDuty detector |

[gd-ec2-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-ec2.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-quotas]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_limits.html
[gd-get-detector]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_GetDetector.html
[gd-delete-detector]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_DeleteDetector.html
[gd-cleanup]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-resource-clean-up.html
[teardown]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/kubernetes/#teardown
