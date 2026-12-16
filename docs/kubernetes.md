# Kubernetes

GuardDuty watches Kubernetes in two ways, and the module has an input for each:

- **EKS audit logs** (`enable_eks_audit_logs`, the `EKS_AUDIT_LOGS` feature). EKS Protection analyzes the audit logs of
  the account's EKS clusters, from a stream of GuardDuty's own: it needs no configuration in the cluster, and no EKS
  control plane logging ([EKS Protection][gd-eks-protection]).
- **Runtime Monitoring's agent on EKS** (`enable_eks_addon_management`, `RUNTIME_MONITORING`'s
  `EKS_ADDON_MANAGEMENT`). GuardDuty installs and updates its security agent on the clusters, which reports what
  happens on the nodes. The module always enables Runtime Monitoring itself; this input decides whether GuardDuty
  manages the agent on EKS.

Every fact below comes from AWS's documentation, linked where it is stated, except what InfraHouse's test observed,
which says so, with its date.

## Usage: Kubernetes on EC2

For EKS clusters whose nodes are EC2 instances:

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.4.0"

  enable_eks_audit_logs       = true
  enable_eks_addon_management = true

  # Optional: send updates of a finding every 15 minutes instead of every 6 hours.
  finding_publishing_frequency = "FIFTEEN_MINUTES"
}
```

`enable_ec2_agent_management` keeps its default, `true`. A node can then get two agents, one for EKS and one for EC2.
GuardDuty lets only one collect, the EKS agent when the EC2 agent is version 1.1.0 or later, and charges for one stream
of events. While both run, it may report duplicate findings
([Two security agents on same underlying host][gd-two-agents]).

## What EKS add-on management does to a cluster

- **Every cluster.** GuardDuty manages its agent on every EKS cluster in the account, including clusters created later,
  unless a cluster is tagged out (below) ([Deploying the security agent to Amazon EKS][gd-eks-agent]).
- **The add-on.** GuardDuty deploys the agent as the EKS add-on `aws-guardduty-agent`, and Amazon EKS deploys it to
  the cluster's nodes ([Deploying the security agent to Amazon EKS][gd-eks-agent]). The add-on collects runtime
  events (file access, process execution, network connections) from the nodes, and needs no IAM permissions
  ([Amazon EKS add-ons][eks-addons]).
- **On each node.** The agent runs as the DaemonSet `aws-guardduty-agent`. By default it requests 200m CPU and 256Mi
  memory, and is limited to 1000m and 1024Mi. GuardDuty sets these defaults when it manages the add-on, and you can
  change them ([Configure EKS add-on parameters][gd-eks-addon-parameters]).
- **Supported clusters.** EKS clusters on EC2 instances and EKS Auto Mode. Not clusters on Fargate, nor clusters with
  EKS Hybrid Nodes. Each agent version supports a range of Kubernetes versions
  ([Prerequisites for Amazon EKS cluster support][gd-eks-prerequisites]).
- **A VPC endpoint and a security group.** When you enable automated agent configuration, GuardDuty creates a VPC
  endpoint, and a security group associated with it, for the agent to reach GuardDuty. By default it deletes them
  only after you disable Runtime Monitoring ([Using IaC with automated agents][gd-iac]). The agent reaches GuardDuty
  either over a link-local address or through a VPC endpoint, `guardduty-data.<region>.amazonaws.com`: new
  enablements use link-local in the Regions that support it, a VPC that already has GuardDuty's endpoint keeps using
  it, and GuardDuty sets connectivity up in all the account's VPCs
  ([How the security agent connects to GuardDuty][gd-connectivity]).

## What the runtime finding names

GuardDuty's finding from DNS logs, `Backdoor:EC2/C&CActivity.B!DNS`, names the EC2 instance that queried the domain
([EC2 finding types][gd-ec2-findings]). On a node that runs many pods, that doesn't say which pod sent it. With
Runtime Monitoring's agent on the node, GuardDuty reports `Backdoor:Runtime/C&CActivity.B!DNS` when a process queries a
domain associated with a known command and control server, and names `guarddutyc2activityb.com` as the domain to test
it with ([Runtime Monitoring finding types][gd-runtime-findings]). A Runtime Monitoring finding may carry the Kubernetes
workload's name, type and namespace, the container's name and image, and the process's name, executable path and ID
([Finding details][gd-finding-details]).

Observed on 2026-12-16 in InfraHouse's test, `tests/test_finding_shape.py`. The cluster ran EKS 1.37 with the agent
add-on v1.17.4-eksbuild.2. A Deployment of one pod, in the namespace `finding-shape`, ran a busybox container that
resolved `guarddutyc2activityb.com.` every 10 seconds. GuardDuty created the runtime finding 2 minutes 40 seconds after
the first request. The finding-shape check read it from `GetFindings`; `KubernetesWorkloadDetails` stands for
`Resource.KubernetesDetails.KubernetesWorkloadDetails`:

| Field | Where the finding holds it | Value |
|---|---|---|
| cluster | `Resource.EksClusterDetails.Name` | `pytest-eks-b6722aa7` |
| node | `Resource.InstanceDetails.InstanceId` | the node's EC2 instance ID |
| workload name | `KubernetesWorkloadDetails.Name` | `c2-dns-84f75956b9-kxzb8` |
| workload namespace | `KubernetesWorkloadDetails.Namespace` | `finding-shape` |
| workload type | `KubernetesWorkloadDetails.Type` | `pods` |
| container name | `KubernetesWorkloadDetails.Containers[0].Name` | `resolver` |
| container image | `KubernetesWorkloadDetails.Containers[0].Image` | `public.ecr.aws/docker/library/busybox:1.37.0` |
| process name | `Service.RuntimeDetails.Process.Name` | `nslookup` |
| process executable path | `Service.RuntimeDetails.Process.ExecutablePath` | `/bin/nslookup` |
| process PID | `Service.RuntimeDetails.Process.Pid` | `6402` |
| domain | `Service.Action.DnsRequestAction.Domain` | `guarddutyc2activityb.com` |

Also observed in that finding:

- **The workload is the pod**, of type `pods`, not its Deployment; nothing in the finding names the Deployment.
  `KubernetesWorkloadDetails.Uid` has the pod's UID.
- **The container is in the workload's `Containers`.** The finding had no `Resource.ContainerDetails`.
- **The process** is named as it was started: busybox's `nslookup` link, `/bin/nslookup`. `Pid` is the process's ID
  on the node; `NamespacePid` has its ID in the container, and `Lineage` its parent, `sh`.
- **The title names only the instance:** "A Command & Control server domain name was queried by EC2 instance …". The
  pod, the container and the process are in the finding's details.

The instance-only finding, `Backdoor:EC2/C&CActivity.B!DNS`, came too, in two runs on 2026-12-16: about 3 minutes
after the pod's first request, once before the runtime finding and once after it. Both times it named the node that
ran both CoreDNS pods, not the pod's node. CoreDNS resolves names for the cluster's pods
([Manage CoreDNS][eks-coredns]), so the likely explanation, which the runs didn't show, is that CoreDNS passed the pod's
request on from its own node, and the DNS logs saw it come from there. On a cluster, that finding can name a node where
the workload doesn't run.

### As the new Security Hub returns it

The new Security Hub receives findings from GuardDuty, in OCSF ([What is AWS Security Hub?][sh-what-is]). In the same
test, with the new Security Hub turned on in the account and Region, `GetFindingsV2` returned the finding as an OCSF
"Detection Finding", processed 7 seconds after GuardDuty created it. Where it held the check's values, found by value
(observed 2026-12-16):

| Field | Where Security Hub's finding holds it |
|---|---|
| cluster | `resources[0].name` (type `AWS::EKS::Cluster`) |
| node | `resources[1].uid` (type `AWS::EC2::Instance`) |
| workload name | `resources[2].name` (type `AWS::Container::KubernetesWorkload`) |
| workload namespace | `resources[2].namespace` |
| workload type | not carried |
| container name | not carried |
| container image | not carried |
| process name | `evidences[0].actor.process.name` |
| process executable path | `evidences[0].actor.process.file.path` |
| process PID | `evidences[0].actor.process.pid` |
| domain | `evidences[1].query.hostname` |

To get the container and its image back, read the finding from GuardDuty. Security Hub's copy holds the GuardDuty
finding's ARN in `finding_info.uid`, `arn:aws:guardduty:<region>:<account>:detector/<detector-id>/finding/<finding-id>`,
and its ID in `finding_info.uid_alt` (observed in each of three runs of the test on 2026-12-16).
`guardduty:GetFindings` with that detector ID and finding ID, in the finding's account and Region, returns
`Resource.KubernetesDetails.KubernetesWorkloadDetails.Containers`, each entry with the container's `Name` and `Image`
([GetFindings][gd-get-findings], [Container][gd-container]). As the activity repeats, GuardDuty updates the finding
with the latest details, so `GetFindings` returns the latest occurrence ([Finding aggregation][gd-aggregation]): in two
of the three runs, the process PID in Security Hub's copy differed from an earlier `GetFindings` read, which had a lower
count (observed on 2026-12-16). GuardDuty also sends each finding to EventBridge, with the finding's JSON, whose fields
`GetFindings` documents, as the event's `detail`
([Processing GuardDuty findings with Amazon EventBridge][gd-eventbridge]).

In each of the three runs, Security Hub's copy listed `container` in `metadata.profiles`, and had no `container`
object (observed on 2026-12-16). `container` is OCSF's container profile, which adds a `container` attribute of type
Container ([OCSF 1.8.0 container profile][ocsf-container]). A Container object has the container's `name` and `image`
([OCSF 1.8.0 Container object][ocsf-container-object]).

### Check it in your account

1. With kubectl pointed at a cluster whose coverage status is Healthy in GuardDuty's console (Runtime Monitoring, EKS
   clusters runtime coverage: [Reviewing coverage statistics][gd-eks-coverage]), resolve the test domain from a pod.
   This pod resolves it every 10 seconds for 15 minutes, then deletes itself:

    ```bash
    kubectl run guardduty-c2-test --rm -i --restart=Never --image=public.ecr.aws/docker/library/busybox:1.37.0 \
      -- sh -c 'for i in $(seq 90); do nslookup guarddutyc2activityb.com.; sleep 10; done'
    ```

2. Then, from a clone of the [module's repository][repository], with Python 3, boto3 and credentials of the account, run
   the check:

    ```bash
    python3 scripts/check_finding_shape.py --region us-west-2
    ```

The check reads the newest `Backdoor:Runtime/C&CActivity.B!DNS` finding for the domain through GuardDuty's API, and
prints the first table above for it. It needs `guardduty:ListDetectors`, `guardduty:ListFindings` and
`guardduty:GetFindings`. It exits with 0 when the finding names every field of that table, 1 when it lacks one, 3 when
the Region has no such finding, 4 when the Region has only `Backdoor:EC2/C&CActivity.B!DNS` for the domain, and 5 when
AWS answers with an error, such as missing credentials or a denied call.

## Limit the agent to chosen clusters

GuardDuty reads the tag `GuardDutyManaged` on each EKS cluster
([Managing security agent automatically for Amazon EKS resources][gd-eks-tags]):

- **Leave some clusters out (exclusion tag).** Set `enable_eks_addon_management = true`, and tag each cluster to leave
  out `GuardDutyManaged = false`. Tag them before you turn the input on: otherwise GuardDuty deploys the agent to them
  too. On a cluster that already has the agent, the tag stops GuardDuty's updates but leaves the agent there, and
  GuardDuty keeps receiving its events; remove the add-on to stop them.
- **Monitor only chosen clusters (inclusion tag).** Leave `enable_eks_addon_management = false`, with Runtime
  Monitoring on, as the module keeps it, and tag each cluster to monitor `GuardDutyManaged = true`. GuardDuty manages
  the agent on those clusters only.

For example, on a cluster that the agent must leave out:

```hcl
resource "aws_eks_cluster" "batch" {
  # ...
  tags = {
    GuardDutyManaged = "false"
  }
}
```

Whoever can change the tag decides what GuardDuty monitors. AWS recommends controlling who can change it, with IAM
policies or, in an organization, service control policies
([Deploying the security agent to Amazon EKS][gd-eks-agent]).

## Teardown

- **Turning the agent management off** (`enable_eks_addon_management = false`) doesn't remove the agent from the
  clusters: GuardDuty stops updating it, keeps receiving its events, and doesn't delete the VPC endpoint
  ([Disabling, uninstalling, and resource cleanup][gd-cleanup]). Remove the add-on yourself; removing it leaves the
  namespace `amazon-guardduty`, which you delete separately
  ([Cleaning up security agent resources][gd-cleanup-resources]).
- **Destroying a VPC the agent used.** GuardDuty deletes the VPC endpoint and the security group it created (both
  tagged `GuardDutyManaged:true`), and the agent on EKS clusters, when Runtime Monitoring is disabled
  ([Disabling, uninstalling, and resource cleanup][gd-cleanup]). Until then, the endpoint keeps the VPC's subnets from
  being deleted, and `terraform destroy` of the VPC fails with `DependencyViolation`
  ([Using IaC with automated agents][gd-iac]). So, before you destroy a VPC that the agent used, either:
    - disable Runtime Monitoring. The module keeps it enabled, so turn it off in GuardDuty's console (Runtime
      Monitoring, Configuration) or with the `UpdateDetector` API; a later apply of the module enables it again; or
    - destroy the VPC with hashicorp/aws 6.43.0 or later, which finds and removes the VPC endpoints and security
      groups GuardDuty manages during `terraform destroy` ([Using IaC with automated agents][gd-iac]).
- **Owning the endpoint instead.** If your Terraform creates the VPC endpoint, with its security group, before you
  turn agent management on, GuardDuty uses it and doesn't create its own ([Using IaC with automated agents][gd-iac]).

AWS's documentation names disabling Runtime Monitoring as what removes GuardDuty's endpoint and security group. It
doesn't say that deleting the detector, which is what destroying this module does, removes them.

[gd-eks-protection]: https://docs.aws.amazon.com/guardduty/latest/ug/kubernetes-protection.html
[gd-two-agents]: https://docs.aws.amazon.com/guardduty/latest/ug/two-security-agents-installed-on-ec2-node.html
[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[eks-addons]: https://docs.aws.amazon.com/eks/latest/userguide/workloads-add-ons-available-eks.html
[gd-eks-addon-parameters]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty-configure-security-agent-eks-addon.html
[gd-cleanup-resources]: https://docs.aws.amazon.com/guardduty/latest/ug/clean-up-guardduty-agent-resources-process.html
[gd-eks-prerequisites]: https://docs.aws.amazon.com/guardduty/latest/ug/prereq-runtime-monitoring-eks-support.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-connectivity]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-connectivity.html
[gd-eks-tags]: https://docs.aws.amazon.com/guardduty/latest/ug/managing-gdu-agent-eks-automatically.html
[gd-cleanup]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-resource-clean-up.html
[gd-runtime-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html
[gd-ec2-findings]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-ec2.html
[gd-eks-coverage]: https://docs.aws.amazon.com/guardduty/latest/ug/eks-runtime-monitoring-coverage.html
[eks-coredns]: https://docs.aws.amazon.com/eks/latest/userguide/managing-coredns.html
[gd-finding-details]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings-summary.html
[sh-what-is]: https://docs.aws.amazon.com/securityhub/latest/userguide/what-is-securityhub-v2.html
[gd-get-findings]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_GetFindings.html
[gd-container]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_Container.html
[gd-aggregation]: https://docs.aws.amazon.com/guardduty/latest/ug/finding-aggregation.html
[gd-eventbridge]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html
[ocsf-container]: https://schema.ocsf.io/1.8.0/profiles/container
[ocsf-container-object]: https://schema.ocsf.io/1.8.0/objects/container
[repository]: https://github.com/infrahouse/terraform-aws-guardduty-configuration
