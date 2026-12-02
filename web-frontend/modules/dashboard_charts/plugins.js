import { BaserowPlugin } from '@baserow/modules/core/plugins'
import PremiumDashboardShareOptions from '@baserow/modules/dashboard_charts/components/PremiumDashboardShareOptions'

export class DashboardChartsPlugin extends BaserowPlugin {
  static getType() {
    return 'dashboard_charts'
  }

  /** The switch that hides the Baserow logo on the shared dashboard. */
  getAdditionalDashboardShareLinkOptions() {
    return [PremiumDashboardShareOptions]
  }
}
