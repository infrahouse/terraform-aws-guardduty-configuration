# terraform-aws-guardduty-configuration

The module configures AWS GuardDuty threat detection service in a single region with comprehensive monitoring capabilities and email notifications.

## Features

- **GuardDuty Detector**: Enables AWS GuardDuty with continuous threat detection
- **Enhanced Protection**: Configures multiple detector features including:
  - S3 data events monitoring
  - EBS malware protection
  - RDS login events tracking
  - Lambda network logs analysis
  - Runtime monitoring with EC2 agent management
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

## Testing

The test is manual: `make test`, which CI runs, does nothing. The module creates a GuardDuty detector, and an account
can have only one per region. InfraHouse's CI test account is in an AWS Organization whose GuardDuty administrator
already owns a detector in every region the account may use, so the test can't run there.

CI still runs `make lint` and the Checkov scan on every pull request. Run the test yourself before a release, and
after any change to a `.tf` file.

### Where to run it

In an AWS account and region with no GuardDuty detector. Don't use an account whose GuardDuty an organization
administrator manages: the apply fails with "a detector already exists for the current account". The test destroys
the detector at the end, so GuardDuty stops in that region until something enables it again. Use an account where
that's acceptable.

Run every command below with the same credentials and region, so that `make` and the `aws` commands act in the same
account. The simplest way is an AWS CLI profile for a role there that may manage GuardDuty, EventBridge, SNS and IAM,
with `TEST_ROLE=` (empty), so the test uses that profile too:

```bash
export AWS_PROFILE=guardduty-tester
aws guardduty list-detectors --region us-east-2 --query DetectorIds --output text
```

The second command must print nothing. If you pass `TEST_ROLE=<role ARN>` instead, the test assumes that role from
your current credentials: then run the `aws` commands as that role as well, or they check another account.

### Run it

```bash
make bootstrap
make test-clean TEST_REGION=us-east-2 TEST_ROLE=
```

The test applies `test_data/` with AWS provider 5 and then 6, and destroys everything after each.

### Check that a finding reaches the email

The test only applies and destroys. To check the notification path end to end, keep the resources, use an address you
can read, and send a sample finding, with the same `AWS_PROFILE` as above:

```bash
export TF_VAR_notifications_email=you@example.com
make test-keep TEST_REGION=us-east-2 TEST_ROLE=
```

1. Confirm the subscription: SNS sends "AWS Notification - Subscription Confirmation" to that address.
2. Send a sample finding:
   ```bash
   DETECTOR_ID=$(aws guardduty list-detectors --region us-east-2 --query 'DetectorIds[0]' --output text)
   aws guardduty create-sample-findings --region us-east-2 --detector-id "$DETECTOR_ID" \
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
| <a name="requirement_aws"></a> [aws](#requirement\_aws) | >= 5.56, < 7.0 |

## Providers

| Name | Version |
|------|---------|
| <a name="provider_aws"></a> [aws](#provider\_aws) | >= 5.56, < 7.0 |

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
