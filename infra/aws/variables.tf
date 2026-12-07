variable "project_name" {
  description = "Short identifier used to name and tag AWS infrastructure resources."
  type        = string
  default     = "cloud-native-ms"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "Target AWS region for regional resources."
  type        = string
  default     = "us-east-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the primary application VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "public_subnet_cidrs" {
  description = "CIDR blocks for public ingress subnets across two availability zones."
  type        = list(string)
  default     = ["10.20.1.0/24", "10.20.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "CIDR blocks for private microservice/cache subnets across two availability zones."
  type        = list(string)
  default     = ["10.20.11.0/24", "10.20.12.0/24"]
}

variable "availability_zones" {
  description = "Availability zones aligned with public and private subnet lists."
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "instance_type" {
  description = "EC2 instance type for the container compute host."
  type        = string
  default     = "t3.small"
}

variable "ami_id" {
  description = "Amazon Linux 2023 AMI ID for the target region."
  type        = string
  default     = "ami-0c101f26f147fa7fd"
}

variable "allowed_ingress_cidrs" {
  description = "CIDR blocks permitted to reach the FastAPI gateway HTTP port."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "artifact_bucket_suffix" {
  description = "Unique suffix appended to the encrypted S3 artifact and log bucket name."
  type        = string
  default     = "001"
}
