// A monthly cost budget with e-mail alerts for the resource group (used by deploy_aca.sh).
//   az deployment group create -g rg-robot-teleop -f deploy/budget.bicep -p amount=10 email=<you>
targetScope = 'resourceGroup'

@minValue(1)
param amount int
param email string
param name string = 'budget-teleop'
param startDate string = '${utcNow('yyyy-MM')}-01'

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: name
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: { startDate: startDate }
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
