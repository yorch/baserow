import { expect, test } from "../baserowTest";

test.describe("Template regression tests", () => {

  test.beforeEach(async ({ page, workspacePage }) => {
    await workspacePage.goto();
  });

  test.skip("#1606: a non-staff user can login and view templates", async ({
    workspacePage,
  }) => {
    // Click "Create new" > "From template".
    const templateModal =
      await workspacePage.sidebar.openCreateAppFromTemplateModal();

    const templatesLoadingSpinner = templateModal.getLoadingSpinner();

    await expect(
      templatesLoadingSpinner,
      "Checking that the templates modal spinner is hidden."
    ).toBeHidden();
  });

  test.afterEach(async () => {
  });
});
