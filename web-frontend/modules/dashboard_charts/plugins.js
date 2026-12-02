import { BaserowPlugin } from '@baserow/modules/core/plugins'
import DashboardShareLogoOption from '@baserow/modules/dashboard_charts/components/DashboardShareLogoOption'

export class DashboardChartsPlugin extends BaserowPlugin {
  static getType() {
    return 'dashboard_charts'
  }

  /** The switch that hides the Baserow logo on the shared dashboard. */
  getAdditionalDashboardShareLinkOptions() {
    return [DashboardShareLogoOption]
  }
}
