"""
The finding-shape test. On the ``eks`` fixture's cluster it applies the module as README's
"Kubernetes on EC2" example does, turns on the new Security Hub, waits until GuardDuty covers the
cluster, runs a pod that resolves GuardDuty's test domain, and runs the finding-shape check on the
runtime finding GuardDuty reports for it. It writes the evidence of each step as the step completes.
"""

from os import path as osp
from typing import Any, Dict, Optional, Tuple

from pytest_infrahouse import terraform_apply

from scripts.check_finding_shape import (
    RUNTIME_FINDING_TYPE,
    TEST_DOMAIN,
    FindingShapeCheck,
    GuardDutyFindings,
)
from tests.conftest import TERRAFORM_ROOT_DIR
from tests.finding_shape import (
    AGENT_DAEMONSET,
    LOG,
    WORKLOAD_CONTAINER,
    WORKLOAD_IMAGE,
    WORKLOAD_NAME,
    WORKLOAD_NAMESPACE,
    BoundedWait,
    C2DnsWorkload,
    Evidence,
    KubernetesApi,
    SecurityHubV2,
    TerraformRoot,
)
from tests.helpers import GuardDuty, RootModule
from tests.test_module import AWS_PROVIDER_VERSIONS, CONFIGURATIONS

# README's "Kubernetes on EC2" example, on the latest hashicorp/aws the module allows.
MODULE_INPUTS = CONFIGURATIONS["kubernetes"]
AWS_PROVIDER_VERSION = AWS_PROVIDER_VERSIONS["aws-6-latest"]

# How long the test waits, at most, in seconds, and how often it checks.
COVERAGE_TIMEOUT = 30 * 60
COVERAGE_INTERVAL = 30
RUNTIME_FINDING_TIMEOUT = 60 * 60
FINDING_INTERVAL = 60


