# Troubleshooting

Each problem below has its cause, its fix, and the page that explains it.

## The apply fails because the Region already has a detector

**Cause.** GuardDuty allows one detector per account and Region, and the quota can't be raised
([GuardDuty quotas][gd-quotas]). The module creates the detector, so its apply fails in a Region where one exists:
enabled by hand, by another Terraform root, or by an organization's GuardDuty administrator
([GuardDuty with AWS Organizations][gd-organizations]).

**Fix.** List the Region's detectors:

```bash
aws guardduty list-detectors --region us-west-2
```

Apply the module in an account and Region that has none. Importing an existing detector into the module isn't covered
by the module's tests yet. The module isn't for an account whose detector an organization's GuardDuty administrator
manages.

**See** [Getting started](getting-started.md#prerequisites).

## Every plan shows a change, with hashicorp/aws older than 6.70

**Cause.** GuardDuty reports settings the module doesn't declare, such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`.
Providers older than 6.70.0 plan a change for them on every run; 6.70.0 fixed that
([hashicorp/terraform-provider-aws#50445][provider-50445]). Release 0.3.0 allowed hashicorp/aws 5.56 and later, so a
root on 0.3.0 with an older provider sees it.

**Fix.** Upgrade hashicorp/aws to 6.70 or later, then upgrade the module: releases after 0.3.0 require 6.70.

**See** [Upgrading](upgrading.md) and [Configuration](configuration.md).

## A VPC can't be destroyed while GuardDuty's VPC endpoint is in it

**Cause.** With an agent input on, GuardDuty creates a VPC endpoint and a security group for the agent, and deletes
them only after Runtime Monitoring is disabled. Until then, the endpoint keeps the VPC's subnets from being deleted,
and `terraform destroy` of the VPC fails with `DependencyViolation`
([Using IaC with automated agents][gd-iac]).

**Fix.** Before you destroy the VPC, either disable Runtime Monitoring, in GuardDuty's console or with the
`UpdateDetector` API (the module enables it again on its next apply), or destroy the VPC with hashicorp/aws 6.43.0 or
later, which removes the VPC endpoints and security groups GuardDuty manages during `terraform destroy`.

**See** [Teardown](kubernetes.md#teardown).

## A finding names only the EC2 instance

**Cause.** `Backdoor:EC2/C&CActivity.B!DNS` comes from DNS logs, and names the EC2 instance that queried the domain
([EC2 finding types][gd-ec2-findings]). On an EKS cluster, it named the node that ran both CoreDNS pods, not the pod's
node (observed on 2026-12-16). The finding that names the pod, its container and its process is the runtime finding,
`Backdoor:Runtime/C&CActivity.B!DNS`, which needs Runtime Monitoring's agent on the node
([Runtime Monitoring finding types][gd-runtime-findings]).

**Fix.** Put the agent on the cluster: set `enable_eks_addon_management = true`, or tag the cluster
`GuardDutyManaged = true`. When the cluster's coverage is Healthy, look for the runtime finding.
`scripts/check_finding_shape.py` exits with 4 when the Region has only the instance-only finding for the test domain.

**See** [What the runtime finding names](kubernetes.md#what-the-runtime-finding-names) and
[Check it in your account](kubernetes.md#check-it-in-your-account).

## A cluster's runtime coverage isn't Healthy yet

**Cause.** After the apply, GuardDuty deploys its add-on to the cluster, and the cluster's coverage status may stay
Unhealthy until GuardDuty's resource provisioning completes ([Reviewing coverage statistics][gd-eks-coverage]). In
InfraHouse's test runs, GuardDuty reported the cluster Healthy 8 to 54 minutes after the module's apply (observed on
2026-12-16).

**Fix.** Wait, and read the coverage in GuardDuty's console (Runtime Monitoring, EKS clusters runtime coverage) or
with `aws guardduty list-coverage`. For an Unhealthy cluster, `ListCoverage` reports the reason as the resource's
`issue` ([CoverageResource][gd-coverage-resource]). Check that the cluster runs on EC2 instances or in EKS Auto Mode:
the agent doesn't support clusters on Fargate or with EKS Hybrid Nodes
([Prerequisites for Amazon EKS cluster support][gd-eks-prerequisites]).

**See** [Kubernetes](kubernetes.md).

## Security Hub's copy of a runtime finding has no container

**Cause.** The new Security Hub's OCSF copy of the runtime finding doesn't carry the workload type, the container's
name or its image (observed on 2026-12-16).

**Fix.** Read the finding from GuardDuty: `finding_info.uid` holds the GuardDuty finding's ARN, and `GetFindings`
returns the containers, each with its name and image.

**See** [As the new Security Hub returns it](kubernetes.md#as-the-new-security-hub-returns-it).

## EKS audit logs keep their status after `enable_eks_audit_logs` goes back to `null`

**Cause.** With `null`, the module stops managing the `EKS_AUDIT_LOGS` feature. Removing a detector feature from
Terraform changes nothing in GuardDuty, so the feature keeps the last status the module set.

**Fix.** Set `enable_eks_audit_logs` to `true` or `false`: the module then sets the feature.

**See** [`enable_eks_audit_logs`](configuration.md#enable_eks_audit_logs).

[gd-quotas]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_limits.html
[gd-organizations]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_organizations.html
[provider-50445]: https://github.com/hashicorp/terraform-provider-aws/issues/50445
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-ec2-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-ec2.html
[gd-runtime-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html
[gd-eks-coverage]: https://docs.aws.amazon.com/guardduty/latest/ug/eks-runtime-monitoring-coverage.html
[gd-coverage-resource]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_CoverageResource.html
[gd-eks-prerequisites]: https://docs.aws.amazon.com/guardduty/latest/ug/prereq-runtime-monitoring-eks-support.html
