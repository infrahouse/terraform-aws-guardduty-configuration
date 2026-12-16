# terraform-aws-guardduty-configuration

The module configures AWS GuardDuty threat detection service in a single region with comprehensive monitoring capabilities and email notifications.

## Features

- **GuardDuty Detector**: Enables AWS GuardDuty with continuous threat detection
- **Enhanced Protection**: Configures multiple detector features including:
  - S3 data events monitoring
  - EBS malware protection
  - RDS login events tracking
  - Lambda network logs analysis
  - Runtime monitoring, with GuardDuty managing its security agent on EC2 instances (on by default), on EKS clusters
    and on ECS Fargate tasks (off by default)
  - EKS audit logs (EKS Protection), if you set `enable_eks_audit_logs`
- **Finding publishing frequency**: How often updates of a finding reach the notifications, if you set it
- **Automated Notifications**: Sets up CloudWatch Events and SNS to send email alerts for GuardDuty findings
- **Customizable Tags**: Apply custom tags to all created resources

## Usage

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  notifications_email = "dev@infrahouse.com"
}
```

Releases after 0.3.0 require hashicorp/aws 6.70 or later; 0.3.0 allowed 5.56. Every input added after 0.3.0 defaults
to what 0.3.0 did: a root on 0.3.0, with hashicorp/aws 6.70 or later, that upgrades the module and sets no new input
plans no change. [docs/configuration.md](docs/configuration.md) explains each input.

### Kubernetes on EC2

For EKS clusters whose nodes are EC2 instances: GuardDuty analyzes the clusters' audit logs, and installs and updates
its security agent on every cluster as an EKS add-on.

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  notifications_email = "dev@infrahouse.com"

  enable_eks_audit_logs       = true
  enable_eks_addon_management = true

  # Optional: send updates of a finding every 15 minutes instead of every 6 hours.
  finding_publishing_frequency = "FIFTEEN_MINUTES"
}
```

Read [docs/kubernetes.md](docs/kubernetes.md) before you turn the add-on on. In short, from AWS's documentation:

- GuardDuty deploys its agent to every EKS cluster in the account and Region, new ones included, as the EKS add-on
  `aws-guardduty-agent`, and Amazon EKS deploys it to the cluster's nodes
  ([Deploying the security agent to Amazon EKS][gd-eks-agent]).
  It runs as the DaemonSet `aws-guardduty-agent`, by default with requests of 200m CPU and 256Mi memory
  ([Configure EKS add-on parameters][gd-eks-addon-parameters]).
- GuardDuty creates a VPC endpoint and a security group for the agent, and deletes them only after Runtime Monitoring
  is disabled
  ([Using IaC with automated agents][gd-iac]).
  Until then they keep the VPC's subnets from being destroyed: disable Runtime Monitoring before you destroy a VPC it
  used, or destroy the VPC with hashicorp/aws 6.43.0 or later, which removes them itself.
- To leave a cluster out, tag it `GuardDutyManaged = false` before you turn the add-on on. To monitor only chosen
  clusters, leave `enable_eks_addon_management` off and tag those clusters `GuardDutyManaged = true`
  ([Managing security agent automatically for Amazon EKS resources][gd-eks-tags]).

[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-eks-addon-parameters]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty-configure-security-agent-eks-addon.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-eks-tags]: https://docs.aws.amazon.com/guardduty/latest/ug/managing-gdu-agent-eks-automatically.html

## Testing

The test runs in CI on every pull request: CI runs `make test`, the same as `make test-clean`. It runs in
InfraHouse's standalone test account, an AWS account outside InfraHouse's organization, so no organization's GuardDuty
administrator owns a detector there. `TEST_ROLE` in the Makefile names the account's tester role. The test assumes it
from CI's role, so its session lasts one hour at most; no single Terraform run in the test takes that long.

For each configuration in `tests/test_module.py` (`defaults`, `kubernetes` and `inverted`) and each hashicorp/aws
version (`6.70.0`, the oldest the module allows, and `~> 6.70`, the latest), one after another, the test:

1. checks that the Region has no GuardDuty detector;
2. applies `test_data/guardduty-configuration`;
3. reads the detector with GuardDuty's API (`GetDetector`) and asserts the status of every feature and Runtime
   Monitoring agent setting the module manages, and the finding publishing frequency, against the inputs;
4. plans again, and asserts that the plan has no changes;
5. destroys it, and checks that the Region has no detector left.

Then it checks that an invalid `finding_publishing_frequency` fails at plan.

GuardDuty allows one detector per account and Region, so:

- Don't run the test while CI's test runs in the same account and Region.
- Never interrupt a running test: an interrupted teardown leaves the detector behind, and the next run fails on it. To
  remove what a test left, run `terraform destroy -var-file=terraform.tfvars` in `test_data/guardduty-configuration`,
  with the credentials the test used.

### Run it yourself

With credentials that may assume `TEST_ROLE`:

```bash
make bootstrap
make test-clean
```

### Check that a finding reaches the email

The test doesn't check the notification path. To check it end to end, keep one configuration's resources, use an
address you can read, and send a sample finding:

```bash
export TF_VAR_notifications_email=you@example.com
pytest -xvvs --aws-region=us-west-2 --test-role-arn=<TEST_ROLE> --keep-after -k "defaults and aws-6-latest" \
  tests/test_module.py
```

