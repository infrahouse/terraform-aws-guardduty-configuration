"""
Unit tests of the finding-shape check, ``scripts/check_finding_shape.py``. They need no AWS: a fake
GuardDuty client holds the findings.
"""

import copy
import io
import json
from typing import Any, Dict, Iterator, List, Optional, Sequence

import pytest
from botocore.exceptions import ClientError, NoCredentialsError

from scripts import check_finding_shape
from scripts.check_finding_shape import (
    INSTANCE_FINDING_TYPE,
    REQUIRED_FIELDS,
    RUNTIME_FINDING_TYPE,
    TEST_DOMAIN,
    FindingShape,
    FindingShapeCheck,
    InstanceOnlyFindingError,
    MissingFieldsError,
    NoRuntimeFindingError,
)

REGION = "us-west-2"
CLUSTER = "pytest-eks-0a1b2c3d"
INSTANCE_ID = "i-0123456789abcdef0"
IMAGE = "public.ecr.aws/docker/library/busybox:1.37.0"

# Where each required field sits in the findings below, as GetFindings returns them. The first real
# finding (2026-12-16) held the container in the workload's Containers and had no ContainerDetails.
FIELD_PATHS = {
    "cluster": ["Resource.EksClusterDetails.Name"],
    "node": ["Resource.InstanceDetails.InstanceId"],
    "workload name": ["Resource.KubernetesDetails.KubernetesWorkloadDetails.Name"],
    "workload namespace": [
        "Resource.KubernetesDetails.KubernetesWorkloadDetails.Namespace"
    ],
    "workload type": ["Resource.KubernetesDetails.KubernetesWorkloadDetails.Type"],
    "container name": [
        "Resource.KubernetesDetails.KubernetesWorkloadDetails.Containers[0].Name"
    ],
    "container image": [
        "Resource.KubernetesDetails.KubernetesWorkloadDetails.Containers[0].Image"
    ],
    "process name": ["Service.RuntimeDetails.Process.Name"],
    "process executable path": ["Service.RuntimeDetails.Process.ExecutablePath"],
    "process PID": ["Service.RuntimeDetails.Process.Pid"],
    "domain": ["Service.Action.DnsRequestAction.Domain"],
}


