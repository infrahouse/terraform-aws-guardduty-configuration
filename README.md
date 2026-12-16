# terraform-aws-guardduty-configuration

The module configures AWS GuardDuty threat detection service in a single region with comprehensive monitoring
capabilities.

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
- **Finding publishing frequency**: How often GuardDuty sends new observations of a finding to EventBridge and
  Security Hub, if you set it
- **Customizable Tags**: Apply custom tags to all created resources

## Usage

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"
}
```

[docs/configuration.md](docs/configuration.md) explains each input.

### Where findings go

The module sends no notification. GuardDuty keeps its findings for 90 days
([Processing GuardDuty findings with Amazon EventBridge][gd-eventbridge]). When AWS Security Hub CSPM is enabled in the
same account and Region, GuardDuty sends it every finding, a new one usually within five minutes
([Integrating with AWS Security Hub CSPM][gd-securityhub]).

### Upgrading from 0.3.0

- Releases after 0.3.0 require hashicorp/aws 6.70 or later; 0.3.0 allowed 5.56.
- `notifications_email` is gone, with the email notifications: remove it from the module call. The plan then destroys
  the 7 resources that sent them (the EventBridge rule `GuardDutyFindings` and its target, the SNS topic and its email
  subscription, and the IAM role, policy and attachment that let EventBridge publish to the topic), and changes
  nothing on the detector.
- Every input added after 0.3.0 defaults to what 0.3.0 did.

### Kubernetes on EC2

For EKS clusters whose nodes are EC2 instances: GuardDuty analyzes the clusters' audit logs, and installs and updates
its security agent on every cluster as an EKS add-on.

```hcl
module "guard_duty" {
  source  = "infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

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

### Check what a runtime finding names

With the agent on a cluster, GuardDuty reports `Backdoor:Runtime/C&CActivity.B!DNS` when a process queries a domain
associated with a known command and control server. AWS names `guarddutyc2activityb.com` as the domain to test it
with ([Runtime Monitoring finding types][gd-runtime-findings]). To check, in your own account, that the finding names
the pod, its container and its process:

1. With kubectl pointed at a cluster whose coverage status is Healthy in GuardDuty's console (Runtime Monitoring, EKS
   clusters runtime coverage: [Reviewing coverage statistics][gd-eks-coverage]), resolve the domain from a pod. This
   pod resolves it every 10 seconds for 15 minutes, then deletes itself:

   ```bash
   kubectl run guardduty-c2-test --rm -i --restart=Never --image=public.ecr.aws/docker/library/busybox:1.37.0 \
     -- sh -c 'for i in $(seq 90); do nslookup guarddutyc2activityb.com.; sleep 10; done'
   ```

2. Then, from a clone of this repository, with Python 3, boto3 and credentials of the account, run the check:

   ```bash
   python3 scripts/check_finding_shape.py --region us-west-2
   ```

The check reads the newest `Backdoor:Runtime/C&CActivity.B!DNS` finding for the domain through GuardDuty's API, and
prints each field, where the finding holds it, and its value. It needs `guardduty:ListDetectors`,
`guardduty:ListFindings` and `guardduty:GetFindings`. It exits with:

- 0 when the finding names the cluster, the node, the workload (name, namespace and type), the container (name and
  image), the process (name, executable path and PID) and the domain;
- 1 when it lacks one of them;
- 3 when the Region has no such finding;
- 4 when the Region has only `Backdoor:EC2/C&CActivity.B!DNS` for the domain, the finding from DNS logs that names the
  EC2 instance that queried it ([EC2 finding types][gd-ec2-findings]), and nothing below it;
- 5 when AWS answers with an error, such as missing credentials or a denied call.

