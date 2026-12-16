#!/usr/bin/env python3
"""
Check what GuardDuty's finding from a Kubernetes pod names.

GuardDuty's finding from DNS logs, ``Backdoor:EC2/C&CActivity.B!DNS``, names the EC2 instance and
nothing below it. With Runtime Monitoring's agent on the node, GuardDuty also reports
``Backdoor:Runtime/C&CActivity.B!DNS``, which should name the pod, its container and its process.
The check reads the newest runtime finding for a domain, GuardDuty's test domain by default,
through GuardDuty's API, prints its fields, and fails unless it names all of them.

Run it with the credentials of the account to check::

    python3 check_finding_shape.py --region us-west-2

It needs Python 3 and boto3, and permission for ``guardduty:ListDetectors``,
``guardduty:ListFindings`` and ``guardduty:GetFindings``. It exits with:

- 0 when the finding names every field;
- 1 when it lacks a field;
- 2 when the command line is wrong;
- 3 when the Region has no runtime finding for the domain;
- 4 when the Region has only the instance-only finding for the domain;
- 5 when AWS answers with an error, such as missing credentials or a denied call.
"""

import argparse
import json
import sys
from dataclasses import dataclass
from typing import IO, Any, Dict, Iterator, List, Optional, Sequence, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError

RUNTIME_FINDING_TYPE = "Backdoor:Runtime/C&CActivity.B!DNS"
INSTANCE_FINDING_TYPE = "Backdoor:EC2/C&CActivity.B!DNS"
# GuardDuty's domain for testing Backdoor:Runtime/C&CActivity.B!DNS:
# https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html
TEST_DOMAIN = "guarddutyc2activityb.com"

# GetFindings takes at most 50 finding IDs.
GET_FINDINGS_MAX_IDS = 50
# The command's exit code when AWS answers with an error.
AWS_ERROR_EXIT_CODE = 5
MISSING = "MISSING"


class FindingShapeError(Exception):
    """
    The check failed. ``exit_code`` is the command's exit code for it.
    """

    exit_code = 1


class MissingFieldsError(FindingShapeError):
    """
    The runtime finding lacks one of the fields the check requires.
    """

    exit_code = 1


class NoRuntimeFindingError(FindingShapeError):
    """
    The Region has no runtime finding for the domain, and no instance-only finding either.
    """

    exit_code = 3


class InstanceOnlyFindingError(FindingShapeError):
    """
    The Region has the instance-only finding for the domain, and no runtime finding.
    """

    exit_code = 4


@dataclass(frozen=True)
class Field:
    """
    A field the runtime finding must name: its label, and the members of GetFindings' response
    that may hold it, in the order they are read. ``[0]`` is a list's first item.
    """

    label: str
    paths: Tuple[str, ...]


@dataclass(frozen=True)
class FieldValue:
    """
    A field as one finding has it.
    """

    field: Field
    path: Optional[str]
    value: Any

    # --- Public properties ---

    @property
    def is_missing(self) -> bool:
        """
        :return: Whether the finding lacks the field: no member holds a value, or only an empty one.
        """
        return self.path is None

    @property
    def where(self) -> str:
        """
        :return: The member that holds the value, or every member that was read when none does.
        """
        return self.path if self.path is not None else " or ".join(self.field.paths)


WORKLOAD = "Resource.KubernetesDetails.KubernetesWorkloadDetails"
PROCESS = "Service.RuntimeDetails.Process"
REQUIRED_FIELDS = (
    Field("cluster", ("Resource.EksClusterDetails.Name",)),
    Field("node", ("Resource.InstanceDetails.InstanceId",)),
    Field("workload name", (f"{WORKLOAD}.Name",)),
    Field("workload namespace", (f"{WORKLOAD}.Namespace",)),
    Field("workload type", (f"{WORKLOAD}.Type",)),
    # The first real finding (2026-12-16) held the container here, and had no
    # Resource.ContainerDetails.
    Field("container name", (f"{WORKLOAD}.Containers[0].Name",)),
    Field("container image", (f"{WORKLOAD}.Containers[0].Image",)),
    Field("process name", (f"{PROCESS}.Name",)),
    Field("process executable path", (f"{PROCESS}.ExecutablePath",)),
    Field("process PID", (f"{PROCESS}.Pid",)),
    Field("domain", ("Service.Action.DnsRequestAction.Domain",)),
)


