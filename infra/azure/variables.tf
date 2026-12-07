variable "project_name" {
  description = "Short alphanumeric prefix for Azure resources."
  type        = string
  default     = "cloudnativems"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "dev"
}

variable "location" {
  description = "Azure region for all provisioned resources."
  type        = string
  default     = "eastus2"
}

variable "tenant_id" {
  description = "Microsoft Entra ID tenant UUID for Key Vault configuration."
  type        = string
  default     = "00000000-0000-0000-0000-000000000000"
}

variable "vnet_cidr" {
  description = "Address space for the Azure Virtual Network."
  type        = string
  default     = "10.30.0.0/16"
}

variable "subnet_cidr" {
  description = "CIDR prefix (/23 or larger) for the Container Apps infrastructure subnet."
  type        = string
  default     = "10.30.0.0/23"
}

variable "storage_suffix" {
  description = "Globally unique alphanumeric suffix for the Storage Account name."
  type        = string
  default     = "001"
}

variable "gateway_image" {
  description = "Container image URI for the Python FastAPI gateway microservice."
  type        = string
  default     = "ghcr.io/leolakshman/gateway-fastapi:latest"
}

variable "orders_image" {
  description = "Container image URI for the C# .NET orders microservice."
  type        = string
  default     = "ghcr.io/leolakshman/orders-dotnet:latest"
}
