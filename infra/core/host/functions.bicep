metadata description = 'Creates an Azure Function App (Flex Consumption, Python) with Managed Identity for Storage.'

param name string
param location string = resourceGroup().location
param tags object = {}

param applicationInsightsConnectionString string = ''
param storageAccountName string
param runtimeName string = 'python'
param runtimeVersion string = '3.11'

@secure()
param appSettings object = {}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

// Flex Consumption plan (no azd-service-name tag - only on the function app)
var planTags = contains(tags, 'azd-service-name') ? reduce(items(tags), {}, (acc, item) => item.key == 'azd-service-name' ? acc : union(acc, { '${item.key}': item.value })) : tags

resource hostingPlan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: '${name}-plan'
  location: location
  tags: contains(tags, 'azd-env-name') ? { 'azd-env-name': tags['azd-env-name'] } : {}
  sku: {
    name: 'FC1'
    tier: 'FlexConsumption'
  }
  kind: 'functionapp'
  properties: {
    reserved: true
  }
}

// Base app settings for managed identity storage access (Flex Consumption handles runtime via functionAppConfig)
var baseAppSettings = {
  AzureWebJobsStorage__accountName: storage.name
}

var appInsightsSettingsObj = !empty(applicationInsightsConnectionString) ? {
  APPLICATIONINSIGHTS_CONNECTION_STRING: applicationInsightsConnectionString
} : {}

var allAppSettings = union(baseAppSettings, appInsightsSettingsObj, appSettings)

// Create deployment container first
resource blobServices 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' existing = {
  name: 'default'
  parent: storage
}

resource deploymentContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  name: 'deploymentpackage'
  parent: blobServices
  properties: {
    publicAccess: 'None'
  }
}

// Flex Consumption Function App
resource functionApp 'Microsoft.Web/sites@2024-04-01' = {
  name: name
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: hostingPlan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${storage.properties.primaryEndpoints.blob}deploymentpackage'
          authentication: {
            type: 'SystemAssignedIdentity'
          }
        }
      }
      scaleAndConcurrency: {
        maximumInstanceCount: 100
        instanceMemoryMB: 2048
      }
      runtime: {
        name: runtimeName
        version: runtimeVersion
      }
    }
    siteConfig: {
      appSettings: [for item in items(allAppSettings): {
        name: item.key
        value: item.value
      }]
    }
  }
  dependsOn: [
    deploymentContainer
  ]
}

output id string = functionApp.id
output name string = functionApp.name
output uri string = 'https://${functionApp.properties.defaultHostName}'
output identityPrincipalId string = functionApp.identity.principalId