class Findings:
    """
    Findings as GetFindings returns them, and copies of them without some members.
    """

    @staticmethod
    def runtime(
        finding_id: str = "runtime-1",
        updated_at: str = "2026-12-15T10:05:00.000Z",
        cluster: str = CLUSTER,
        domain: str = TEST_DOMAIN,
    ) -> Dict[str, Any]:
        """
        A ``Backdoor:Runtime/C&CActivity.B!DNS`` finding that names every field, as GetFindings
        returns it: the members the first real finding had (2026-12-16), with made-up values.

        :param finding_id: The finding's ID.
        :param updated_at: When GuardDuty last updated it.
        :param cluster: The EKS cluster it names.
        :param domain: The domain the process resolved.
        :return: The finding.
        """
        return {
            "Id": finding_id,
            "Type": RUNTIME_FINDING_TYPE,
            "Region": REGION,
            "CreatedAt": "2026-12-15T10:00:00.000Z",
            "UpdatedAt": updated_at,
            "Resource": {
                "ResourceType": "EKSCluster",
                "EksClusterDetails": {"Name": cluster},
                "InstanceDetails": {
                    "InstanceId": INSTANCE_ID,
                    "InstanceType": "t3.medium",
                },
                "KubernetesDetails": {
                    "KubernetesWorkloadDetails": {
                        "Name": "c2-dns-5d8f7c9b4-x2x7q",
                        "Type": "pods",
                        "Uid": "0b9a7e1c-3f5d-4c2a-9e8b-7a6d5c4b3a21",
                        "Namespace": "finding-shape",
                        "Containers": [
                            {
                                "ContainerRuntime": "containerd",
                                "Id": "0123abcd",
                                "Name": "resolver",
                                "Image": IMAGE,
                                "ImagePrefix": "public.ecr.aws/docker/library",
                            }
                        ],
                    }
                },
            },
            "Service": {
                "Action": {
                    "ActionType": "DNS_REQUEST",
                    "DnsRequestAction": {"Domain": domain, "Protocol": "UDP"},
                },
                "RuntimeDetails": {
                    "Process": {
                        "Name": "nslookup",
                        "ExecutablePath": "/bin/nslookup",
                        "Pid": 4242,
                        "NamespacePid": 13,
                    }
                },
                "AdditionalInfo": {"Value": "{}", "Type": "default"},
            },
        }

    @staticmethod
    def instance(
        finding_id: str = "instance-1", domain: str = TEST_DOMAIN
    ) -> Dict[str, Any]:
        """
        A ``Backdoor:EC2/C&CActivity.B!DNS`` finding: it names the EC2 instance and nothing below it.

        :param finding_id: The finding's ID.
        :param domain: The domain the instance resolved.
        :return: The finding.
        """
        return {
            "Id": finding_id,
            "Type": INSTANCE_FINDING_TYPE,
            "Region": REGION,
            "CreatedAt": "2026-12-15T10:30:00.000Z",
            "UpdatedAt": "2026-12-15T10:30:00.000Z",
            "Resource": {
                "ResourceType": "Instance",
                "InstanceDetails": {"InstanceId": INSTANCE_ID},
            },
            "Service": {
                "Action": {
                    "ActionType": "DNS_REQUEST",
                    "DnsRequestAction": {"Domain": domain, "Protocol": "UDP"},
                },
                "AdditionalInfo": {"Value": "{}", "Type": "default"},
            },
        }

    @staticmethod
    def without(finding: Dict[str, Any], paths: Sequence[str]) -> Dict[str, Any]:
        """
        A copy of a finding without the members at the given paths.

        :param finding: The finding.
        :param paths: Dotted paths, as :data:`FIELD_PATHS` writes them.
        :return: The copy.
        """
        copied = copy.deepcopy(finding)
        for path in paths:
            parent: Any = copied
            names = path.replace("[0]", ".0").split(".")
            for name in names[:-1]:
                parent = parent[int(name)] if name.isdigit() else parent[name]
            del parent[names[-1]]
        return copied


class FakePaginator:
    """
    A boto3 paginator over pages that are already known.
    """

    def __init__(self, pages: List[Dict[str, Any]]):
        """
        :param pages: The pages it returns.
        """
        self._pages = pages

    def paginate(self, **_: Any) -> Iterator[Dict[str, Any]]:
        """
        :return: The pages.
        """
        return iter(self._pages)


class FakeGuardDuty:
    """
    A boto3 GuardDuty client of one Region, with the findings it is given.
    """

    @classmethod
    def check(cls, findings: List[Dict[str, Any]], **kwargs: Any) -> FindingShape:
        """
        Run the check on a Region with the given findings. What it prints is dropped, so that
        the tests' output doesn't show made-up field tables.

        :param findings: The Region's findings.
        :param kwargs: More arguments of :class:`FindingShapeCheck`.
        :return: The shape of the finding it checked.
        """
        return FindingShapeCheck(cls(findings), REGION, **kwargs).run(out=io.StringIO())

    def __init__(
        self,
        findings: List[Dict[str, Any]],
        detector_ids: Sequence[str] = ("detector-1",),
        page_size: int = 2,
    ):
        """
        :param findings: The Region's findings.
        :param detector_ids: The Region's detectors; empty for a Region without one.
        :param page_size: How many finding IDs a page of ListFindings holds, so tests page.
        """
        self._findings = {finding["Id"]: finding for finding in findings}
        self._detector_ids = list(detector_ids)
        self._page_size = page_size
        self.list_findings_criteria: List[Dict[str, Any]] = []

    def get_paginator(self, operation: str) -> Any:
        """
        :param operation: ``list_detectors`` or ``list_findings``.
        :return: A paginator for it.
        """
        if operation == "list_detectors":
            return FakePaginator([{"DetectorIds": self._detector_ids}])
        return self

    def paginate(
        self,
        DetectorId: str,
        FindingCriteria: Dict[str, Any],
        SortCriteria: Dict[str, str],
    ) -> Iterator[Dict[str, Any]]:
        """
        ListFindings, filtered by type and sorted by ``updatedAt``, newest first.

        :param DetectorId: The detector's ID, which must be one of the Region's.
        :param FindingCriteria: The criteria; only ``type``'s ``Equals`` is applied.
        :param SortCriteria: The sort, which must be ``updatedAt``, newest first.
        :return: Pages of finding IDs.
        """
        assert DetectorId in self._detector_ids
        assert SortCriteria == {"AttributeName": "updatedAt", "OrderBy": "DESC"}
        self.list_findings_criteria.append(FindingCriteria)
        types = FindingCriteria["Criterion"]["type"]["Equals"]
        ids = [
            finding["Id"]
            for finding in sorted(
                self._findings.values(), key=lambda f: f["UpdatedAt"], reverse=True
            )
            if finding["Type"] in types
        ]
        for start in range(0, len(ids), self._page_size):
            yield {"FindingIds": ids[start : start + self._page_size]}

    def get_findings(self, DetectorId: str, FindingIds: List[str]) -> Dict[str, Any]:
        """
        GetFindings: the findings, in no particular order.

        :param DetectorId: The detector's ID, which must be one of the Region's.
        :param FindingIds: The findings' IDs, 50 at most.
        :return: The response.
        """
        assert DetectorId in self._detector_ids
        assert len(FindingIds) <= 50
        return {"Findings": [self._findings[i] for i in reversed(FindingIds)]}


