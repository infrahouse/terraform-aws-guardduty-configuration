import json
import logging
import tempfile
from os import path as osp
from typing import Any, Dict, Iterator, Optional

import pytest
from pytest_infrahouse import terraform_apply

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
def eks(
    request: pytest.FixtureRequest,
    service_network: Dict[str, Any],
    keep_after: bool,
    aws_region: str,
    test_role_arn: Optional[str],
) -> Iterator[Dict[str, Any]]:
    """
    Create an EKS cluster whose nodes are EC2 instances, in the private subnets of
    ``service_network``: a managed node group of two t3.medium nodes, 4 vCPUs in all. The IAM
    principal that creates the cluster, the test role, administers it through an EKS access entry;
    the cluster has no aws-auth ConfigMap. Its API endpoint is public, so the test reaches it from
    wherever it runs, and private, for the nodes.

    :param request: pytest's request, for the calling test's name.
    :param service_network: pytest-infrahouse's network, whose private subnets the cluster uses.
    :param keep_after: Don't destroy the cluster after the tests.
    :param aws_region: The Region to create the cluster in.
    :param test_role_arn: The role Terraform assumes, or ``None`` for the caller's credentials.
    :return: The Terraform outputs of ``test_data/eks``, as ``terraform output -json`` writes them:

        - ``cluster_name``: the cluster's name;
        - ``cluster_arn``: its ARN;
        - ``cluster_endpoint``: the URL of its Kubernetes API;
        - ``cluster_certificate_authority_data``: the base64-encoded certificate of the CA that
          signs the API's certificate;
        - ``kubernetes_version``: its Kubernetes version;
        - ``platform_version``: its EKS platform version;
        - ``node_group_name``: the name of its managed node group;
        - ``node_role_arn``: the ARN of the nodes' IAM role;
        - ``node_instance_type``: the nodes' EC2 instance type;
        - ``node_count``: the number of nodes.
    """
    calling_test = osp.basename(request.node.path)
    module_dir = osp.join(TERRAFORM_ROOT_DIR, "eks")
    values = {
        "region": aws_region,
        "calling_test": calling_test,
        "environment": "test",
        "subnet_private_ids": service_network["subnet_private_ids"]["value"],
    }
    if test_role_arn:
        values["role_arn"] = test_role_arn
    # Aligned as terraform fmt aligns it, so that `terraform fmt -check -recursive` passes after a run.
    width = max(len(name) for name in values)
    with open(osp.join(module_dir, "terraform.tfvars"), "w") as fp:
        for name, value in values.items():
            fp.write(f"{name.ljust(width)} = {json.dumps(value)}\n")

    with terraform_apply(
        module_dir,
        destroy_after=not keep_after,
        json_output=True,
    ) as tf_output:
        yield tf_output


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
