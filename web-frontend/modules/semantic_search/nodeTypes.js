import { LocalBaserowNodeType } from '@baserow/modules/automation/nodeTypes'
import { ActionNodeTypeMixin } from '@baserow/modules/automation/nodeTypeMixins'
import { LocalBaserowSemanticSearchServiceType } from '@baserow/modules/semantic_search/serviceTypes'

export class LocalBaserowSemanticSearchActionNodeType extends ActionNodeTypeMixin(
  LocalBaserowNodeType
) {
  static getType() {
    return 'local_baserow_semantic_search'
  }

  // Right after "List rows", which it resembles.
  getOrder() {
    return 5.5
  }

  get labelTemplateName() {
    return 'nodeType.localBaserowSemanticSearchLabel'
  }

  get dataType() {
    return 'array'
  }

  get serviceType() {
    return this.app.$registry.get(
      'service',
      LocalBaserowSemanticSearchServiceType.getType()
    )
  }
}
