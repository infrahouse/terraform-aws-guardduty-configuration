variable "region" {
  description = "AWS region where the EKS cluster will be created"
  type        = string
  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.region))
    error_message = "Region must be a valid AWS region (e.g., us-east-1, eu-west-2)."
  }
}

variable "role_arn" {
  description = "Optional IAM role ARN to assume for resource creation. Used for cross-account testing."
  type        = string
  default     = null
  validation {
    condition     = var.role_arn == null ? true : can(regex("^arn:aws:iam::[0-9]{12}:role/", var.role_arn))
    error_message = "role_arn must be a valid IAM role ARN or null."
  }
}

variable "environment" {
  description = "Environment name for resource tagging"
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.environment))
    error_message = "Environment must contain only lowercase letters, numbers, and hyphens."
  }
}

variable "calling_test" {
  description = "Name of the calling test file for resource tagging and tracking"
  type        = string
}

variable "subnet_private_ids" {
  description = <<-EOT
    Private subnet IDs for the cluster's network interfaces and its nodes.
    EKS requires subnets in at least two availability zones. The nodes reach the internet through the
    subnets' NAT gateway, to pull images.
  EOT
  type        = list(string)
  validation {
    condition     = length(var.subnet_private_ids) >= 2
    error_message = "EKS needs subnets in 2 or more availability zones. Got ${length(var.subnet_private_ids)} subnets."
  }
}

variable "cluster_name_prefix" {
  description = "Prefix of the cluster's name. A random suffix makes the name unique in the account and region."
  type        = string
  default     = "pytest-eks"
  validation {
    condition     = can(regex("^[a-zA-Z][a-zA-Z0-9-]{0,80}$", var.cluster_name_prefix))
    error_message = "cluster_name_prefix must start with a letter and contain only letters, numbers, and hyphens."
  }
}

variable "kubernetes_version" {
  description = <<-EOT
    Kubernetes version of the cluster and its nodes, pinned so that every run builds the same cluster.
    In us-west-2 on 2026-12-15, EKS offered 1.35, 1.36 and 1.37 in standard support, with 1.37 the
    default (DescribeClusterVersions).
  EOT
  type        = string
  default     = "1.37"
  validation {
    condition     = can(regex("^1\\.[0-9]+$", var.kubernetes_version))
    error_message = "kubernetes_version must be a minor version such as 1.37. Got: ${var.kubernetes_version}"
  }
}

variable "node_instance_type" {
  description = <<-EOT
    EC2 instance type of the nodes: on-demand, from the standard families (A, C, D, H, I, M, R, T, Z).
    t3.medium has 2 vCPUs. With node_count = 2 the nodes total 4 vCPUs: the test account (784892938768)
    allows 5 vCPUs of on-demand standard instances in us-west-2 (read 2026-12-15).
  EOT
  type        = string
  default     = "t3.medium"
}

variable "node_count" {
  description = <<-EOT
    Number of nodes in the managed node group: its desired, minimum and maximum size.
    node_count times the vCPUs of node_instance_type must stay within the account's quota of on-demand
    standard instances: 2 nodes of t3.medium total 4 vCPUs, and the test account (784892938768) allows 5
    in us-west-2 (read 2026-12-15).
  EOT
  type        = number
  default     = 2
  validation {
    condition     = var.node_count >= 1 && var.node_count <= 10
    error_message = "node_count must be between 1 and 10. Got: ${var.node_count}"
  }
}

variable "public_access_cidrs" {
  description = <<-EOT
    CIDR blocks that may reach the cluster's public API endpoint. The Kubernetes API still requires an
    IAM principal that has an EKS access entry. The nodes reach the API through the private endpoint.
  EOT
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
