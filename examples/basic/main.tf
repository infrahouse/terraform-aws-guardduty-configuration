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
  region = var.region
}

# GuardDuty in one account and Region, with the module's defaults.
module "guard_duty" {
  source  = "registry.infrahouse.com/infrahouse/guardduty-configuration/aws"
  version = "0.3.0"
}
