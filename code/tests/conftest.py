from io import StringIO

import pytest
from django.core.management import call_command
from django.test import Client

from tests import network_guard, state_guard

LOGIN_MIDDLEWARES = (
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "config.middleware.HtmxLoginRequiredMiddleware",
)

network_guard.install()
state_guard.install()


@pytest.fixture(autouse=True)
def _refuse_external_network():
    """Fail the test that reached an external host, even when the code under test swallowed it."""
    network_guard.take_blocked_attempts()
    yield
    attempts = network_guard.take_blocked_attempts()
    if attempts:
        pytest.fail(
            "The test tried the external network and the code swallowed the error: "
            f"{', '.join(attempts)}. Use a test double instead of the network.",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _bypass_login_required_unless_marked(request, settings):
    """Strip login-enforcement middleware unless the test is marked `enforce_login`."""
    if request.node.get_closest_marker("enforce_login") is not None:
        return
    settings.MIDDLEWARE = [m for m in settings.MIDDLEWARE if m not in LOGIN_MIDDLEWARES]


@pytest.fixture
def anonymous_client() -> Client:
    """Return an unauthenticated Django test client."""
    return Client()


@pytest.fixture
def logged_in_client(db, django_user_model) -> Client:
    """Return a Django test client authenticated as a synthetic field user."""
    user = django_user_model.objects.create_user(username="field-user")
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def demo_procurements(db) -> None:
    """Load the demo procurements and items into the test database, as the app does."""
    call_command("load_demo_procurements", stdout=StringIO())


@pytest.fixture(autouse=True)
def _quotation_map_stamping_off(settings):
    """No test reaches an OpenTimestamps calendar; tests that need stamping switch it on."""
    settings.QUOTATION_MAP_STAMPING_ENABLED = False


@pytest.fixture(autouse=True)
def _no_organization(settings):
    """The document of a test does not depend on the environment of who runs it."""
    settings.ORGANIZATION_NAME = ""
