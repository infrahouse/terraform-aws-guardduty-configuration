# Architecture

![Diagram of what the module configures. Your Terraform calls the module in one AWS account and Region. The module
creates one GuardDuty detector. CloudTrail management events, VPC Flow Logs and DNS query logs are part of every
detector. The module turns on S3 data events, EBS malware protection, RDS login events and Lambda network logs.
enable_eks_audit_logs sets EKS audit logs. Runtime Monitoring is always on, and three inputs choose whether GuardDuty
manages its agent on EC2 instances, EKS clusters and ECS Fargate tasks. Findings go to GuardDuty, EventBridge and
Security Hub.](assets/architecture.svg)

`docs/assets/architecture.py` draws the diagram, with Python's standard library only. Change the script, never the
SVG: `python docs/assets/architecture.py` writes it, and `--check` fails when the two differ.

## What the module creates

The module creates GuardDuty resources only, in the provider's Region: the module's test asserts that it manages
nothing else.

- `aws_guardduty_detector.main`, always: the detector, enabled, with its tags, and with
  `finding_publishing_frequency` when that input is set.
- `aws_guardduty_detector_feature.enabled`, always, one for each of `S3_DATA_EVENTS`, `EBS_MALWARE_PROTECTION`,
  `RDS_LOGIN_EVENTS` and `LAMBDA_NETWORK_LOGS`: the feature, enabled.
- `aws_guardduty_detector_feature.eks_audit_logs`, when `enable_eks_audit_logs` isn't `null`: `EKS_AUDIT_LOGS`,
  enabled or disabled.
- `aws_guardduty_detector_feature.RUNTIME_MONITORING`, always: `RUNTIME_MONITORING`, enabled, and its three agent
  settings, `EC2_AGENT_MANAGEMENT`, `EKS_ADDON_MANAGEMENT` and `ECS_FARGATE_AGENT_MANAGEMENT`.

With the defaults, that is 6 resources; with `enable_eks_audit_logs` set, 7. GuardDuty sets the features and
additional configurations the module doesn't declare, such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`.
[Configuration](configuration.md) explains each input.

## What is part of every detector

GuardDuty analyzes its foundational data sources, AWS CloudTrail management events, VPC Flow Logs and Route53 Resolver
DNS query logs, with no setting to turn on ([GuardDuty foundational data sources][gd-data-sources]). The module has no
input for them.

## Where findings go

The module sends no notification. GuardDuty keeps its findings for 90 days
([Processing GuardDuty findings with Amazon EventBridge][gd-eventbridge]), and sends them on:

- **To Amazon EventBridge.** GuardDuty sends a new finding to EventBridge in near real time, and later occurrences of
  a finding every six hours by default, or every 15 minutes or every hour, as `finding_publishing_frequency` sets
  ([Processing GuardDuty findings with Amazon EventBridge][gd-eventbridge]). An AWS service's events go to the
  account's default event bus ([Events from AWS services][eb-service-event]).
- **To AWS Security Hub CSPM.** When AWS Security Hub CSPM is enabled in the same account and Region, GuardDuty sends
  it every finding, a new one usually within five minutes ([Integrating with AWS Security Hub CSPM][gd-securityhub]).
- **To the new Security Hub.** It receives findings from GuardDuty, in OCSF ([What is AWS Security Hub?][sh-what-is]).
  In InfraHouse's test, it processed a runtime finding 7 seconds after GuardDuty created it (observed on 2026-12-16).
  Its copy of a runtime finding lacks the container: [Kubernetes](kubernetes.md#as-the-new-security-hub-returns-it)
  says what it carries, and how to get the container back.

## What GuardDuty creates once an agent input is on

Runtime Monitoring is always on. Each of its three agent inputs tells GuardDuty to install and update its security
agent on one kind of resource, and GuardDuty creates what the agent needs. None of it is in the module's Terraform
state.

- **EC2 instances** (`enable_ec2_agent_management`, on by default). GuardDuty installs and updates the agent on the
  account's SSM-managed EC2 instances, through one SSM association it creates
  ([Deploying the security agent to Amazon EC2][gd-ec2-agent]).
- **EKS clusters** (`enable_eks_addon_management`). GuardDuty deploys its agent as the EKS add-on
  `aws-guardduty-agent` to every EKS cluster in the account and Region, and Amazon EKS deploys it to the cluster's
  nodes ([Deploying the security agent to Amazon EKS][gd-eks-agent]). [Kubernetes](kubernetes.md) says what the add-on
  does to a cluster.
- **ECS Fargate tasks** (`enable_ecs_fargate_agent_management`). GuardDuty attaches a sidecar container with the agent
  to each new Fargate task ([Deploying the security agent to Amazon ECS on Fargate][gd-fargate-agent]).
- **A VPC endpoint and a security group.** When automated agent configuration is on for a resource type, GuardDuty
  creates a VPC endpoint, and a security group for it, for the agent to reach GuardDuty, and deletes them only after
  Runtime Monitoring is disabled ([Using IaC with automated agents][gd-iac]). How the agent connects depends on the
  Region and the VPC ([How the security agent connects to GuardDuty][gd-connectivity]).

A resource tagged `GuardDutyManaged = false` is left out. With an input off, GuardDuty manages the agent only on the
resources tagged `GuardDutyManaged = true`. Turning an input off doesn't remove the agents already installed
([Disabling, uninstalling, and resource cleanup][gd-cleanup]); [Teardown](kubernetes.md#teardown) says how to remove
them, and what keeps a VPC from being destroyed.

[gd-data-sources]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_data-sources.html
[gd-eventbridge]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html
[eb-service-event]: https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-service-event.html
[gd-securityhub]: https://docs.aws.amazon.com/guardduty/latest/ug/securityhub-integration.html
[sh-what-is]: https://docs.aws.amazon.com/securityhub/latest/userguide/what-is-securityhub-v2.html
[gd-ec2-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-ec2.html
[gd-eks-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
[gd-fargate-agent]: https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-ecs-fargate.html
[gd-iac]: https://docs.aws.amazon.com/guardduty/latest/ug/using-iac-with-gdu-automated-agents-runtime-monitoring.html
[gd-connectivity]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-connectivity.html
[gd-cleanup]: https://docs.aws.amazon.com/guardduty/latest/ug/runtime-monitoring-agent-resource-clean-up.html
