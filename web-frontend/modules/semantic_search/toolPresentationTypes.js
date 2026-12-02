import { ActionToolPresentationType } from '@baserow/modules/agent/toolPresentationTypes'
import { STEP_STATUS } from '@baserow/modules/core/chatRuns/constants'

/**
 * How the calls of the semantic search action of an agent look.
 */
export class SemanticSearchToolPresentationType extends ActionToolPresentationType {
  static getType() {
    return 'local_baserow_semantic_search'
  }

  get offeredInSetup() {
    return true
  }

  get fieldLabels() {
    return {
      table: 'localBaserowTableSelector.tableFieldLabel',
      view: 'localBaserowTableSelector.viewFieldLabel',
      table_id: 'localBaserowTableSelector.tableFieldLabel',
      search_query: 'localBaserowSemanticSearchForm.searchQuery',
      query: 'localBaserowSemanticSearchForm.searchQuery',
      max_results: 'localBaserowSemanticSearchForm.maxResults',
      min_similarity: 'localBaserowSemanticSearchForm.minSimilarity',
      inputs: 'agent.actionInputs',
      filters: 'agentSemanticSearch.filters',
    }
  }

  getLabel(t) {
    return t('agentSemanticSearch.tool')
  }

  getActivity({ status }, t) {
    if (status === STEP_STATUS.RUNNING) {
      return t('agentSemanticSearch.toolRunning')
    }
    if (status === STEP_STATUS.DONE) {
      return t('agentSemanticSearch.toolDone')
    }
    return t('agentSemanticSearch.tool')
  }
}