class FindingShape:
    """
    The fields the check requires, as one runtime finding names them.
    """

    def __init__(self, finding: Dict[str, Any]):
        """
        :param finding: The finding, as GetFindings returns it.
        """
        self._finding = finding

    # --- Public properties ---

    @property
    def finding(self) -> Dict[str, Any]:
        """
        :return: The finding, as GetFindings returned it.
        """
        return self._finding

    @property
    def finding_id(self) -> str:
        """
        :return: The finding's ID.
        """
        return self._finding["Id"]

    @property
    def missing(self) -> List[FieldValue]:
        """
        :return: The fields the finding lacks, in the order of :data:`REQUIRED_FIELDS`.
        """
        return [value for value in self.values if value.is_missing]

    @property
    def values(self) -> List[FieldValue]:
        """
        :return: Every required field, as the finding has it, in the order of
            :data:`REQUIRED_FIELDS`.
        """
        return [self._value(field) for field in REQUIRED_FIELDS]

    # --- Public methods ---

    @staticmethod
    def lookup(document: Any, path: str) -> Any:
        """
        Read a member of a document by its dotted path.

        :param document: The document: dictionaries and lists.
        :param path: The path, such as ``Resource.ContainerDetails.Name`` or
            ``Resource.KubernetesDetails.KubernetesWorkloadDetails.Containers[0].Name``.
        :return: The member's value, or ``None`` if the document doesn't have it.
        """
        current = document
        for name in path.split("."):
            index = None
            if name.endswith("]"):
                name, _, position = name[:-1].partition("[")
                index = int(position)
            if not isinstance(current, dict) or name not in current:
                return None
            current = current[name]
            if index is not None:
                if not isinstance(current, list) or len(current) <= index:
                    return None
                current = current[index]
        return current

    def table(self) -> str:
        """
        The fields as a Markdown table: the field, where the finding holds it, and its value.

        :return: The table, one line per row.
        """
        rows = [("Field", "Where the finding holds it", "Value")]
        for value in self.values:
            shown = MISSING if value.is_missing else str(value.value)
            rows.append((value.field.label, value.where, shown))
        widths = [max(len(row[column]) for row in rows) for column in range(3)]
        lines = [self._row(rows[0], widths)]
        lines.append("|" + "|".join("-" * (width + 2) for width in widths) + "|")
        lines.extend(self._row(row, widths) for row in rows[1:])
        return "\n".join(lines)

    def verify(self) -> None:
        """
        Check that the finding names every required field.

        :raise MissingFieldsError: If it lacks one; the message names each it lacks.
        """
        missing = self.missing
        if missing:
            lacks = "; ".join(
                f"{value.field.label} ({value.where})" for value in missing
            )
            raise MissingFieldsError(
                f"The {RUNTIME_FINDING_TYPE} finding {self.finding_id} lacks: {lacks}"
            )

    # --- Private methods ---

    def _value(self, field: Field) -> FieldValue:
        """
        Read a field: the first of its members that holds a value.

        :param field: The field.
        :return: Its value, and the member that holds it; no member when none does.
        """
        for path in field.paths:
            value = self.lookup(self._finding, path)
            if value is not None and value != "":
                return FieldValue(field=field, path=path, value=value)
        return FieldValue(field=field, path=None, value=None)

    @staticmethod
    def _row(cells: Sequence[str], widths: Sequence[int]) -> str:
        """
        :param cells: A row's cells.
        :param widths: Each column's width.
        :return: The row as a line of a Markdown table, padded to the widths.
        """
        return (
            "| "
            + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths))
            + " |"
        )


