import {
  WebhookEventType,
  viewExample,
} from '@baserow/modules/database/webhookEventTypes'

export class RowsEnterViewWebhookEventType extends WebhookEventType {
  static getType() {
    return 'view.rows_entered'
  }

  getName() {
    return this.app.$i18n.t('webhook.rowsEnterViewEventType')
  }

  getExamplePayload(database, table, rowExample) {
    const payload = super.getExamplePayload(database, table, rowExample)
    payload.view = viewExample
    payload.fields = ['id', 'order']
    payload.rows = [rowExample]
    payload.total_count = 1
    return payload
  }

  getHasRelatedView() {
    return true
  }

  getRelatedViewPlaceholder() {
    return this.app.$i18n.t('webhookForm.triggerWhenRowsEnterView')
  }

  getRelatedViewHelpText() {
    return this.app.$i18n.t('webhookForm.helpTriggerWhenRowsEnterView')
  }
}