def test_required_fields_are_the_fields_of_this_test() -> None:
    """
    The check requires exactly the fields IH-235 names, at the members these tests put them.
    """
    assert {field.label: list(field.paths) for field in REQUIRED_FIELDS} == FIELD_PATHS


def test_complete_finding_passes() -> None:
    """
    A runtime finding that names every field passes, and the check prints every field's value.
    """
    out = io.StringIO()
    shape = FindingShapeCheck(FakeGuardDuty([Findings.runtime()]), REGION).run(out=out)

    assert shape.finding_id == "runtime-1"
    assert shape.missing == []
    values = {value.field.label: value.value for value in shape.values}
    assert values == {
        "cluster": CLUSTER,
        "node": INSTANCE_ID,
        "workload name": "c2-dns-5d8f7c9b4-x2x7q",
        "workload namespace": "finding-shape",
        "workload type": "pods",
        "container name": "resolver",
        "container image": IMAGE,
        "process name": "nslookup",
        "process executable path": "/bin/nslookup",
        "process PID": 4242,
        "domain": TEST_DOMAIN,
    }
    output = out.getvalue()
    assert "runtime-1" in output
    for value in values.values():
        assert str(value) in output


def test_table_has_field_path_and_value() -> None:
    """
    The table has one row per field: the field, where the finding holds it, and its value.
    """
    table = FindingShape(Findings.runtime()).table().splitlines()

    assert [cell.strip() for cell in table[0].strip("|").split("|")] == [
        "Field",
        "Where the finding holds it",
        "Value",
    ]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in table[2:]]
    assert len(rows) == len(REQUIRED_FIELDS)
    assert ["process PID", "Service.RuntimeDetails.Process.Pid", "4242"] in rows
    assert [
        "container name",
        "Resource.KubernetesDetails.KubernetesWorkloadDetails.Containers[0].Name",
        "resolver",
    ] in rows


def test_container_details_are_not_read() -> None:
    """
    The container is read from the workload's ``Containers``, where the first real finding held
    it. ``Resource.ContainerDetails``, which that finding didn't have, doesn't count.
    """
    finding = Findings.without(Findings.runtime(), FIELD_PATHS["container name"])
    finding["Resource"]["ContainerDetails"] = {"Name": "resolver", "Image": IMAGE}

    with pytest.raises(MissingFieldsError) as error:
        FakeGuardDuty.check([finding])

    assert "container name" in str(error.value)


