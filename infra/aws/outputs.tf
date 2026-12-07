output "vpc_id" {
  description = "ID of the provisioned AWS VPC."
  value       = aws_vpc.main.id
}

output "public_subnet_ids" {
  description = "IDs of the public ingress subnets."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "IDs of the private microservice subnets."
  value       = aws_subnet.private[*].id
}

output "artifact_bucket_name" {
  description = "Encrypted S3 bucket name for artifacts and logs."
  value       = aws_s3_bucket.artifacts.bucket
}

output "iam_role_arn" {
  description = "ARN of the least-privilege EC2 service host IAM role."
  value       = aws_iam_role.service_host.arn
}

output "compute_instance_id" {
  description = "ID of the bootstrapped EC2 container compute host."
  value       = aws_instance.compute_host.id
}

output "ecs_cluster_arn" {
  description = "ARN of the provisioned ECS cluster."
  value       = aws_ecs_cluster.main.arn
}
