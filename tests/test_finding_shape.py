"""
The finding-shape test. On the ``eks`` fixture's cluster it applies the module as README's
"Kubernetes on EC2" example does, turns on the new Security Hub, waits until GuardDuty covers the
cluster, runs a pod that resolves GuardDuty's test domain, and runs the finding-shape check on the
runtime finding GuardDuty reports for it. It records the instance-only finding for the same node,
if GuardDuty produced it, and the runtime finding as the new Security Hub returns it. It writes the
evidence of each step as the step completes.
"""

from datetime import datetime, timedelta, timezone
from os import path as osp
from typing import Any, Dict, Optional, Tuple

from pytest_infrahouse import terraform_apply

from scripts.check_finding_shape import (
    INSTANCE_FINDING_TYPE,
    RUNTIME_FINDING_TYPE,
    TEST_DOMAIN,
    FindingShape,
    FindingShapeCheck,
    GuardDutyFindings,
)
from tests.conftest import TERRAFORM_ROOT_DIR
from tests.finding_shape import (
    AGENT_ADDON,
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

# How long the test waits, at most, in seconds, and how often it checks. GuardDuty covered the
# cluster 8 to 54 minutes after the module's apply in runs on 2026-12-16.
COVERAGE_TIMEOUT = 60 * 60
COVERAGE_INTERVAL = 30
RUNTIME_FINDING_TIMEOUT = 60 * 60
SECURITY_HUB_TIMEOUT = 30 * 60
FINDING_INTERVAL = 60


def test_finding_shape(
    eks: Dict[str, Any],
    boto3_session: Any,
    aws_region: str,
    test_role_arn: Optional[str],
    keep_after: bool,
    evidence_dir: str,
    instance_finding_wait: int,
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
                    """
                    :return: The cluster's coverage once it is HEALTHY, with the add-on's
                        version and every node covered, else ``None``; and the state seen.
                    """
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
                    clusterName=cluster_name, addonName=AGENT_ADDON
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
                        """
                        :return: The cluster's newest runtime finding for the test domain, or
                            ``None``; and what was seen.
                        """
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
                    # The first real finding (2026-12-16) named the workload as the pod, not as
                    # its Deployment.
                    assert values["workload name"] == pod["metadata"]["name"]
                    assert values["workload type"] == "pods"
                    assert values["container name"] == WORKLOAD_CONTAINER
                    assert values["container image"] == WORKLOAD_IMAGE

                    # 6. The instance-only finding for the same DNS requests, if GuardDuty produced
                    # it. It comes from the VPC's DNS logs, so it names the node whose CoreDNS pod
                    # forwarded the request, which need not be the pod's node: it is looked for on
                    # every node of the cluster. It is recorded, and waited for only up to
                    # --instance-finding-wait minutes after the first DNS request.
                    deadline = datetime.fromisoformat(
                        container["state"]["running"]["startedAt"]
                    ) + timedelta(minutes=instance_finding_wait)

                    def instance_finding() -> Tuple[Optional[Dict[str, Any]], str]:
                        """
                        :return: The newest instance-only finding for the test domain on any
                            node of the cluster, or ``None``; and what was seen.
                        """
                        found = [
                            candidate
                            for candidate in (
                                findings.newest(
                                    INSTANCE_FINDING_TYPE, TEST_DOMAIN, instance_id=node
                                )
                                for node in nodes.values()
                            )
                            if candidate is not None
                        ]
                        if not found:
                            return None, "none yet"
                        newest = max(
                            found, key=lambda candidate: candidate["UpdatedAt"]
                        )
                        return newest, f"finding {newest['Id']}"

                    instance = BoundedWait(
                        f"the {INSTANCE_FINDING_TYPE} finding of a node of cluster "
                        f"{cluster_name}",
                        max((deadline - datetime.now(timezone.utc)).total_seconds(), 0),
                        FINDING_INTERVAL,
                    ).until(instance_finding, fail=False)
                    dns_nodes = kubernetes.pod_nodes("kube-system", "k8s-app=kube-dns")
                    if instance is None:
                        evidence.record_timing(
                            "instance_finding",
                            {
                                "created_at": None,
                                "not_found_by": Evidence.now(),
                                "waited_up_to_minutes_after_first_dns_request": (
                                    instance_finding_wait
                                ),
                            },
                        )
                    else:
                        instance_id = instance["Resource"]["InstanceDetails"][
                            "InstanceId"
                        ]
                        evidence.record_timing(
                            "instance_finding",
                            {
                                "created_at": instance["CreatedAt"],
                                "first_read_at": Evidence.now(),
                            },
                        )
                        evidence.record(
                            "instance_finding",
                            {
                                "instance_is_the_pods_node": instance_id
                                == values["node"],
                                "instance_runs_coredns": instance_id
                                in {nodes[name] for name in dns_nodes},
                            },
                        )
                        evidence.write(
                            "guardduty-instance-finding.json",
                            guardduty.get_findings(detector_ids[0], [instance["Id"]]),
                        )
                    evidence.record(
                        "nodes",
                        {
                            "pods_node": values["node"],
                            "coredns_nodes": sorted(
                                {nodes[name] for name in dns_nodes}
                            ),
                        },
                    )

                    # 7. The same finding, as the new Security Hub returns it. Its values are
                    # found by value, wherever the document holds them, and recorded. GuardDuty
                    # updates the finding as the requests go on, and the process changes with each
                    # one, so Security Hub's copy is compared with GuardDuty's read at the same time.
                    def in_security_hub() -> Tuple[Optional[Dict[str, Any]], str]:
                        """
                        :return: The Security Hub finding that holds GuardDuty's finding ID,
                            or ``None``; and what was seen.
                        """
                        found = security_hub.finding_with(finding["Id"])
                        return found, ("found" if found else "not there yet")

                    document = BoundedWait(
                        f"GuardDuty's finding {finding['Id']} in the new Security Hub "
                        "(GetFindingsV2)",
                        SECURITY_HUB_TIMEOUT,
                        FINDING_INTERVAL,
                    ).until(in_security_hub)
                    evidence.record_timing(
                        "securityhub_finding",
                        {
                            "first_read_at": Evidence.now(),
                            "time_fields": security_hub.time_fields(document),
                        },
                    )
                    evidence.write("securityhub-finding.json", {"Findings": [document]})
                    latest = guardduty.get_findings(detector_ids[0], [finding["Id"]])
                    evidence.write("guardduty-runtime-finding-latest.json", latest)
                    rows, table = security_hub.field_table(
                        document, FindingShape(latest["Findings"][0]).values
                    )
                    evidence.record(
                        "field_table",
                        dict(evidence.summary["field_table"], securityhub=rows),
                    )
                    print(
                        f"GuardDuty's finding {finding['Id']} as the new Security Hub "
                        f"returns it:\n{table}"
                    )

    # 8. Nothing of the test is left in the Region.
    if not keep_after:
        assert (
            guardduty.detector_ids == []
        ), f"terraform destroy left a GuardDuty detector in {aws_region}"
        assert not security_hub.is_enabled, "terraform destroy left Security Hub on"
