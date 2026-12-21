// Browser remote control on Azure Container Apps: everything it needs, in one resource group.
// The repeatable path: recreate or tear down the whole setup in one step. The image must already
// be in the registry (deploy_aca.sh builds it with `az acr build`), so the first run is:
//   deploy/deploy_aca.sh deploy           # quick path: registry, image, environment, app
//   deploy/deploy_aca.sh bicep            # this template, with the same names and settings
// or by hand:
//   az deployment group create -g rg-robot-teleop -f deploy/aca.bicep \
//     -p acrName=<registry> imageTag=v1 teleopToken=<secret> budgetAmount=10 budgetEmail=<you>
// Remove everything: az group delete -n rg-robot-teleop
targetScope = 'resourceGroup'

@description('Region. Central India is closest to the expected players.')
param location string = resourceGroup().location

@description('Container registry: globally unique, 5-50 letters and digits.')
@minLength(5)
@maxLength(50)
param acrName string

param appName string = 'teleop'
param environmentName string = 'cae-teleop'
param imageRepository string = 'teleop'
param imageTag string = 'v1'

@secure()
@description('Access token, at least 16 characters. Leave empty only with publicMode.')
param teleopToken string = ''

@description('Public mode: no token; a waiting room, turn limits and a session cap keep it fair.')
param publicMode bool = false

@description('The planner service\'s address inside the environment, for instructions (e.g. http://planner). Empty: the built-in rule planner answers.')
param plannerUrl string = ''

@description('0 scales to zero when idle (a first visitor waits for a cold start); 1 while demoing.')
@minValue(0)
@maxValue(1)
param minReplicas int = 0

@description('Monthly cost budget for this resource group in the billing currency; 0 for none.')
@minValue(0)
param budgetAmount int = 0

@description('Who gets the budget alerts.')
param budgetEmail string = ''

@description('First day of the budget, the first of a month (defaults to this month).')
param budgetStartDate string = '${utcNow('yyyy-MM')}-01'

var acrPullRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
var probe = { path: '/healthz', port: 8000 }

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${appName}'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }        // pulls use the managed identity, never passwords
}

// Created before the app, so its pull permission exists before the first image pull.
resource pullIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${appName}-acrpull'
  location: location
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, pullIdentity.id, acrPullRole)
  scope: acr
  properties: {
    roleDefinitionId: acrPullRole
    principalId: pullIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: environmentName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: appName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${pullIdentity.id}': {} }
  }
  dependsOn: [ acrPull ]
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true                             // HTTPS on the automatic app URL; WebSockets included
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
        stickySessions: { affinity: 'sticky' }
      }
      registries: [
        { server: acr.properties.loginServer, identity: pullIdentity.id }
      ]
      secrets: empty(teleopToken) ? [] : [
        { name: 'teleop-token', value: teleopToken }
      ]
    }
    template: {
      containers: [
        {
          name: appName
          image: '${acr.properties.loginServer}/${imageRepository}:${imageTag}'
          resources: { cpu: json('4.0'), memory: '8Gi' }  // 10 visitors, a simulation each (remote.max_sessions)
          env: concat(empty(teleopToken) ? [] : [ { name: 'TELEOP_TOKEN', secretRef: 'teleop-token' } ],
                      empty(plannerUrl) ? [] : [ { name: 'PLANNER_URL', value: plannerUrl } ], [
            { name: 'TELEOP_PUBLIC', value: publicMode ? '1' : '0' }
            // Trust X-Forwarded-For from the ingress's private addresses (the image trusts only localhost);
            // not '*', so the client address is the one the ingress appended, not one a visitor wrote.
            { name: 'FORWARDED_ALLOW_IPS', value: '127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10' }
          ])
          probes: [
            { type: 'Startup', httpGet: probe, periodSeconds: 3, failureThreshold: 20 }
            { type: 'Liveness', httpGet: probe, periodSeconds: 30, failureThreshold: 3 }
            { type: 'Readiness', httpGet: probe, periodSeconds: 10, failureThreshold: 3 }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: 1                             // sessions live in this one container's memory
      }
    }
  }
}

module budget 'budget.bicep' = if (budgetAmount > 0) {
  name: 'budget-${appName}'
  params: {
    amount: budgetAmount
    email: budgetEmail
    name: 'budget-${appName}'
    startDate: budgetStartDate
  }
}

output url string = 'https://${app.properties.configuration.ingress.fqdn}/'
output logAnalyticsWorkspace string = logs.name
