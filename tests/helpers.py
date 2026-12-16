"""
Helpers of the module's test: the inputs a test configuration sets, the Terraform root that passes
them to the module, and the detector as GuardDuty's API returns it.
"""

import json
from dataclasses import asdict, dataclass, field
from logging import getLogger
from os import path as osp, remove
from shutil import rmtree
from subprocess import CalledProcessError, CompletedProcess, run
from textwrap import dedent
from typing import Any, Dict, List, Optional, Tuple

LOG = getLogger(__name__)

ENABLED = "ENABLED"
DISABLED = "DISABLED"

# What GuardDuty gives a new detector for the two settings the module leaves to GuardDuty by default.
# Read with GetDetector on a detector made by the module's release 0.3.0, with provider 5 and with
# provider 6, in a standalone account on 2026-12-15.
GUARDDUTY_DEFAULT_EKS_AUDIT_LOGS = ENABLED
GUARDDUTY_DEFAULT_FINDING_PUBLISHING_FREQUENCY = "SIX_HOURS"

# The module's defaults for Runtime Monitoring's agent management: release 0.3.0's hard-coded values.
DEFAULT_AGENT_MANAGEMENT = {
    "EKS_ADDON_MANAGEMENT": False,
    "ECS_FARGATE_AGENT_MANAGEMENT": False,
    "EC2_AGENT_MANAGEMENT": True,
}


@dataclass(frozen=True)
class ModuleInputs:
    """
    The module's inputs that a test configuration sets. ``None`` leaves an input unset, so the
    module's default applies.
    """

    enable_eks_audit_logs: Optional[bool] = None
    enable_eks_addon_management: Optional[bool] = None
    enable_ec2_agent_management: Optional[bool] = None
    enable_ecs_fargate_agent_management: Optional[bool] = None
    finding_publishing_frequency: Optional[str] = None

    # --- Public properties ---

    @property
    def expected_finding_publishing_frequency(self) -> str:
        """
        The finding publishing frequency the detector must have.

        :return: The input, or GuardDuty's default for a new detector when it is unset.
        """
        if self.finding_publishing_frequency is None:
            return GUARDDUTY_DEFAULT_FINDING_PUBLISHING_FREQUENCY
        return self.finding_publishing_frequency

    @property
    def expected_statuses(self) -> Dict[str, str]:
        """
        The status of every feature and additional configuration the module manages, as
        :py:attr:`DetectorState.statuses` names them.

        :return: A map from a feature, or ``FEATURE/ADDITIONAL_CONFIGURATION``, to its status.
        """
        agents = {
            "EKS_ADDON_MANAGEMENT": self.enable_eks_addon_management,
            "ECS_FARGATE_AGENT_MANAGEMENT": self.enable_ecs_fargate_agent_management,
            "EC2_AGENT_MANAGEMENT": self.enable_ec2_agent_management,
        }
        expected = {
            "S3_DATA_EVENTS": ENABLED,
            "EBS_MALWARE_PROTECTION": ENABLED,
            "RDS_LOGIN_EVENTS": ENABLED,
            "LAMBDA_NETWORK_LOGS": ENABLED,
            "EKS_AUDIT_LOGS": (
                GUARDDUTY_DEFAULT_EKS_AUDIT_LOGS
                if self.enable_eks_audit_logs is None
                else self._status(self.enable_eks_audit_logs)
            ),
            "RUNTIME_MONITORING": ENABLED,
        }
        for name, value in agents.items():
            enabled = DEFAULT_AGENT_MANAGEMENT[name] if value is None else value
            expected[f"RUNTIME_MONITORING/{name}"] = self._status(enabled)
        return expected

    # --- Public methods ---

    def as_tfvars(self) -> Dict[str, Any]:
        """
        The inputs that are set, as ``.tfvars`` values.

        :return: Each input that is set, by name.
        """
        return {
            name: value for name, value in asdict(self).items() if value is not None
        }

    # --- Private methods ---

    @staticmethod
    def _status(enabled: bool) -> str:
        """
        Turn an ``enable_*`` input into the status GuardDuty's ``GetDetector`` reports for it.

        :param enabled: The input's value.
        :return: ``ENABLED`` if it is true, ``DISABLED`` otherwise.
        """
        return ENABLED if enabled else DISABLED