In InfraHouse's test account the runtime finding came 2 minutes 40 seconds after the pod's first request (observed
on 2026-12-16). [docs/kubernetes.md](docs/kubernetes.md#what-the-runtime-finding-names) shows what it named.

[gd-runtime-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html
[gd-eks-coverage]: https://docs.aws.amazon.com/guardduty/latest/ug/eks-runtime-monitoring-coverage.html
[gd-ec2-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-ec2.html
[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-eks-addon-parameters]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty-configure-security-agent-eks-addon.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-eks-tags]: https://docs.aws.amazon.com/guardduty/latest/ug/managing-gdu-agent-eks-automatically.html
[gd-eventbridge]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html
[gd-securityhub]: https://docs.aws.amazon.com/guardduty/latest/ug/securityhub-integration.html

## Testing

The tests run in CI on every pull request: CI runs `make test`, the same as `make test-clean`. They run in
InfraHouse's standalone test account, an AWS account outside InfraHouse's organization, so no organization's GuardDuty
administrator owns a detector there. `TEST_ROLE` in the Makefile names the account's tester role. The tests assume it
from CI's role, so its session lasts one hour at most: no single Terraform run in the tests takes that long, and the
waits in Python use pytest-infrahouse's `boto3_session`, which renews its credentials.

`make test` runs three test files, in this order, and stops at the first failure, so a failure in the first two builds
no cluster:

1. `tests/test_check_finding_shape.py`: unit tests of the finding-shape check, `scripts/check_finding_shape.py`. They
   need no AWS.
2. `tests/test_module.py`. For each configuration (`defaults`, `kubernetes` and `inverted`) and each hashicorp/aws
   version (`6.70.0`, the oldest the module allows, and `~> 6.70`, the latest), one after another, the test:
   1. checks that the Region has no GuardDuty detector;
   2. applies `test_data/guardduty-configuration`;
   3. reads the detector with GuardDuty's API (`GetDetector`) and asserts the status of every feature and Runtime
      Monitoring agent setting the module manages, and the finding publishing frequency, against the inputs;
   4. checks that the module manages nothing but GuardDuty resources, and that a second plan has no changes;
   5. destroys it, and checks that the Region has no detector left.

   Then it checks that an invalid `finding_publishing_frequency` fails at plan.
3. `tests/test_finding_shape.py`, the finding-shape test. It proves that GuardDuty's finding from a pod names the pod,
   its container and its process:
   1. The `eks` fixture (`tests/conftest.py`, `test_data/eks`) builds an EKS cluster in the private subnets of
      pytest-infrahouse's `service_network`: Kubernetes 1.37, with a managed node group of two t3.medium nodes.
   2. The test checks that the Region has no detector, and applies the module with the `kubernetes` configuration
      ("Kubernetes on EC2" above) on the latest hashicorp/aws the module allows.
   3. It turns on the new Security Hub (`aws_securityhub_account_v2`, in `test_data/security-hub`).
   4. It waits until GuardDuty's `ListCoverage` reports the cluster `HEALTHY`, with every node covered.
   5. It runs a Deployment whose container resolves `guarddutyc2activityb.com` every 10 seconds, waits for the
      cluster's `Backdoor:Runtime/C&CActivity.B!DNS` finding, and runs the check on it. It asserts that the finding
      names the test's cluster, pod, namespace, container and image, and one of the cluster's nodes.
   6. It records the instance-only finding, `Backdoor:EC2/C&CActivity.B!DNS`, for the test domain on any node of the
      cluster, if GuardDuty has produced it. By default it doesn't wait for it.
   7. It reads the runtime finding through the new Security Hub's `GetFindingsV2`, and fails if it doesn't arrive
      within 30 minutes. It records which of the check's values Security Hub's finding holds, and where.
   8. It destroys what it made, and checks that the Region has no detector and no Security Hub. Then the fixtures
      destroy the cluster and the network.

   It prints the field tables of GuardDuty's finding and of Security Hub's. It writes its evidence as each step
   completes, to `--evidence-dir` or to a temporary directory whose path it prints: the findings as `GetFindings` and
   `GetFindingsV2` returned them, and `summary.json`, with the field tables, the timings and the versions. The
   evidence holds the account's resource IDs: keep it out of the repository.

In a run on 2026-12-16 the finding-shape test took 39 minutes: 15 minutes to build the network and the cluster, 9
until GuardDuty covered the cluster, 3 until the runtime finding, and 12 to tear down. `make test` adds about 4
minutes for the first two files. GuardDuty covered the cluster 8 to 30 minutes after the module's apply in the runs of
that day, and the test waits up to 60. The evidence runs took 61 minutes and, with the full 90-minute wait, 2 hours.

The test account allows 5 vCPUs of on-demand standard instances in us-west-2 (read 2026-12-15), and the cluster's two
t3.medium nodes take 4. GuardDuty allows one detector per account and Region, and the account has room for one
cluster, so:

- Don't run the tests while CI's test runs in the same account and Region.
- Never interrupt a running test: an interrupted teardown leaves a detector, a cluster or a VPC behind, and the next
  run fails on it. To remove what a test left, run `terraform destroy -var-file=terraform.tfvars` with the credentials
  the test used, in this order: in `test_data/security-hub` and `test_data/guardduty-configuration`, in `test_data/eks`,
  and in pytest-infrahouse's `data/service-network`, in the Python environment's `site-packages`.

### Run it yourself

With credentials that may assume `TEST_ROLE`:

```bash
make bootstrap
make test-clean
```

`make test-evidence` runs the check's unit tests and the finding-shape test for evidence: it also waits for the
instance-only finding, until 90 minutes after the pod's first DNS request (`INSTANCE_FINDING_WAIT`), and writes the
evidence to `EVIDENCE_DIR` if you set it:

```bash
make test-evidence EVIDENCE_DIR=/tmp/finding-shape-evidence
```

`make test-keep` keeps what the tests make, for debugging. GuardDuty allows one detector per account and Region, so
only one test can keep its resources: with all of them, the second configuration of `tests/test_module.py` fails on
the first one's detector. Give it the test to keep, for example the finding-shape test, and destroy what it kept
afterwards, as above:

```bash
make test-keep TESTS=tests/test_finding_shape.py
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