class GuardDutyFindings:
    """
    The findings of one Region, read through GuardDuty's API. A list the API leaves out of a
    response counts as empty.
    """

    def __init__(self, client: Any):
        """
        :param client: A boto3 GuardDuty client for the Region.
        """
        self._client = client

    # --- Public properties ---

    @property
    def detector_ids(self) -> List[str]:
        """
        :return: The IDs of the Region's detectors. GuardDuty allows at most one.
        """
        ids: List[str] = []
        for page in self._client.get_paginator("list_detectors").paginate():
            ids.extend(page.get("DetectorIds", []))
        return ids

    # --- Public methods ---

    def newest(
        self,
        finding_type: str,
        domain: str,
        cluster_name: Optional[str] = None,
        instance_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        The most recently updated finding of a type for a domain. Sample findings are skipped.

        :param finding_type: The finding type, such as :data:`RUNTIME_FINDING_TYPE`.
        :param domain: The domain the finding's DNS request asked for. Case and a trailing dot
            don't matter. A finding that names no domain counts as one for it.
        :param cluster_name: If given, only a finding that names this EKS cluster.
        :param instance_id: If given, only a finding that names this EC2 instance.
        :return: The finding, as GetFindings returns it, or ``None`` if there is none.
        """
        found: List[Dict[str, Any]] = []
        for detector_id in self.detector_ids:
            for finding in self._newest_first(detector_id, finding_type):
                if self._matches(finding, domain, cluster_name, instance_id):
                    found.append(finding)
                    break
        if not found:
            return None
        return max(found, key=lambda finding: finding["UpdatedAt"])

    # --- Private methods ---

    def _newest_first(
        self, detector_id: str, finding_type: str
    ) -> Iterator[Dict[str, Any]]:
        """
        The detector's findings of a type, most recently updated first.

        :param detector_id: The detector's ID.
        :param finding_type: The finding type.
        :return: The findings, as GetFindings returns them, read a page at a time.
        """
        pages = self._client.get_paginator("list_findings").paginate(
            DetectorId=detector_id,
            FindingCriteria={"Criterion": {"type": {"Equals": [finding_type]}}},
            SortCriteria={"AttributeName": "updatedAt", "OrderBy": "DESC"},
        )
        for page in pages:
            ids = page.get("FindingIds", [])
            for start in range(0, len(ids), GET_FINDINGS_MAX_IDS):
                response = self._client.get_findings(
                    DetectorId=detector_id,
                    FindingIds=ids[start : start + GET_FINDINGS_MAX_IDS],
                )
                yield from sorted(
                    response.get("Findings", []),
                    key=lambda finding: finding["UpdatedAt"],
                    reverse=True,
                )

    @classmethod
    def _matches(
        cls,
        finding: Dict[str, Any],
        domain: str,
        cluster_name: Optional[str],
        instance_id: Optional[str],
    ) -> bool:
        """
        :param finding: A finding, as GetFindings returns it.
        :param domain: The domain it must be for. A finding that names no domain is kept, so that
            the check reports the domain as missing instead of reporting no finding.
        :param cluster_name: The cluster it must name, if any.
        :param instance_id: The instance it must name, if any.
        :return: Whether it is a real finding for the domain that names them.
        """
        lookup = FindingShape.lookup
        requested = lookup(finding, "Service.Action.DnsRequestAction.Domain")
        if requested and cls._normalize(requested) != cls._normalize(domain):
            return False
        if cls._is_sample(finding):
            return False
        if (
            cluster_name is not None
            and lookup(finding, "Resource.EksClusterDetails.Name") != cluster_name
        ):
            return False
        if (
            instance_id is not None
            and lookup(finding, "Resource.InstanceDetails.InstanceId") != instance_id
        ):
            return False
        return True

    @staticmethod
    def _is_sample(finding: Dict[str, Any]) -> bool:
        """
        :param finding: A finding, as GetFindings returns it.
        :return: Whether it is one of GuardDuty's sample findings, which name made-up resources.
        """
        additional = FindingShape.lookup(finding, "Service.AdditionalInfo.Value")
        if not additional:
            return False
        try:
            info = json.loads(additional)
        except json.JSONDecodeError:
            return False
        return isinstance(info, dict) and info.get("sample") is True

    @staticmethod
    def _normalize(domain: Optional[str]) -> Optional[str]:
        """
        :param domain: A domain, or ``None``.
        :return: The domain in lower case, without a trailing dot.
        """
        return domain.rstrip(".").lower() if domain else domain


class FindingShapeCheck:
    """
    The check: read the newest runtime finding for a domain, print its fields, and fail unless it
    names every one.
    """

    def __init__(
        self,
        client: Any,
        region: str,
        domain: str = TEST_DOMAIN,
        cluster_name: Optional[str] = None,
    ):
        """
        :param client: A boto3 GuardDuty client for the Region.
        :param region: The Region, for the messages.
        :param domain: The domain the finding's DNS request asked for.
        :param cluster_name: If given, only a finding that names this EKS cluster.
        """
        self._findings = GuardDutyFindings(client)
        self._region = region
        self._domain = domain
        self._cluster_name = cluster_name

    # --- Public methods ---

    def run(self, out: Optional[IO[str]] = None) -> FindingShape:
        """
        Read the newest runtime finding, print its fields, and check them.

        :param out: Where to print the finding's ID and its fields. By default, standard output.
        :return: The finding's fields, when it names every one.
        :raise NoRuntimeFindingError: If the Region has no runtime finding for the domain.
        :raise InstanceOnlyFindingError: If it has only the instance-only finding for the domain.
        :raise MissingFieldsError: If the runtime finding lacks a field.
        """
        out = out if out is not None else sys.stdout
        shape = self.find()
        finding = shape.finding
        print(
            f"The newest {RUNTIME_FINDING_TYPE} finding for {self._domain} in "
            f"{self._region}: {finding['Id']}, created {finding.get('CreatedAt')}, "
            f"updated {finding.get('UpdatedAt')}",
            file=out,
        )
        print(shape.table(), file=out)
        shape.verify()
        return shape

    def find(self) -> FindingShape:
        """
        Read the newest runtime finding for the domain.

        :return: Its fields.
        :raise NoRuntimeFindingError: If the Region has no runtime finding for the domain.
        :raise InstanceOnlyFindingError: If it has only the instance-only finding for the domain.
        """
        if not self._findings.detector_ids:
            raise NoRuntimeFindingError(
                f"{self._region} has no {RUNTIME_FINDING_TYPE} finding: it has no GuardDuty "
                "detector."
            )
        finding = self._findings.newest(
            RUNTIME_FINDING_TYPE, self._domain, cluster_name=self._cluster_name
        )
        if finding is not None:
            return FindingShape(finding)
        instance = self._findings.newest(INSTANCE_FINDING_TYPE, self._domain)
        scope = f" of cluster {self._cluster_name}" if self._cluster_name else ""
        if instance is not None:
            instance_id = FindingShape.lookup(
                instance, "Resource.InstanceDetails.InstanceId"
            )
            raise InstanceOnlyFindingError(
                f"{self._region} has no {RUNTIME_FINDING_TYPE} finding{scope} for "
                f"{self._domain}, only the instance-only finding {INSTANCE_FINDING_TYPE} "
                f"{instance['Id']}, which names the EC2 instance {instance_id} and nothing "
                "below it. GuardDuty names the pod, its container and its process only when "
                "Runtime Monitoring's agent runs on the node."
            )
        raise NoRuntimeFindingError(
            f"{self._region} has no {RUNTIME_FINDING_TYPE} finding{scope} for "
            f"{self._domain}, and no {INSTANCE_FINDING_TYPE} finding either."
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    """
    The command: check the newest runtime finding of a Region.

    :param argv: The command's arguments, without the program's name. By default, the process's.
    :return: The exit code.
    """
    parser = argparse.ArgumentParser(
        description=(
            f"Check that the newest {RUNTIME_FINDING_TYPE} finding names the Kubernetes "
            "cluster, node, workload, container and process."
        )
    )
    parser.add_argument("--region", required=True, help="The AWS Region to check.")
    parser.add_argument(
        "--domain",
        default=TEST_DOMAIN,
        help=f"The domain the finding is for. Default: {TEST_DOMAIN}, GuardDuty's test domain.",
    )
    args = parser.parse_args(argv)
    try:
        client = boto3.client("guardduty", region_name=args.region)
        FindingShapeCheck(client, args.region, domain=args.domain).run()
    except FindingShapeError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return error.exit_code
    except (BotoCoreError, ClientError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return AWS_ERROR_EXIT_CODE
    print("PASS: the finding names every field.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
