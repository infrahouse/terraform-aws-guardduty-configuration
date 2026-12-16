# Kubernetes example

GuardDuty for EKS clusters whose nodes are EC2 instances, with the inputs of the module's "Kubernetes on EC2" usage:
EKS audit logs, GuardDuty's EKS add-on, and updates of a finding every 15 minutes.

## What this example creates

The module's 7 resources:

- the GuardDuty detector, `aws_guardduty_detector.main`, with a finding publishing frequency of `FIFTEEN_MINUTES`;
- the four features the module always turns on, `S3_DATA_EVENTS`, `EBS_MALWARE_PROTECTION`, `RDS_LOGIN_EVENTS` and
  `LAMBDA_NETWORK_LOGS` (`aws_guardduty_detector_feature.enabled`);
- EKS audit logs, `EKS_AUDIT_LOGS`, enabled (`aws_guardduty_detector_feature.eks_audit_logs`);
- Runtime Monitoring (`aws_guardduty_detector_feature.RUNTIME_MONITORING`), with GuardDuty managing its security agent
  on EKS clusters and on EC2 instances, and not on ECS Fargate tasks.

GuardDuty itself then deploys its agent as the EKS add-on `aws-guardduty-agent` to every EKS cluster in the account
and Region, new ones included, unless a cluster is tagged `GuardDutyManaged = false`
([Deploying the security agent to Amazon EKS][gd-eks-agent]). It creates a VPC endpoint and a security group for the
agent ([Using IaC with automated agents][gd-iac]). The [Kubernetes][kubernetes] page says what the add-on does to a
cluster.

## Prerequisites

- Terraform 1.5 or later (`~> 1.5`), and credentials for the account that may create a GuardDuty detector.
- A Region with no GuardDuty detector: GuardDuty allows one per account and Region ([GuardDuty quotas][gd-quotas]).
  `aws guardduty list-detectors --region us-west-2` lists the Region's detectors; `"DetectorIds": []` means it has
  none.
- EKS clusters on EC2 instances or in EKS Auto Mode. The agent doesn't support clusters on Fargate or with EKS Hybrid
  Nodes ([Prerequisites for Amazon EKS cluster support][gd-eks-prerequisites]).
- **Tag the clusters to leave out before the apply.** Tag each cluster the agent must not run on
  `GuardDutyManaged = false`, before you apply: otherwise GuardDuty deploys the agent to it too
  ([Managing security agent automatically for Amazon EKS resources][gd-eks-tags]). With the AWS CLI:

  ```bash
  aws eks tag-resource --resource-arn <cluster-arn> --tags GuardDutyManaged=false
  ```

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

The plan has 7 resources to add. GuardDuty reports a cluster's runtime coverage in its console (Runtime Monitoring,
EKS clusters runtime coverage) and with `ListCoverage` ([Reviewing coverage statistics][gd-eks-coverage]). In
InfraHouse's test runs, GuardDuty reported the cluster Healthy 8 to 30 minutes after the module's apply (observed on
2026-12-16). To check that a runtime finding names the pod, its container and its process, follow
[Check it in your account][check-it].

## Remove it

Read [Teardown][teardown] first: turning the add-on management off doesn't remove the add-on from the clusters, and
GuardDuty's VPC endpoint can keep a VPC from being destroyed. Then:

```bash
terraform destroy
```

This deletes the detector ([DeleteDetector][gd-delete-detector]).

## Outputs

| Name | Description |
|------|-------------|
| `detector_id` | The ID of the GuardDuty detector |
| `detector_arn` | The ARN of the GuardDuty detector |

[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-quotas]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_limits.html
[gd-eks-prerequisites]: https://docs.aws.amazon.com/guardduty/latest/ug/prereq-runtime-monitoring-eks-support.html
[gd-eks-tags]: https://docs.aws.amazon.com/guardduty/latest/ug/managing-gdu-agent-eks-automatically.html
[gd-eks-coverage]: https://docs.aws.amazon.com/guardduty/latest/ug/eks-runtime-monitoring-coverage.html
[gd-delete-detector]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_DeleteDetector.html
[kubernetes]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/kubernetes/
[check-it]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/kubernetes/#check-it-in-your-account
[teardown]: https://infrahouse.github.io/terraform-aws-guardduty-configuration/kubernetes/#teardown
