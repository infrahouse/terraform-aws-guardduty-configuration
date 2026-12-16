# Kubernetes

GuardDuty watches Kubernetes in two ways, and the module has an input for each:

- **EKS audit logs** (`enable_eks_audit_logs`, the `EKS_AUDIT_LOGS` feature). EKS Protection analyzes the audit logs of
  the account's EKS clusters, from a stream of GuardDuty's own: it needs no configuration in the cluster, and no EKS
  control plane logging ([EKS Protection][gd-eks-protection]).
- **Runtime Monitoring's agent on EKS** (`enable_eks_addon_management`, `RUNTIME_MONITORING`'s
  `EKS_ADDON_MANAGEMENT`). GuardDuty installs and updates its security agent on the clusters, which reports what
  happens on the nodes. The module always enables Runtime Monitoring itself; this input decides whether GuardDuty
  manages the agent on EKS.

Every fact below comes from AWS's documentation, linked where it is stated.

## Usage: Kubernetes on EC2

For EKS clusters whose nodes are EC2 instances:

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
  change them ([Configure EKS add-on parameters][gd-eks-addon-parameters]). It lives in the namespace
  `amazon-guardduty` ([Cleaning up security agent resources][gd-cleanup-resources]).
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
