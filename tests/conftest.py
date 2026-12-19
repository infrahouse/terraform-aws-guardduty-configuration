import logging
import tempfile
from typing import Any

import pytest

from tests.helpers import GuardDuty

DEFAULT_PROGRESS_INTERVAL = 10

LOG = logging.getLogger(__name__)
TERRAFORM_ROOT_DIR = "test_data"


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    The finding-shape test's options.

    :param parser: pytest's parser of the command line.
    """
    parser.addoption(
        "--evidence-dir",
        action="store",
        default=None,
        help=(
            "Directory the finding-shape test writes its evidence to. By default, a new "
            "temporary directory, whose path the test prints."
        ),
    )
    parser.addoption(
        "--instance-finding-wait",
        action="store",
        type=int,
        default=0,
        help=(
            "How many minutes after the first DNS request the finding-shape test may wait for "
            "the instance-only finding Backdoor:EC2/C&CActivity.B!DNS. By default 0: it records "
            "the finding if GuardDuty has produced it, and doesn't wait."
        ),
    )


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


@pytest.fixture(scope="session")
def evidence_dir(request: pytest.FixtureRequest) -> str:
    """
    The directory the finding-shape test writes its evidence to.

    :param request: pytest's request, for ``--evidence-dir``.
    :return: ``--evidence-dir``, or a new temporary directory.
    """
    directory = request.config.getoption("--evidence-dir") or tempfile.mkdtemp(
        prefix="guardduty-finding-shape-"
    )
    print(f"\nThe finding-shape test writes its evidence to {directory}")
    return directory


@pytest.fixture(scope="session")
def instance_finding_wait(request: pytest.FixtureRequest) -> int:
    """
    :param request: pytest's request, for ``--instance-finding-wait``.
    :return: How many minutes after the first DNS request the finding-shape test may wait for the
        instance-only finding.
    """
    return request.config.getoption("--instance-finding-wait")