@dataclass(frozen=True)
class DetectorState:
    """
    A detector as GuardDuty's ``GetDetector`` returns it.
    """

    finding_publishing_frequency: str
    statuses: Dict[str, str] = field(default_factory=dict)

    # --- Public methods ---

    def mismatches(self, inputs: ModuleInputs) -> Dict[str, Dict[str, Optional[str]]]:
        """
        Compare the detector with what the inputs ask for.

        :param inputs: The module's inputs the detector was made with.
        :return: Every setting that differs, with its expected and actual value. Empty when all match.
        """
        expected = dict(inputs.expected_statuses)
        expected["finding_publishing_frequency"] = (
            inputs.expected_finding_publishing_frequency
        )
        actual = dict(self.statuses)
        actual["finding_publishing_frequency"] = self.finding_publishing_frequency
        return {
            name: {"expected": value, "actual": actual.get(name)}
            for name, value in expected.items()
            if actual.get(name) != value
        }

    def unmanaged(self, inputs: ModuleInputs) -> Dict[str, str]:
        """
        The features and additional configurations the module doesn't manage, which GuardDuty sets.

        :param inputs: The module's inputs the detector was made with.
        :return: Their statuses, by name.
        """
        return {
            name: status
            for name, status in self.statuses.items()
            if name not in inputs.expected_statuses
        }


class GuardDuty:
    """
    GuardDuty in one AWS account and Region, read through its API.
    """

    def __init__(self, client: Any):
        """
        :param client: A boto3 GuardDuty client for the account and Region.
        """
        self._client = client

    # --- Public properties ---

    @property
    def detector_ids(self) -> List[str]:
        """
        :return: The IDs of the Region's detectors. GuardDuty allows at most one.
        """
        ids = []
        for page in self._client.get_paginator("list_detectors").paginate():
            ids.extend(page.get("DetectorIds", []))
        return ids

    # --- Public methods ---

    def cluster_coverage(
        self, detector_id: str, cluster_name: str
    ) -> Optional[Dict[str, Any]]:
        """
        Runtime Monitoring's coverage of an EKS cluster, read with ``ListCoverage``.

        :param detector_id: The detector's ID.
        :param cluster_name: The cluster's name.
        :return: The cluster's coverage, as ``ListCoverage`` returns it, or ``None`` if GuardDuty
            doesn't list the cluster.
        """
        response = self._client.list_coverage(
            DetectorId=detector_id,
            FilterCriteria={
                "FilterCriterion": [
                    {
                        "CriterionKey": "EKS_CLUSTER_NAME",
                        "FilterCondition": {"Equals": [cluster_name]},
                    }
                ]
            },
        )
        # ListCoverage leaves Resources out when there is none.
        resources = response.get("Resources", [])
        return resources[0] if resources else None

    def get_findings(self, detector_id: str, finding_ids: List[str]) -> Dict[str, Any]:
        """
        Read findings with ``GetFindings``.

        :param detector_id: The detector's ID.
        :param finding_ids: The findings' IDs, 50 at most.
        :return: GetFindings' response, without its ``ResponseMetadata``.
        """
        response = self._client.get_findings(
            DetectorId=detector_id, FindingIds=finding_ids
        )
        response.pop("ResponseMetadata", None)
        return response

    def read(self, detector_id: str) -> DetectorState:
        """
        Read a detector with ``GetDetector``.

        :param detector_id: The detector's ID.
        :return: Its finding publishing frequency, and the status of each feature and additional
            configuration, named ``FEATURE`` and ``FEATURE/ADDITIONAL_CONFIGURATION``.
        """
        response = self._client.get_detector(DetectorId=detector_id)
        statuses = {}
        for feature in response.get("Features", []):
            statuses[feature["Name"]] = feature["Status"]
            for additional in feature.get("AdditionalConfiguration", []):
                statuses[f"{feature['Name']}/{additional['Name']}"] = additional[
                    "Status"
                ]
        return DetectorState(
            finding_publishing_frequency=response["FindingPublishingFrequency"],
            statuses=statuses,
        )


