import pytest

from baserow.contrib.agents.models import (
    PublicChatAgentChannel,
    WebsiteWidgetAgentChannel,
)
from tests.baserow.contrib.agent import conftest as agent_conftest

# The agent tests share these: eager replies from a fake model, a fake Redis buffer.
api_user = agent_conftest.api_user
buffer_redis = agent_conftest.buffer_redis
configured_agent = agent_conftest.configured_agent
lease_renewed_in_the_test_transaction = (
    agent_conftest.lease_renewed_in_the_test_transaction
)
reply_model = agent_conftest.reply_model


@pytest.fixture
def public_chat(configured_agent, api_user):
    """An enabled public chat of a configured agent that the api user can manage."""

    agent = configured_agent(user=api_user)
    return PublicChatAgentChannel.objects.create(agent=agent, title="Ask us")


@pytest.fixture
def password_chat(public_chat):
    public_chat.password = PublicChatAgentChannel.hash_password("correct horse")
    public_chat.save()
    return public_chat


@pytest.fixture
def widget(configured_agent, api_user):
    agent = configured_agent(user=api_user)
    return WebsiteWidgetAgentChannel.objects.create(agent=agent)