def test_finding_shape(
    eks: Dict[str, Any],
    boto3_session: Any,
    aws_region: str,
    test_role_arn: Optional[str],
    keep_after: bool,
    evidence_dir: str,
    guardduty: GuardDuty,
) -> None:
    """
    A GuardDuty finding from a pod names the pod, its container and its process.
    """
    evidence = Evidence(evidence_dir)
    outputs = {name: output["value"] for name, output in eks.items()}
    cluster_name = outputs["cluster_name"]
    eks_client = boto3_session.client("eks", region_name=aws_region)
    guardduty_client = boto3_session.client("guardduty", region_name=aws_region)
    security_hub = SecurityHubV2(
        boto3_session.client("securityhub", region_name=aws_region)
    )

    # 1. The eks fixture's cluster is up.
    cluster = eks_client.describe_cluster(name=cluster_name)["cluster"]
    nodegroup = eks_client.describe_nodegroup(
        clusterName=cluster_name, nodegroupName=outputs["node_group_name"]
    )["nodegroup"]
    assert cluster["status"] == "ACTIVE", f"Cluster {cluster_name}: {cluster['status']}"
    assert nodegroup["status"] == "ACTIVE", f"Node group: {nodegroup['status']}"
    evidence.record(
        "cluster",
        {
            "kubernetes_version": cluster["version"],
            "platform_version": cluster["platformVersion"],
            "node_instance_type": outputs["node_instance_type"],
            "node_count": outputs["node_count"],
        },
    )

    with KubernetesApi(
        boto3_session,
        aws_region,
        cluster_name,
        outputs["cluster_endpoint"],
        outputs["cluster_certificate_authority_data"],
    ) as kubernetes:
        nodes = kubernetes.node_instance_ids()
        assert len(nodes) == outputs["node_count"], f"Nodes: {nodes}"
        LOG.info("Cluster %s is up, with %d nodes", cluster_name, len(nodes))

        # 2. The module, as README's "Kubernetes on EC2" example applies it.
        assert guardduty.detector_ids == [], (
            f"{aws_region} already has a GuardDuty detector, so the module can't create one. "
            "Another test may be running in this account, or an interrupted one left it."
        )
        assert not security_hub.is_enabled, f"{aws_region} already has Security Hub"
        root = RootModule(osp.join(TERRAFORM_ROOT_DIR, "guardduty-configuration"))
        root.prepare(aws_region, test_role_arn, AWS_PROVIDER_VERSION, MODULE_INPUTS)
        with terraform_apply(root.path, destroy_after=not keep_after, json_output=True):
            evidence.record("module_inputs", MODULE_INPUTS.as_tfvars())
            evidence.record(
                "versions",
                {
                    "hashicorp_aws": TerraformRoot(root.path).provider_version(),
                    "kubernetes": cluster["version"],
                    "eks_platform": cluster["platformVersion"],
                },
            )
            detector_ids = guardduty.detector_ids
            assert (
                len(detector_ids) == 1
            ), f"Expected one detector, found {detector_ids}"

            # 3. The new Security Hub, in the test's own Terraform.
            security_hub_root = TerraformRoot(
                osp.join(TERRAFORM_ROOT_DIR, "security-hub")
            )
            tfvars: Dict[str, Any] = {"region": aws_region}
            if test_role_arn:
                tfvars["role_arn"] = test_role_arn
            security_hub_root.write_tfvars(tfvars)
            with terraform_apply(
                security_hub_root.path, destroy_after=not keep_after, json_output=True
            ):
                assert (
                    security_hub.is_enabled
                ), "DescribeSecurityHubV2 finds no Security Hub"

                # 4. GuardDuty covers the cluster.
                def covered() -> Tuple[Optional[Dict[str, Any]], str]:
                    resource = guardduty.cluster_coverage(detector_ids[0], cluster_name)
                    if resource is None:
                        return None, "ListCoverage doesn't list the cluster yet"
                    details = resource["ResourceDetails"]["EksClusterDetails"]
                    addon = details.get("AddonDetails", {})
                    state = (
                        f"{resource['CoverageStatus']}, add-on "
                        f"{addon.get('AddonVersion')} {addon.get('AddonStatus')}, "
                        f"{details.get('CoveredNodes')} of {len(nodes)} nodes covered, "
                        f"issue: {resource.get('Issue')}"
                    )
                    done = (
                        resource["CoverageStatus"] == "HEALTHY"
                        and addon.get("AddonVersion")
                        and details.get("CoveredNodes", 0) >= len(nodes)
                    )
                    return (resource if done else None), state

                resource = BoundedWait(
                    f"GuardDuty to report cluster {cluster_name} HEALTHY, with its add-on and "
                    "every node covered",
                    COVERAGE_TIMEOUT,
                    COVERAGE_INTERVAL,
                ).until(covered)
                evidence.record_timing("cluster_covered", Evidence.now())
                evidence.write("guardduty-coverage.json", resource)
                addon = eks_client.describe_addon(
                    clusterName=cluster_name, addonName=AGENT_DAEMONSET
                )["addon"]
                evidence.record(
                    "guardduty_agent",
                    {
                        "addon_version": addon["addonVersion"],
                        "coverage": resource["ResourceDetails"]["EksClusterDetails"],
                        "daemonset": kubernetes.daemonset(AGENT_DAEMONSET),
                    },
                )

                # 5. The workload resolves the test domain; the check runs on the runtime finding.
                workload = C2DnsWorkload(kubernetes, TEST_DOMAIN)
                with workload.deployed(keep=keep_after) as pod:
                    container = pod["status"]["containerStatuses"][0]
                    evidence.record(
                        "workload",
                        {
                            "namespace": WORKLOAD_NAMESPACE,
                            "deployment": WORKLOAD_NAME,
                            "pod": pod["metadata"]["name"],
                            "container": WORKLOAD_CONTAINER,
                            "image": WORKLOAD_IMAGE,
                            "node": pod["spec"]["nodeName"],
                        },
                    )
                    evidence.record_timing(
                        "first_dns_request", container["state"]["running"]["startedAt"]
                    )
                    findings = GuardDutyFindings(guardduty_client)

                    def runtime_finding() -> Tuple[Optional[Dict[str, Any]], str]:
                        finding = findings.newest(
                            RUNTIME_FINDING_TYPE, TEST_DOMAIN, cluster_name=cluster_name
                        )
                        return finding, (
                            f"finding {finding['Id']}" if finding else "no finding yet"
                        )

                    finding = BoundedWait(
                        f"the {RUNTIME_FINDING_TYPE} finding of cluster {cluster_name}",
                        RUNTIME_FINDING_TIMEOUT,
                        FINDING_INTERVAL,
                    ).until(runtime_finding)
                    evidence.record_timing(
                        "runtime_finding",
                        {
                            "created_at": finding["CreatedAt"],
                            "first_read_at": Evidence.now(),
                        },
                    )
                    evidence.write(
                        "guardduty-runtime-finding.json",
                        guardduty.get_findings(detector_ids[0], [finding["Id"]]),
                    )

                    shape = FindingShapeCheck(
                        guardduty_client, aws_region, cluster_name=cluster_name
                    ).run()
                    evidence.record(
                        "field_table",
                        {
                            "guardduty": [
                                {
                                    "field": value.field.label,
                                    "where": value.where,
                                    "value": value.value,
                                }
                                for value in shape.values
                            ]
                        },
                    )
                    values = {value.field.label: value.value for value in shape.values}
                    assert values["cluster"] == cluster_name
                    assert values["node"] in nodes.values(), (
                        f"The finding names instance {values['node']}, which isn't a node of "
                        f"the cluster: {nodes}"
                    )
                    assert values["workload namespace"] == WORKLOAD_NAMESPACE
                    assert values["workload name"] in (
                        WORKLOAD_NAME,
                        pod["metadata"]["name"],
                    )
                    assert values["container name"] == WORKLOAD_CONTAINER
                    assert values["container image"] == WORKLOAD_IMAGE

    # 8. Nothing of the test is left in the Region.
    if not keep_after:
        assert (
            guardduty.detector_ids == []
        ), f"terraform destroy left a GuardDuty detector in {aws_region}"
        assert not security_hub.is_enabled, "terraform destroy left Security Hub on"