class RootModule:
    """
    The Terraform root in ``test_data`` that calls the module.
    """

    def __init__(self, path: str):
        """
        :param path: The root's directory.
        """
        self._path = path

    # --- Public properties ---

    @property
    def path(self) -> str:
        """
        :return: The root's directory.
        """
        return self._path

    # --- Public methods ---

    def managed_resources(self) -> List[str]:
        """
        The managed resources in the root's state: ``terraform state list``, without data sources.

        :return: Their addresses.
        :raise CalledProcessError: If ``terraform state list`` fails.
        """
        result = self._terraform("state", "list")
        return [
            address
            for address in result.stdout.split()
            if not (address.startswith("data.") or ".data." in address)
        ]

    def pending_changes(self) -> Optional[str]:
        """
        Plan the root, as it was last initialized, against what is deployed.

        :return: ``None`` when the plan has no changes, else the plan's text.
        :raise CalledProcessError: If ``terraform plan`` fails. Its ``stdout`` and ``stderr`` are text.
        """
        result = self._terraform(
            "plan",
            "-no-color",
            "-input=false",
            "-detailed-exitcode",
            "-var-file=terraform.tfvars",
            allowed_returncodes=(0, 2),
        )
        return None if result.returncode == 0 else result.stdout

    def plan(self) -> None:
        """
        Run ``terraform init`` and ``terraform plan`` in the root.

        :raise CalledProcessError: If either fails. Its ``stdout`` and ``stderr`` are text.
        """
        self._terraform("init", "-no-color", "-input=false")
        self._terraform(
            "plan", "-no-color", "-input=false", "-var-file=terraform.tfvars"
        )

    def prepare(
        self,
        aws_region: str,
        test_role_arn: Optional[str],
        aws_provider_version: str,
        inputs: ModuleInputs,
    ) -> None:
        """
        Write the root's ``terraform.tfvars`` and ``terraform.tf``, and remove what an earlier
        ``terraform init`` left, so the root starts with the provider version asked for.

        :param aws_region: The Region the root creates resources in.
        :param test_role_arn: The role the provider assumes, or ``None`` for the caller's credentials.
        :param aws_provider_version: The hashicorp/aws version constraint, such as ``~> 6.0``.
        :param inputs: The module's inputs to set.
        """
        self._remove_init_state()
        values = {"region": aws_region}
        if test_role_arn:
            values["role_arn"] = test_role_arn
        values.update(inputs.as_tfvars())
        tfvars = self._render_tfvars(values)
        with open(osp.join(self._path, "terraform.tfvars"), "w") as tfvars_file:
            tfvars_file.write(tfvars)
        with open(osp.join(self._path, "terraform.tf"), "w") as terraform_file:
            terraform_file.write(dedent(f"""
                    terraform {{
                      //noinspection HILUnresolvedReference
                      required_providers {{
                        aws = {{
                          source  = "hashicorp/aws"
                          version = "{aws_provider_version}"
                        }}
                      }}
                    }}
                    """))
        LOG.info("%s/terraform.tfvars:\n%s", self._path, tfvars)

    # --- Private methods ---

    @staticmethod
    def _render_tfvars(values: Dict[str, Any]) -> str:
        """
        Render values as a ``.tfvars`` file, aligned as ``terraform fmt`` aligns them, so that the
        pre-commit hook's ``terraform fmt -check -recursive`` passes after a test run.

        :param values: The values, by name. Strings and booleans.
        :return: One ``name = value`` line per value.
        """
        width = max(len(name) for name in values)
        return "".join(
            f"{name.ljust(width)} = {json.dumps(value)}\n"
            for name, value in values.items()
        )

    def _terraform(
        self, *args: str, allowed_returncodes: Tuple[int, ...] = (0,)
    ) -> CompletedProcess:
        """
        Run a Terraform command in the root, and log its output.

        :param args: The command's arguments, after ``terraform``.
        :param allowed_returncodes: The exit codes that aren't a failure.
        :return: The finished command, with ``stdout`` and ``stderr`` as text.
        :raise CalledProcessError: If it exits with any other code.
        """
        command = ["terraform", *args]
        result = run(command, cwd=self._path, capture_output=True, text=True)
        LOG.info("%s:\n%s%s", " ".join(command), result.stdout, result.stderr)
        if result.returncode not in allowed_returncodes:
            raise CalledProcessError(
                result.returncode, command, result.stdout, result.stderr
            )
        return result

    def _remove_init_state(self) -> None:
        """
        Remove the ``.terraform`` directory and ``.terraform.lock.hcl`` an earlier ``terraform init``
        left in the root, so the next ``terraform init`` installs the provider version
        ``terraform.tf`` asks for, not the one the lock file holds. Missing ones are skipped.

        :return: Nothing.
        """
        for name in (".terraform", ".terraform.lock.hcl"):
            state = osp.join(self._path, name)
            if osp.isdir(state):
                rmtree(state)
            elif osp.isfile(state):
                remove(state)
