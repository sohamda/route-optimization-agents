metadata description = 'Creates an Azure AI Foundry Hub resource.'

param name string
param location string = resourceGroup().location
param tags object = {}

param storageAccountId string
param applicationInsightsId string = ''
param containerRegistryId string = ''
param keyVaultId string = ''
param aiServicesId string
param aiServicesTarget string

resource aiHub 'Microsoft.MachineLearningServices/workspaces@2024-04-01' = {
  name: name
  location: location
  tags: tags
  kind: 'Hub'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    friendlyName: name
    storageAccount: storageAccountId
    applicationInsights: !empty(applicationInsightsId) ? applicationInsightsId : null
    containerRegistry: !empty(containerRegistryId) ? containerRegistryId : null
    keyVault: !empty(keyVaultId) ? keyVaultId : null
    publicNetworkAccess: 'Enabled'
  }

  resource aiServicesConnection 'connections@2024-04-01' = {
    name: 'aoai-connection'
    properties: {
      category: 'AzureOpenAI'
      target: aiServicesTarget
      authType: 'AAD'
      isSharedToAll: true
      metadata: {
        ApiType: 'Azure'
        ApiVersion: '2024-02-01'
        ResourceId: aiServicesId
      }
    }
  }
}

output id string = aiHub.id
output name string = aiHub.name
output principalId string = aiHub.identity.principalId