1. Confirm the subscription: SNS sends "AWS Notification - Subscription Confirmation" to that address.
2. Send a sample finding, with credentials for the test account (for example, as `TEST_ROLE`):
   ```bash
   DETECTOR_ID=$(aws guardduty list-detectors --region us-west-2 --query 'DetectorIds[0]' --output text)
   aws guardduty create-sample-findings --region us-west-2 --detector-id "$DETECTOR_ID" \
     --finding-types Recon:EC2/PortProbeUnprotectedPort
   ```
3. The finding arrives by email within a few minutes. If it doesn't, the `GuardDutyFindings` rule's
   `FailedInvocations` metric (namespace `AWS/Events`) shows whether EventBridge couldn't publish to the topic.
4. Destroy, with the same `TF_VAR_notifications_email` still set:
   ```bash
   cd test_data/guardduty-configuration
   terraform destroy -var-file=terraform.tfvars
   ```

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
| [aws_cloudwatch_event_rule.guardduty_findings](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/cloudwatch_event_rule) | resource |
| [aws_cloudwatch_event_target.notify_target](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/cloudwatch_event_target) | resource |
| [aws_guardduty_detector.main](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector) | resource |
| [aws_guardduty_detector_feature.RUNTIME_MONITORING](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |
| [aws_guardduty_detector_feature.eks_audit_logs](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |
| [aws_guardduty_detector_feature.enabled](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/guardduty_detector_feature) | resource |
| [aws_iam_policy.guardduty](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/iam_policy) | resource |
| [aws_iam_role.guardduty](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/iam_role) | resource |
| [aws_iam_role_policy_attachment.guardduty](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/iam_role_policy_attachment) | resource |
| [aws_sns_topic.notifications](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/sns_topic) | resource |
| [aws_sns_topic_subscription.emails](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/sns_topic_subscription) | resource |
| [aws_iam_policy_document.guardduty_assume](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/iam_policy_document) | data source |
| [aws_iam_policy_document.guardduty_permissions](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/data-sources/iam_policy_document) | data source |

## Inputs

| Name | Description | Type | Default | Required |
|------|-------------|------|---------|:--------:|
| <a name="input_enable_ec2_agent_management"></a> [enable\_ec2\_agent\_management](#input\_enable\_ec2\_agent\_management) | Whether GuardDuty installs and updates the Runtime Monitoring security agent on the account's<br/>SSM-managed EC2 instances (RUNTIME\_MONITORING's EC2\_AGENT\_MANAGEMENT).<br/>Instances tagged GuardDutyManaged:false are left out; with false, only instances tagged<br/>GuardDutyManaged:true get the agent. | `bool` | `true` | no |
| <a name="input_enable_ecs_fargate_agent_management"></a> [enable\_ecs\_fargate\_agent\_management](#input\_enable\_ecs\_fargate\_agent\_management) | Whether GuardDuty adds the Runtime Monitoring security agent, as a sidecar container, to new<br/>Fargate tasks of the account's ECS clusters (RUNTIME\_MONITORING's ECS\_FARGATE\_AGENT\_MANAGEMENT).<br/>Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged<br/>GuardDutyManaged:true get the agent. | `bool` | `false` | no |
| <a name="input_enable_eks_addon_management"></a> [enable\_eks\_addon\_management](#input\_enable\_eks\_addon\_management) | Whether GuardDuty installs and updates its security agent, the EKS add-on aws-guardduty-agent,<br/>on every EKS cluster of the account (RUNTIME\_MONITORING's EKS\_ADDON\_MANAGEMENT).<br/>Clusters tagged GuardDutyManaged:false are left out; with false, only clusters tagged<br/>GuardDutyManaged:true get the add-on. Tag the clusters to leave out before turning it on. | `bool` | `false` | no |
| <a name="input_enable_eks_audit_logs"></a> [enable\_eks\_audit\_logs](#input\_enable\_eks\_audit\_logs) | Whether GuardDuty monitors the EKS audit logs of the account's clusters (the EKS\_AUDIT\_LOGS<br/>feature, EKS Protection).<br/>null, the default, leaves the feature as GuardDuty sets it: GuardDuty enables it on a new<br/>detector. true or false sets it. Setting null again after true or false leaves the last status<br/>in place. | `bool` | `null` | no |
| <a name="input_finding_publishing_frequency"></a> [finding\_publishing\_frequency](#input\_finding\_publishing\_frequency) | How often GuardDuty sends updates of an existing finding to EventBridge, and so to the<br/>notifications: FIFTEEN\_MINUTES, ONE\_HOUR or SIX\_HOURS. New findings are sent in near real time<br/>whatever this is.<br/>null, the default, leaves it as GuardDuty sets it: SIX\_HOURS on a new detector. | `string` | `null` | no |
| <a name="input_notifications_email"></a> [notifications\_email](#input\_notifications\_email) | Email to send GuardDuty finding notifications | `any` | n/a | yes |
| <a name="input_tags"></a> [tags](#input\_tags) | Tags to apply to resources created by the module. | `map(string)` | `{}` | no |

## Outputs

No outputs.
<!-- END_TF_DOCS -->
