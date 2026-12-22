// A monthly cost budget with e-mail alerts for the House Fetch app alone (used by deploy_house.sh budget).
// From projects/vision-rl-pickplace/deploy/budget.bicep at a2a03a3; that budget covers the whole resource group.
targetScope = 'resourceGroup'

@minValue(1)
param amount int
param email string
param app string = 'house-fetch'
param startDate string = '${utcNow('yyyy-MM')}-01'

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: 'budget-${app}'
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: { startDate: startDate }
    filter: {
      dimensions: { name: 'ResourceId', operator: 'In', values: [ resourceId('Microsoft.App/containerApps', app) ] }
    }
    notifications: {
      actual80: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: [ email ]
      }
      forecast100: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: [ email ]
      }
    }
  }
}