@pytest.mark.parametrize("label", list(FIELD_PATHS), ids=list(FIELD_PATHS))
def test_missing_field_fails(label: str) -> None:
    """
    A runtime finding without one of the fields fails, and the message names that field and
    where it was looked for.
    """
    finding = Findings.without(Findings.runtime(), FIELD_PATHS[label])

    with pytest.raises(MissingFieldsError) as error:
        FakeGuardDuty.check([finding])

    message = str(error.value)
    assert label in message
    for path in FIELD_PATHS[label]:
        assert path in message
    assert error.value.exit_code == 1


def test_empty_value_is_missing() -> None:
    """
    An empty string names nothing: the field counts as missing.
    """
    finding = Findings.runtime()
    finding["Service"]["RuntimeDetails"]["Process"]["ExecutablePath"] = ""

    with pytest.raises(MissingFieldsError) as error:
        FakeGuardDuty.check([finding])

    assert "process executable path" in str(error.value)


def test_instance_only_finding_fails() -> None:
    """
    When the Region has only the instance-only finding for the domain, the check fails and says
    so: that finding names the instance and nothing below it.
    """
    with pytest.raises(InstanceOnlyFindingError) as error:
        FakeGuardDuty.check([Findings.instance()])

    message = str(error.value)
    assert INSTANCE_FINDING_TYPE in message
    assert RUNTIME_FINDING_TYPE in message
    assert INSTANCE_ID in message
    assert error.value.exit_code == 4


def test_runtime_finding_is_checked_when_both_exist() -> None:
    """
    When both findings exist, the runtime finding is the one checked, even if the instance-only
    finding is newer.
    """
    shape = FakeGuardDuty.check([Findings.runtime(), Findings.instance()])

    assert shape.finding_id == "runtime-1"
    assert shape.missing == []


def test_no_finding_fails() -> None:
    """
    A Region with no runtime finding and no instance-only finding for the domain fails, with a
    message that names the Region, the finding type and the domain.
    """
    with pytest.raises(NoRuntimeFindingError) as error:
        FakeGuardDuty.check([])

    message = str(error.value)
    assert REGION in message
    assert RUNTIME_FINDING_TYPE in message
    assert TEST_DOMAIN in message
    assert error.value.exit_code == 3


def test_no_detector_fails() -> None:
    """
    A Region without a GuardDuty detector has no finding, and the message says why.
    """
    with pytest.raises(NoRuntimeFindingError) as error:
        FindingShapeCheck(FakeGuardDuty([], detector_ids=()), REGION).run(
            out=io.StringIO()
        )

    assert "no GuardDuty detector" in str(error.value)


def test_findings_for_another_domain_are_not_checked() -> None:
    """
    Findings for another domain are neither checked nor reported as the instance-only finding.
    """
    with pytest.raises(NoRuntimeFindingError):
        FakeGuardDuty.check(
            [
                Findings.runtime(domain="example.com"),
                Findings.instance(domain="example.com"),
            ]
        )


def test_domain_matches_without_trailing_dot_or_case() -> None:
    """
    A domain written as a fully qualified name, or in other case, is the same domain.
    """
    shape = FakeGuardDuty.check([Findings.runtime(domain="GuardDutyC2ActivityB.com.")])

    assert shape.finding_id == "runtime-1"


def test_newest_runtime_finding_is_checked() -> None:
    """
    Of several runtime findings for the domain, the most recently updated one is checked, even
    beyond the first page of ListFindings.
    """
    older = Findings.runtime("runtime-old", updated_at="2026-12-15T09:00:00.000Z")
    newest = Findings.without(
        Findings.runtime("runtime-new", updated_at="2026-12-15T11:00:00.000Z"),
        FIELD_PATHS["process PID"],
    )
    others = [
        Findings.runtime(
            f"other-{n}", updated_at=f"2026-12-15T10:0{n}:00.000Z", domain="example.com"
        )
        for n in range(5)
    ]

    with pytest.raises(MissingFieldsError) as error:
        FakeGuardDuty.check([older, *others, newest])

    assert "runtime-new" in str(error.value)


