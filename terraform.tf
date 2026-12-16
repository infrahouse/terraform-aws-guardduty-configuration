terraform {
  required_version = "~> 1.5"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # 6.70.0 is the first release that doesn't plan a change on every run when GuardDuty reports an
      # additional configuration the module doesn't declare, such as RDS_DATA_RISK under RDS_LOGIN_EVENTS.
      version = ">= 6.70, < 7.0"
    }
  }
}
