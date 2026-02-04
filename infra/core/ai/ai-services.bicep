metadata description = 'Creates an Azure AI Services (OpenAI) account with model deployments.'

param name string
param location string = resourceGroup().location
param tags object = {}

param sku string = 'S0'
param kind string = 'OpenAI'
param deployments array = []
param publicNetworkAccess string = 'Enabled'
param disableLocalAuth bool = true

resource aiServices 'Microsoft.CognitiveServices/accounts@2024-06-01-preview' = {
  name: name
  location: location
  tags: tags
  kind: kind
  sku: {
    name: sku
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: toLower(name)
    publicNetworkAccess: publicNetworkAccess
    disableLocalAuth: disableLocalAuth
    networkAcls: {
      defaultAction: 'Allow'
    }
  }
}

@batchSize(1)
resource deployment 'Microsoft.CognitiveServices/accounts/deployments@2024-06-01-preview' = [
  for dep in deployments: {
    name: dep.name
    parent: aiServices
    sku: dep.sku
    properties: {
      model: dep.model
    }
  }
]

output id string = aiServices.id
output name string = aiServices.name
output endpoint string = aiServices.properties.endpoint
output principalId string = aiServices.identity.principalId
