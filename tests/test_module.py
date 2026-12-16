"""
The module's test. It applies the module in a Region that has no GuardDuty detector, reads the
detector back with GuardDuty's API, and destroys it. GuardDuty allows one detector per account and
Region, so the configurations and the provider versions run one after another.
"""

import json
from os import path as osp
from subprocess import CalledProcessError
from typing import Any, Optional

import pytest
from pytest_infrahouse import terraform_apply

from tests.conftest import LOG, TERRAFORM_ROOT_DIR
from tests.helpers import GuardDuty, ModuleInputs, RootModule

# The oldest hashicorp/aws the module allows, and the latest.
AWS_PROVIDER_VERSIONS = {"aws-6.70.0": "6.70.0", "aws-6-latest": "~> 6.70"}

CONFIGURATIONS = {
    # No new input: what a root on release 0.3.0 gets when it upgrades.
    "defaults": ModuleInputs(),
    # Kubernetes on EC2: EKS audit logs and the EKS add-on, with the EC2 agent at its default.
    "kubernetes": ModuleInputs(
        enable_eks_audit_logs=True,
        enable_eks_addon_management=True,
        finding_publishing_frequency="FIFTEEN_MINUTES",
    ),
    # Every input at the value neither configuration above sets, so each is checked both ways.
    "inverted": ModuleInputs(
        enable_eks_audit_logs=False,
        enable_ec2_agent_management=False,
        enable_ecs_fargate_agent_management=True,
        finding_publishing_frequency="ONE_HOUR",
    ),
}


@pytest.mark.parametrize(
    "aws_provider_version",
    AWS_PROVIDER_VERSIONS.values(),
    ids=AWS_PROVIDER_VERSIONS.keys(),
)
@pytest.mark.parametrize(
    "configuration", CONFIGURATIONS.keys(), ids=CONFIGURATIONS.keys()
)
def test_module(
    keep_after: bool,
    test_role_arn: Optional[str],
    aws_region: str,
    aws_provider_version: str,
    configuration: str,
    guardduty: GuardDuty,
    boto3_session: Any,
) -> None:
    """
    Apply the module, check its outputs and every setting it manages through GuardDuty's API,
    check that it manages nothing but GuardDuty and that a second plan has no changes, destroy it,
    and check that the Region has no detector left.
    """
    inputs = CONFIGURATIONS[configuration]
    assert guardduty.detector_ids == [], (
        f"{aws_region} already has a GuardDuty detector, so the module can't create one. Another "
        "test may be running in this account, or an interrupted one left it: destroy it first."
    )
    root = RootModule(osp.join(TERRAFORM_ROOT_DIR, "guardduty-configuration"))
    root.prepare(aws_region, test_role_arn, aws_provider_version, inputs)

    with terraform_apply(
        root.path,
        destroy_after=not keep_after,
        json_output=True,
    ) as tf_output:
        detector_ids = guardduty.detector_ids
        assert len(detector_ids) == 1, f"Expected one detector, found {detector_ids}"
        detector_id = detector_ids[0]
        assert tf_output["detector_id"]["value"] == detector_id, (
            "The detector_id output isn't the detector GuardDuty lists: "
            f"{tf_output['detector_id']['value']} != {detector_id}"
        )
        caller = boto3_session.client(
            "sts", region_name=aws_region
        ).get_caller_identity()
        partition = caller["Arn"].split(":")[1]
        expected_arn = (
            f"arn:{partition}:guardduty:{aws_region}:{caller['Account']}"
            f":detector/{detector_id}"
        )
        assert tf_output["detector_arn"]["value"] == expected_arn
        detector = guardduty.read(detector_id)
        LOG.info(
            "Settings GuardDuty sets, not the module: %s",
            json.dumps(detector.unmanaged(inputs), indent=2, sort_keys=True),
        )
        assert detector.mismatches(inputs) == {}, (
            "The detector doesn't match the module's inputs "
            f"({configuration}, hashicorp/aws {aws_provider_version})"
        )
        # No notification path: findings stay in GuardDuty, and reach LoopProof through Security Hub.
        not_guardduty = [
            address
            for address in root.managed_resources()
            if not address.startswith("module.guard_duty.aws_guardduty_")
        ]
        assert (
            not_guardduty == []
        ), f"The module manages more than GuardDuty: {not_guardduty}"
        # GuardDuty adds settings of its own, such as RDS_DATA_RISK; they must not show as a change.
        assert root.pending_changes() is None, (
            "A plan after the apply has changes "
            f"({configuration}, hashicorp/aws {aws_provider_version})"
        )

    if not keep_after:
        assert (
            guardduty.detector_ids == []
        ), f"terraform destroy left a GuardDuty detector in {aws_region}"


def test_invalid_finding_publishing_frequency(
    test_role_arn: Optional[str], aws_region: str
) -> None:
    """
    A finding publishing frequency GuardDuty doesn't offer fails at plan, with the module's message.
    """
    root = RootModule(osp.join(TERRAFORM_ROOT_DIR, "guardduty-configuration"))
    root.prepare(
        aws_region,
        test_role_arn,
        AWS_PROVIDER_VERSIONS["aws-6-latest"],
        ModuleInputs(finding_publishing_frequency="DAILY"),
    )
    with pytest.raises(CalledProcessError) as error:
        root.plan()
    # Terraform draws a box around a diagnostic and may wrap its lines.
    message = " ".join(error.value.stderr.replace("│", " ").split())
    assert "finding_publishing_frequency must be one of" in message, message
