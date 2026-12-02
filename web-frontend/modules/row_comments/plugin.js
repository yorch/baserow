import rowCommentsStore from '@baserow/modules/row_comments/store/rowComments'
import { RowCommentsDatabaseApplicationType } from '@baserow/modules/row_comments/applicationTypes'
import { CommentsRowModalSidebarType } from '@baserow/modules/row_comments/rowModalSidebarTypes'
import {
  RowCommentMentionNotificationType,
  RowCommentNotificationType,
} from '@baserow/modules/row_comments/notificationTypes'

export default defineNuxtPlugin({
  name: 'row_comments',
  dependsOn: ['core', 'database', 'database-store', 'client-handler'],
  setup(nuxtApp) {
    const { $store, $registry, $clientErrorMap, $i18n } = nuxtApp
    const context = { app: nuxtApp }

    if (!$store.hasModule('row_comments')) {
      $store.registerModuleNuxtSafe('row_comments', rowCommentsStore)
    }

    // Replaces the database application with one that shows the comment count.
    $registry.register(
      'application',
      new RowCommentsDatabaseApplicationType(context)
    )
    $registry.register(
      'rowModalSidebar',
      new CommentsRowModalSidebarType(context)
    )
    $registry.register(
      'notification',
      new RowCommentMentionNotificationType(context)
    )
    $registry.register('notification', new RowCommentNotificationType(context))

    $clientErrorMap.setError(
      'ERROR_USER_NOT_COMMENT_AUTHOR',
      $i18n.t('rowComment.errorUserNotCommentAuthorTitle'),
      $i18n.t('rowComment.errorUserNotCommentAuthor')
    )
    $clientErrorMap.setError(
      'ERROR_INVALID_COMMENT_MENTION',
      $i18n.t('rowComment.errorInvalidCommentMentionTitle'),
      $i18n.t('rowComment.errorInvalidCommentMention')
    )
  },
})