def test_sample_findings_are_not_checked() -> None:
    """
    GuardDuty's sample findings name every field with made-up values: the check skips them.
    """
    sample = Findings.runtime("sample-1", updated_at="2026-12-15T12:00:00.000Z")
    sample["Service"]["AdditionalInfo"] = {
        "Value": json.dumps({"sample": True}),
        "Type": "default",
    }

    shape = FakeGuardDuty.check([Findings.runtime(), sample])

    assert shape.finding_id == "runtime-1"


def test_cluster_narrows_the_findings() -> None:
    """
    Given a cluster, the check reads the newest runtime finding of that cluster only.
    """
    ours = Findings.runtime("ours", updated_at="2026-12-15T10:00:00.000Z")
    theirs = Findings.runtime(
        "theirs", updated_at="2026-12-15T11:00:00.000Z", cluster="another"
    )

    shape = FakeGuardDuty.check([ours, theirs], cluster_name=CLUSTER)

    assert shape.finding_id == "ours"


def test_only_finding_types_of_the_check_are_listed() -> None:
    """
    The check asks GuardDuty for the two finding types it knows, and for no other.
    """
    client = FakeGuardDuty([Findings.instance()])

    with pytest.raises(InstanceOnlyFindingError):
        FindingShapeCheck(client, REGION).run(out=io.StringIO())

    assert [
        criteria["Criterion"]["type"]["Equals"]
        for criteria in client.list_findings_criteria
    ] == [[RUNTIME_FINDING_TYPE], [INSTANCE_FINDING_TYPE]]


@pytest.mark.parametrize(
    "findings, exit_code, message",
    [
        ([Findings.runtime()], 0, "PASS"),
        (
            [Findings.without(Findings.runtime(), FIELD_PATHS["process PID"])],
            1,
            "process PID",
        ),
        ([], 3, "has no"),
        ([Findings.instance()], 4, INSTANCE_FINDING_TYPE),
    ],
    ids=["passes", "missing-field", "no-finding", "instance-only"],
)
def test_command_exit_codes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    findings: List[Dict[str, Any]],
    exit_code: int,
    message: str,
) -> None:
    """
    The command exits with 0 when the finding names every field, and with a code of its own,
    and a message that says which, otherwise.
    """
    clients: List[Optional[str]] = []

    def client(service: str, region_name: Optional[str] = None) -> FakeGuardDuty:
        """
        boto3.client, for the command: a fake GuardDuty client with the test's findings.

        :param service: The service, which must be ``guardduty``.
        :param region_name: The Region the command asks for; recorded.
        :return: The fake client.
        """
        clients.append(region_name)
        assert service == "guardduty"
        return FakeGuardDuty(findings)

    monkeypatch.setattr(check_finding_shape.boto3, "client", client)

    assert check_finding_shape.main(["--region", REGION]) == exit_code

    assert clients == [REGION]
    output = capsys.readouterr()
    assert message in output.out + output.err


@pytest.mark.parametrize(
    "error, message",
    [
        (
            ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
                "ListDetectors",
            ),
            "AccessDeniedException",
        ),
        (NoCredentialsError(), "Unable to locate credentials"),
    ],
    ids=["access-denied", "no-credentials"],
)
def test_command_exits_with_5_on_an_aws_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    error: Exception,
    message: str,
) -> None:
    """
    An error from AWS, such as a denied call or missing credentials, exits with a code of its
    own, 5, and AWS's message, not with a traceback and 1, which means a missing field.
    """

    class FailingGuardDuty(FakeGuardDuty):
        """
        A GuardDuty client whose every call fails.
        """

        def get_paginator(self, operation: str) -> Any:
            """
            :param operation: The operation.
            :raise Exception: The test's error.
            """
            raise error

    monkeypatch.setattr(
        check_finding_shape.boto3,
        "client",
        lambda service, region_name=None: FailingGuardDuty([]),
    )

    assert check_finding_shape.main(["--region", REGION]) == 5

    assert message in capsys.readouterr().err


def test_command_requires_a_region(capsys: pytest.CaptureFixture) -> None:
    """
    The command needs a Region, and says so.
    """
    with pytest.raises(SystemExit) as error:
        check_finding_shape.main([])

    assert error.value.code == 2
    assert "--region" in capsys.readouterr().err
