targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the environment used for resource naming')
param environmentName string

@minLength(1)
@description('Primary location for all resources')
@metadata({
  azd: {
    type: 'location'
  }
})
param location string

@description('Id of the user or app to assign application roles')
param principalId string = ''

// OpenAI configuration
@description('Location for OpenAI resources')
@allowed([
  'eastus'
  'eastus2'
  'westus'
  'westus3'
  'swedencentral'
  'northcentralus'
  'southcentralus'
  'canadaeast'
  'uksouth'
])
@metadata({
  azd: {
    type: 'location'
  }
})
param openAiLocation string = 'eastus2'

param chatGptModelName string = 'gpt-4o'
param chatGptDeploymentName string = 'gpt-4o'
param chatGptDeploymentVersion string = '2024-08-06'
param chatGptDeploymentCapacity int = 30

var abbrs = loadJsonContent('./abbreviations.json')
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var tags = { 'azd-env-name': environmentName }

// Resource Group
resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: '${abbrs.resourcesResourceGroups}${environmentName}'
  location: location
  tags: tags
}

// Monitoring (Log Analytics + Application Insights)
module monitoring 'core/monitor/monitoring.bicep' = {
  name: 'monitoring'
  scope: rg
  params: {
    location: location
    tags: tags
    logAnalyticsName: '${abbrs.operationalInsightsWorkspaces}${resourceToken}'
    applicationInsightsName: '${abbrs.insightsComponents}${resourceToken}'
  }
}

// Storage Account for Functions
module storage 'core/storage/storage-account.bicep' = {
  name: 'storage'
  scope: rg
  params: {
    name: '${abbrs.storageStorageAccounts}${resourceToken}'
    location: location
    tags: tags
  }
}

// Azure OpenAI Service
module openAi 'core/ai/ai-services.bicep' = {
  name: 'openai'
  scope: rg
  params: {
    name: '${abbrs.cognitiveServicesAccounts}${resourceToken}'
    location: openAiLocation
    tags: tags
    logAnalyticsWorkspaceId: monitoring.outputs.logAnalyticsId
    deployments: [
      {
        name: chatGptDeploymentName
        model: {
          format: 'OpenAI'
          name: chatGptModelName
          version: chatGptDeploymentVersion
        }
        sku: {
          name: 'Standard'
          capacity: chatGptDeploymentCapacity
        }
      }
    ]
  }
}

// Azure AI Foundry Hub
module aiHub 'core/ai/ai-hub.bicep' = {
  name: 'ai-hub'
  scope: rg
  params: {
    name: 'aih-${resourceToken}'
    location: location
    tags: tags
    storageAccountId: storage.outputs.id
    applicationInsightsId: monitoring.outputs.applicationInsightsId
    aiServicesId: openAi.outputs.id
    aiServicesTarget: openAi.outputs.endpoint
  }
}

// Azure AI Foundry Project
module aiProject 'core/ai/ai-project.bicep' = {
  name: 'ai-project'
  scope: rg
  params: {
    name: 'aiproj-${resourceToken}'
    location: location
    tags: tags
    hubId: aiHub.outputs.id
  }
}

// App environment variables for Function App
var appEnvVariables = {
  AZURE_OPENAI_ENDPOINT: openAi.outputs.endpoint
  AZURE_OPENAI_DEPLOYMENT: chatGptDeploymentName
  AZURE_OPENAI_MODEL: chatGptModelName
  AZURE_AI_PROJECT_NAME: aiProject.outputs.name
}

// Azure Functions (Python, Flex Consumption with Managed Identity)
module functionApp 'core/host/functions.bicep' = {
  name: 'function-app'
  scope: rg
  params: {
    name: '${abbrs.webSitesFunctions}${resourceToken}'
    location: location
    tags: union(tags, { 'azd-service-name': 'route-optimizer' })
    applicationInsightsConnectionString: monitoring.outputs.applicationInsightsConnectionString
    storageAccountName: storage.outputs.name
    runtimeName: 'python'
    runtimeVersion: '3.11'
    appSettings: appEnvVariables
  }
}

// RBAC: Grant Function App access to OpenAI (Cognitive Services OpenAI User)
module openAiRoleFunction 'core/security/role.bicep' = {
  name: 'openai-role-function'
  scope: rg
  params: {
    principalId: functionApp.outputs.identityPrincipalId
    roleDefinitionId: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
    principalType: 'ServicePrincipal'
  }
}

// RBAC: Grant deploying user access to OpenAI
module openAiRoleUser 'core/security/role.bicep' = if (!empty(principalId)) {
  name: 'openai-role-user'
  scope: rg
  params: {
    principalId: principalId
    roleDefinitionId: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
    principalType: 'User'
  }
}

// RBAC: Grant deploying user access to Storage (Storage Blob Data Contributor - required for azd deploy)
module storageBlobRoleUser 'core/security/role.bicep' = if (!empty(principalId)) {
  name: 'storage-blob-role-user'
  scope: rg
  params: {
    principalId: principalId
    roleDefinitionId: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe' // Storage Blob Data Contributor
    principalType: 'User'
  }
}

// RBAC: Grant Function App access to Storage (Storage Blob Data Owner)
module storageBlobRoleFunction 'core/security/role.bicep' = {
  name: 'storage-blob-role-function'
  scope: rg
  params: {
    principalId: functionApp.outputs.identityPrincipalId
    roleDefinitionId: 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b' // Storage Blob Data Owner
    principalType: 'ServicePrincipal'
  }
}

// RBAC: Grant Function App access to Storage (Storage Account Contributor)
module storageAccountRoleFunction 'core/security/role.bicep' = {
  name: 'storage-account-role-function'
  scope: rg
  params: {
    principalId: functionApp.outputs.identityPrincipalId
    roleDefinitionId: '17d1049b-9a84-46fb-8f53-869881c3d3ab' // Storage Account Contributor
    principalType: 'ServicePrincipal'
  }
}

// RBAC: Grant Function App access to Storage Queue (Storage Queue Data Contributor)
module storageQueueRoleFunction 'core/security/role.bicep' = {
  name: 'storage-queue-role-function'
  scope: rg
  params: {
    principalId: functionApp.outputs.identityPrincipalId
    roleDefinitionId: '974c5e8b-45b9-4653-ba55-5f855dd0fb88' // Storage Queue Data Contributor
    principalType: 'ServicePrincipal'
  }
}

// RBAC: Grant Function App access to Storage Table (Storage Table Data Contributor)
module storageTableRoleFunction 'core/security/role.bicep' = {
  name: 'storage-table-role-function'
  scope: rg
  params: {
    principalId: functionApp.outputs.identityPrincipalId
    roleDefinitionId: '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3' // Storage Table Data Contributor
    principalType: 'ServicePrincipal'
  }
}

// Outputs - automatically saved to .env file by azd
output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output AZURE_RESOURCE_GROUP string = rg.name

output AZURE_OPENAI_SERVICE string = openAi.outputs.name
output AZURE_OPENAI_ENDPOINT string = openAi.outputs.endpoint
output AZURE_OPENAI_DEPLOYMENT string = chatGptDeploymentName
output AZURE_OPENAI_MODEL string = chatGptModelName

output AZURE_AI_HUB_NAME string = aiHub.outputs.name
output AZURE_AI_PROJECT_NAME string = aiProject.outputs.name

output AZURE_FUNCTION_NAME string = functionApp.outputs.name
output AZURE_FUNCTION_URI string = functionApp.outputs.uri
