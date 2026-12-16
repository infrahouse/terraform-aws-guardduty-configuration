output "cluster_name" {
  description = "Name of the EKS cluster"
  value       = aws_eks_cluster.this.name
}

output "cluster_arn" {
  description = "ARN of the EKS cluster"
  value       = aws_eks_cluster.this.arn
}

output "cluster_endpoint" {
  description = "URL of the cluster's Kubernetes API"
  value       = aws_eks_cluster.this.endpoint
}

output "cluster_certificate_authority_data" {
  description = "Base64-encoded certificate of the CA that signs the Kubernetes API's certificate"
  value       = aws_eks_cluster.this.certificate_authority[0].data
}

output "kubernetes_version" {
  description = "Kubernetes version of the cluster"
  value       = aws_eks_cluster.this.version
}

output "platform_version" {
  description = "EKS platform version of the cluster"
  value       = aws_eks_cluster.this.platform_version
}

output "node_group_name" {
  description = "Name of the managed node group"
  value       = aws_eks_node_group.this.node_group_name
}

output "node_role_arn" {
  description = "ARN of the IAM role of the nodes"
  value       = aws_iam_role.nodes.arn
}

output "node_instance_type" {
  description = "EC2 instance type of the nodes"
  value       = var.node_instance_type
}

output "node_count" {
  description = "Number of nodes in the managed node group"
  value       = var.node_count
}
