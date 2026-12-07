output "resource_group_name" {
  description = "Provisioned Azure Resource Group name."
  value       = azurerm_resource_group.main.name
}

output "virtual_network_id" {
  description = "ID of the Azure Virtual Network."
  value       = azurerm_virtual_network.main.id
}

output "storage_account_name" {
  description = "Name of the TLS 1.2 enforced Azure Storage Account."
  value       = azurerm_storage_account.artifacts.name
}

output "key_vault_uri" {
  description = "URI of the RBAC-enabled Azure Key Vault."
  value       = azurerm_key_vault.main.vault_uri
}

output "container_app_environment_id" {
  description = "ID of the Azure Container Apps Environment."
  value       = azurerm_container_app_environment.main.id
}

output "gateway_fqdn" {
  description = "Public FQDN of the FastAPI edge gateway Container App."
  value       = azurerm_container_app.gateway_fastapi.ingress[0].fqdn
}
