# Getting started

## Prerequisites

- **Terraform and the AWS provider.** The module requires Terraform `~> 1.5` and hashicorp/aws `>= 6.70, < 7.0`, in
  its `terraform.tf`. Older providers plan a change on every run once GuardDuty reports a setting the module doesn't
  declare ([Configuration](configuration.md)).
- **An account and Region with no GuardDuty detector yet.** GuardDuty allows one detector per account and Region, and
  the quota can't be raised ([GuardDuty quotas][gd-quotas]). The module creates the detector. Importing an existing
  detector into the module isn't covered by the module's tests yet. To list the Region's detectors
  ([ListDetectors][gd-list-detectors]):

    ```bash
    aws guardduty list-detectors --region us-west-2
    ```

    An empty `DetectorIds` means the Region has none.
- **Credentials** for the account that may create a GuardDuty detector and its features.

The module manages one account's detector. In an AWS Organization, a delegated GuardDuty administrator can enable
GuardDuty in member accounts and manage their detectors ([GuardDuty with AWS Organizations][gd-organizations]): the
module isn't for that setup.

## First deployment

A root module with the module's defaults, and its detector's ID as an output:

```hcl
terraform {
  required_version = "~> 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.70"
    }
  }
}

provider "aws" {
  region = "us-west-2"
}

module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.4.0"
}

output "detector_id" {
  value = module.guard_duty.detector_id
}
```

[examples/basic][example-basic] is the same root, with the Region as a variable. Initialize it and plan:

```bash
terraform init
terraform plan
```

The plan creates the detector and its features, 6 resources:

```text
  # module.guard_duty.aws_guardduty_detector.main will be created
  # module.guard_duty.aws_guardduty_detector_feature.RUNTIME_MONITORING will be created
  # module.guard_duty.aws_guardduty_detector_feature.enabled["EBS_MALWARE_PROTECTION"] will be created
  # module.guard_duty.aws_guardduty_detector_feature.enabled["LAMBDA_NETWORK_LOGS"] will be created
  # module.guard_duty.aws_guardduty_detector_feature.enabled["RDS_LOGIN_EVENTS"] will be created
  # module.guard_duty.aws_guardduty_detector_feature.enabled["S3_DATA_EVENTS"] will be created

Plan: 6 to add, 0 to change, 0 to destroy.
```

It has no `EKS_AUDIT_LOGS` feature, and the detector's `finding_publishing_frequency` is known only after the apply:
with `enable_eks_audit_logs` and `finding_publishing_frequency` at `null`, GuardDuty sets them. Then apply it:

```bash
terraform apply
```

## See the result in GuardDuty

Read the detector back with GuardDuty's API ([GetDetector][gd-get-detector]):

```bash
aws guardduty get-detector --region us-west-2 --detector-id "$(terraform output -raw detector_id)"
```

`Status` is `ENABLED`. `Features` lists each feature with its status, the module's and those GuardDuty sets itself,
such as `RDS_DATA_RISK` under `RDS_LOGIN_EVENTS`. On a new detector, GuardDuty sets `EKS_AUDIT_LOGS` to `ENABLED` and
`FindingPublishingFrequency` to `SIX_HOURS`: the module's test asserts both on every run.

GuardDuty starts monitoring the Region once it is enabled ([Setting up GuardDuty][gd-settingup]). Its findings are in
GuardDuty's console and API, and go to EventBridge and Security Hub: see
[Where findings go](architecture.md#where-findings-go).

## Cover another Region

GuardDuty is a Regional service, and AWS recommends enabling it in all supported Regions
([Setting up GuardDuty][gd-settingup]). The module manages the detector of its provider's Region, so call it once for
each Region, with that Region's provider. Each Region must have no detector before its apply.

```hcl
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
}

module "guard_duty_us_east_1" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.4.0"

  providers = {
    aws = aws.us_east_1
  }
}
```

## Next steps

- [Configuration](configuration.md): every input and output.
- [Kubernetes](kubernetes.md): before you turn GuardDuty's EKS add-on on.
- [Examples](examples.md): patterns for chosen clusters, chosen instances and other Regions.

[gd-quotas]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_limits.html
[gd-list-detectors]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_ListDetectors.html
[gd-get-detector]: https://docs.aws.amazon.com/guardduty/latest/APIReference/API_GetDetector.html
[gd-organizations]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_organizations.html
[gd-settingup]: https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_settingup.html
[example-basic]: https://github.com/infrahouse/terraform-aws-guardduty-configuration/tree/main/examples/basic
