import logging
from typing import Any

import pytest

from tests.helpers import GuardDuty

DEFAULT_PROGRESS_INTERVAL = 10

LOG = logging.getLogger(__name__)
TERRAFORM_ROOT_DIR = "test_data"


@pytest.fixture()
def guardduty(boto3_session: Any, aws_region: str) -> GuardDuty:
    """
    GuardDuty in the test's account and Region, read with the test role's credentials.

    :param boto3_session: pytest-infrahouse's session, which assumes ``--test-role-arn`` and refreshes
        its credentials when they expire.
    :param aws_region: The test's Region.
    :return: GuardDuty in that Region.
    """
    return GuardDuty(boto3_session.client("guardduty", region_name=aws_region))
