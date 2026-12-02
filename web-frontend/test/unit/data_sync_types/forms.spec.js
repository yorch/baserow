import { flushPromises } from '@vue/test-utils'

import { TestApp } from '@baserow/test/helpers/testApp'
import JiraIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/JiraIssuesDataSync'
import GitHubIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/GitHubIssuesDataSync'
import GitLabIssuesDataSync from '@baserow/modules/data_sync_types/components/dataSync/GitLabIssuesDataSync'
import HubSpotContactsDataSync from '@baserow/modules/data_sync_types/components/dataSync/HubSpotContactsDataSync'

describe('token based data sync forms', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  const fillInputs = async (wrapper, values) => {
    const inputs = wrapper.findAll('.form-input__input')
    for (let i = 0; i < values.length; i++) {
      if (values[i] !== null) {
        await inputs[i].setValue(values[i])
      }
    }
  }

  test('GitHub form does not submit while required values are missing', async () => {
    const wrapper = await testApp.mount(GitHubIssuesDataSync, {})
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')).toBeUndefined()
    expect(wrapper.html()).toContain('error.requiredField')
  })

  test('GitHub form submits the provided values', async () => {
    const wrapper = await testApp.mount(GitHubIssuesDataSync, {})
    await fillInputs(wrapper, ['baserow', 'baserow', 'secret'])
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      github_issues_owner: 'baserow',
      github_issues_repo: 'baserow',
      github_issues_api_token: 'secret',
    })
  })

  test('GitLab form defaults to gitlab.com', async () => {
    const wrapper = await testApp.mount(GitLabIssuesDataSync, {})
    await fillInputs(wrapper, [null, '12', 'token'])
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      gitlab_url: 'https://gitlab.com',
      gitlab_project_id: '12',
      gitlab_access_token: 'token',
    })
  })

  test('HubSpot form only asks for the token', async () => {
    const wrapper = await testApp.mount(HubSpotContactsDataSync, {})
    expect(wrapper.findAll('.form-input__input')).toHaveLength(1)
    await fillInputs(wrapper, ['token'])
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      hubspot_access_token: 'token',
    })
  })

  test('Jira project key is optional and the username depends on the authentication', async () => {
    const wrapper = await testApp.mount(JiraIssuesDataSync, {})
    // url, project key, username, token
    expect(wrapper.findAll('.form-input__input')).toHaveLength(4)
    await fillInputs(wrapper, ['https://x.atlassian.net', null, 'me', 'token'])
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      jira_url: 'https://x.atlassian.net',
      jira_project_key: '',
      jira_authentication: 'API_TOKEN',
      jira_username: 'me',
      jira_api_token: 'token',
    })
  })

  test('Jira personal access token hides the username', async () => {
    const wrapper = await testApp.mount(JiraIssuesDataSync, {
      props: {
        defaultValues: {
          jira_url: 'https://jira.example.com',
          jira_authentication: 'PERSONAL_ACCESS_TOKEN',
        },
      },
    })
    expect(wrapper.findAll('.form-input__input')).toHaveLength(3)
    await fillInputs(wrapper, [null, null, 'token'])
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toMatchObject({
      jira_authentication: 'PERSONAL_ACCESS_TOKEN',
      jira_api_token: 'token',
    })
  })

  test('updating keeps the secret out of the values until it is changed', async () => {
    const wrapper = await testApp.mount(GitHubIssuesDataSync, {
      props: {
        update: true,
        defaultValues: {
          github_issues_owner: 'baserow',
          github_issues_repo: 'baserow',
        },
      },
    })
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    const submitted = wrapper.emitted('submitted')[0][0]
    expect(submitted.github_issues_owner).toBe('baserow')
    expect(submitted.github_issues_api_token).toBeUndefined()
  })
})
