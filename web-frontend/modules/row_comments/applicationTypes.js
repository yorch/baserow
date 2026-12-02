import { DatabaseApplicationType } from '@baserow/modules/database/applicationTypes'
import GridViewRowExpandButtonWithCommentCount from '@baserow/modules/row_comments/components/row_comments/GridViewRowExpandButtonWithCommentCount.vue'

/**
 * The database application, with the comment count in place of the button that
 * expands a row of the grid view.
 */
export class RowCommentsDatabaseApplicationType extends DatabaseApplicationType {
  getRowExpandButtonComponent() {
    return GridViewRowExpandButtonWithCommentCount
  }
}
