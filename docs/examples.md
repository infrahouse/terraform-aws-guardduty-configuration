# Examples

Two complete root modules are in [examples/][examples-dir] in the repository. Each has a README that says what it
creates, what it needs, how to apply it and how to remove it. The test suite runs `terraform init` and
`terraform validate` on each against the module's checkout.

## Basic: the module's defaults

[examples/basic][example-basic] calls the module with no input:

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"
}
```

Use it in an account without EKS clusters for GuardDuty's agent, or to start from GuardDuty's own settings. The
module turns on its four features and Runtime Monitoring, and GuardDuty manages its agent on the account's SSM-managed
EC2 instances. EKS audit logs and the finding publishing frequency stay as GuardDuty sets them on a new detector:
enabled, and `SIX_HOURS`.

## Kubernetes on EC2

[examples/kubernetes][example-kubernetes] turns on EKS audit logs and GuardDuty's EKS add-on:

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  enable_eks_audit_logs       = true
  enable_eks_addon_management = true

  # Optional: send updates of a finding every 15 minutes instead of every 6 hours.
  finding_publishing_frequency = "FIFTEEN_MINUTES"
}
```

Use it for EKS clusters whose nodes are EC2 instances, when GuardDuty should put its agent on every cluster in the
account and Region. Tag the clusters to leave out before the apply, and read [Kubernetes](kubernetes.md) first: it
says what the add-on does to a cluster and how to tear down.

## Patterns

Each pattern below is a change to one of the two examples.

### Leave some clusters out

Keep `enable_eks_addon_management = true`, and tag each cluster to leave out `GuardDutyManaged = false` before the
apply ([Limit the agent to chosen clusters](kubernetes.md#limit-the-agent-to-chosen-clusters)):

```hcl
resource "aws_eks_cluster" "batch" {
  # ...
  tags = {
    GuardDutyManaged = "false"
  }
}
```

### Monitor only chosen clusters

Leave `enable_eks_addon_management` at its default, `false`, and tag each cluster to monitor
`GuardDutyManaged = true`. GuardDuty manages the agent on those clusters only
([Limit the agent to chosen clusters](kubernetes.md#limit-the-agent-to-chosen-clusters)):

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  # enable_eks_addon_management stays at its default, false.
}

resource "aws_eks_cluster" "payments" {
  # ...
  tags = {
    GuardDutyManaged = "true"
  }
}
```

### Monitor only chosen EC2 instances

Turn the EC2 agent management off, and tag each instance to monitor `GuardDutyManaged = true`: with an agent input
off, GuardDuty manages the agent only on the resources tagged so
([Runtime Monitoring's agents](configuration.md#runtime-monitorings-agents)):

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  enable_ec2_agent_management = false
}
```

### ECS Fargate tasks

GuardDuty adds a sidecar container with the agent to each new Fargate task of the account's ECS clusters, except in
clusters tagged `GuardDutyManaged = false` ([Runtime Monitoring's agents](configuration.md#runtime-monitorings-agents)):

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  enable_ecs_fargate_agent_management = true
}
```

### Another Region

Call the module once for each Region, with that Region's provider
([Cover another Region](getting-started.md#cover-another-region)):

```hcl
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
}

module "guard_duty_us_east_1" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  providers = {
    aws = aws.us_east_1
  }
}
```

### Tags on the detector

`tags` go on the detector, with the module's own `created_by_module` and `module_version`:

```hcl
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"

  tags = {
    environment = "production"
  }
}
```

[examples-dir]: https://github.com/infrahouse/terraform-aws-guardduty-configuration/tree/main/examples
[example-basic]: https://github.com/infrahouse/terraform-aws-guardduty-configuration/tree/main/examples/basic
[example-kubernetes]: https://github.com/infrahouse/terraform-aws-guardduty-configuration/tree/main/examples/kubernetes
