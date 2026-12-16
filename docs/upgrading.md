# Upgrading

## Upgrading from 0.3.0

Releases after 0.3.0 differ from it in four ways.

### hashicorp/aws 6.70 or later

Releases after 0.3.0 require hashicorp/aws 6.70 or later; 0.3.0 allowed 5.56. Older providers plan a change on every
run once GuardDuty reports a setting the module doesn't declare, such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`, and
6.70.0 fixed that ([hashicorp/terraform-provider-aws#50445][provider-50445]). Upgrade the provider first.

### No email notifications

`notifications_email` is gone, with the email notifications: remove it from the module call. The plan then destroys
the 7 resources that sent them, and changes nothing on the detector:

- the EventBridge rule `GuardDutyFindings` and its target;
- the SNS topic and its email subscription;
- the IAM role, policy and attachment that let EventBridge publish to the topic.

GuardDuty sends its findings to EventBridge, and to AWS Security Hub CSPM when that is enabled in the same account and
Region: see [Where findings go](architecture.md#where-findings-go).

### New inputs, with 0.3.0's defaults

Every input added after 0.3.0 defaults to what 0.3.0 did, so a root on 0.3.0 that upgrades and sets no new input plans
no change to the detector or its features. The module's test applies the `defaults` configuration, which sets none of
them, and checks the detector against what 0.3.0 made.

| Input | Default | What 0.3.0 did |
|-------|---------|----------------|
| `enable_eks_audit_logs` | `null` | Didn't declare `EKS_AUDIT_LOGS`, so GuardDuty set it: enabled on a new detector |
| `enable_eks_addon_management` | `false` | `EKS_ADDON_MANAGEMENT` disabled |
| `enable_ec2_agent_management` | `true` | `EC2_AGENT_MANAGEMENT` enabled |
| `enable_ecs_fargate_agent_management` | `false` | `ECS_FARGATE_AGENT_MANAGEMENT` disabled |
| `finding_publishing_frequency` | `null` | Didn't set it, so GuardDuty did: `SIX_HOURS` on a new detector |

[Configuration](configuration.md) explains each input.

### New outputs

`detector_id` and `detector_arn`, the detector's ID and ARN. 0.3.0 had no output. See
[Configuration](configuration.md#outputs).

[provider-50445]: https://github.com/hashicorp/terraform-provider-aws/issues/50445
