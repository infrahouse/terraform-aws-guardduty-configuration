"""
Helpers of the finding-shape test: the evidence it writes, its bounded waits, the Kubernetes API of
the ``eks`` fixture's cluster, the workload that resolves GuardDuty's test domain, and the new
Security Hub.
"""

import base64
import json
import logging
import os
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from os import path as osp
from subprocess import run
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, TypeVar
from urllib.parse import quote

import requests
from botocore.signers import RequestSigner
from infrahouse_core.logging import setup_logging

from scripts.check_finding_shape import FieldValue

LOG = logging.getLogger(__name__)
# pytest shows no INFO log of a passing test. The finding-shape test runs for an hour or more, and
# its waits log their progress: this logger writes to the test's output, which `pytest -s` shows.
setup_logging(LOG)

T = TypeVar("T")

# The workload. A Deployment of one replica, in a namespace of its own, whose container resolves
# the domain every 10 seconds until the test deletes it. busybox's nslookup sends the DNS query
# itself. The trailing dot makes the name fully qualified, so the pod's resolver asks for it alone,
# without the cluster's search domains.
WORKLOAD_NAMESPACE = "finding-shape"
WORKLOAD_NAME = "c2-dns"
WORKLOAD_CONTAINER = "resolver"
WORKLOAD_IMAGE = "public.ecr.aws/docker/library/busybox:1.37.0"
RESOLVE_INTERVAL = 10

# GuardDuty's EKS add-on, and the security agent's DaemonSet it runs:
# https://docs.aws.amazon.com/guardduty/latest/ug/how-runtime-monitoring-works-eks.html
# https://docs.aws.amazon.com/guardduty/latest/ug/guardduty-configure-security-agent-eks-addon.html
AGENT_ADDON = "aws-guardduty-agent"
AGENT_DAEMONSET = "aws-guardduty-agent"

# An EKS token is a presigned STS GetCallerIdentity URL; EKS accepts it for up to 15 minutes.
EKS_TOKEN_PREFIX = "k8s-aws-v1."
EKS_TOKEN_EXPIRES_IN = 60
HTTP_TIMEOUT = 30


class KubernetesApiError(Exception):
    """
    The Kubernetes API answered a request with an error.
    """


class Evidence:
    """
    The evidence of a run: the findings as the APIs returned them, and a summary, written to a
    directory as each step completes, so that a later failure keeps what the earlier steps wrote.
    """

    def __init__(self, directory: str):
        """
        :param directory: The directory. It is created if it doesn't exist.
        """
        os.makedirs(directory, exist_ok=True)
        self._directory = directory
        self._summary: Dict[str, Any] = {"started_at": self.now(), "timings": {}}

    # --- Public properties ---

    @property
    def directory(self) -> str:
        """
        :return: The directory the evidence is written to.
        """
        return self._directory

    @property
    def summary(self) -> Dict[str, Any]:
        """
        :return: The summary, as written to ``summary.json`` so far.
        """
        return self._summary

    # --- Public methods ---

    @staticmethod
    def now() -> str:
        """
        :return: The current time, in UTC, as ISO 8601 with seconds.
        """
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def record(self, key: str, value: Any) -> None:
        """
        Add an entry to the summary, and write ``summary.json`` again.

        :param key: The entry's name.
        :param value: Its value. It must serialize to JSON; dates are written as text.
        """
        self._summary[key] = value
        self.write("summary.json", self._summary)

    def record_timing(self, name: str, value: Any) -> None:
        """
        Add a timing to the summary's ``timings``, and write ``summary.json`` again.

        :param name: The timing's name.
        :param value: When it happened, or a structure of times.
        """
        self._summary["timings"][name] = value
        self.write("summary.json", self._summary)

    def write(self, name: str, document: Any) -> str:
        """
        Write a document as JSON.

        :param name: The file's name in the directory.
        :param document: The document. Dates are written as text.
        :return: The file's path.
        """
        path = osp.join(self._directory, name)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(document, file, indent=2, default=str)
            file.write("\n")
        LOG.info("Evidence: wrote %s", path)
        return path


class BoundedWait:
    """
    A wait that gives up after a time limit. It logs its progress at every check.
    """

    def __init__(self, what: str, timeout: float, interval: float):
        """
        :param what: What it waits for, for the log and the error.
        :param timeout: How long it waits at most, in seconds.
        :param interval: How long it sleeps between checks, in seconds.
        """
        self._what = what
        self._timeout = timeout
        self._interval = interval

    # --- Public methods ---

    def until(
        self, probe: Callable[[], Tuple[Optional[T], str]], fail: bool = True
    ) -> Optional[T]:
        """
        Check until the probe returns a result, or the time is up.

        :param probe: Returns a result, or ``None`` while there is none, and the state it saw.
        :param fail: Whether running out of time is an error. If not, the wait returns ``None``.
        :return: The probe's result; ``None`` if the time ran out and ``fail`` is false.
        :raise TimeoutError: If the time ran out and ``fail`` is true. The message says what the
            wait waited for, for how long, and the last state it saw.
        """
        start = time.monotonic()
        while True:
            result, state = probe()
            elapsed = time.monotonic() - start
            if result is not None:
                LOG.info("Waited %ds for %s: %s", elapsed, self._what, state)
                return result
            if elapsed >= self._timeout:
                message = (
                    f"Waited {self._timeout / 60:.0f} minutes for {self._what}, in vain. "
                    f"Last state: {state}"
                )
                if fail:
                    raise TimeoutError(message)
                LOG.info("%s", message)
                return None
            LOG.info(
                "Waiting for %s: %ds of %ds. %s",
                self._what,
                elapsed,
                self._timeout,
                state,
            )
            time.sleep(min(self._interval, max(self._timeout - elapsed, 1)))


class TerraformRoot:
    """
    A Terraform root in ``test_data`` that the finding-shape test applies.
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

    def provider_version(self, provider: str = "hashicorp/aws") -> str:
        """
        The version of a provider that ``terraform init`` installed in the root.

        :param provider: The provider's source address.
        :return: Its version, such as ``6.75.0``.
        :raise KeyError: If the root has no such provider.
        """
        result = run(
            ["terraform", "version", "-json"],
            cwd=self._path,
            capture_output=True,
            text=True,
            check=True,
        )
        selections = json.loads(result.stdout)["provider_selections"]
        return selections[f"registry.terraform.io/{provider}"]

    def write_tfvars(self, values: Dict[str, Any]) -> None:
        """
        Write the root's ``terraform.tfvars``, aligned as ``terraform fmt`` aligns it, so that the
        pre-commit hook's ``terraform fmt -check -recursive`` passes after a run.

        :param values: The values, by name. Strings, numbers, booleans and lists.
        """
        width = max(len(name) for name in values)
        with open(osp.join(self._path, "terraform.tfvars"), "w") as tfvars:
            for name, value in values.items():
                tfvars.write(f"{name.ljust(width)} = {json.dumps(value)}\n")


class KubernetesApi:
    """
    The Kubernetes API of an EKS cluster, reached with an EKS token signed with a boto3 session's
    credentials. It needs neither kubectl nor the AWS CLI. Use it as a context manager: it keeps
    the cluster's CA certificate in a temporary file until the context ends.
    """

    def __init__(
        self,
        session: Any,
        region: str,
        cluster_name: str,
        endpoint: str,
        certificate_authority_data: str,
    ):
        """
        :param session: A boto3 session whose IAM principal has an access entry in the cluster.
        :param region: The cluster's Region.
        :param cluster_name: The cluster's name.
        :param endpoint: The URL of the cluster's API.
        :param certificate_authority_data: The base64-encoded certificate of the cluster's CA.
        """
        self._session = session
        self._region = region
        self._cluster_name = cluster_name
        self._endpoint = endpoint.rstrip("/")
        self._certificate = base64.b64decode(certificate_authority_data)
        self._ca_file: Optional[str] = None

    def __enter__(self) -> "KubernetesApi":
        """
        Write the cluster's CA certificate to a temporary file, for the requests' TLS checks.

        :return: The API, ready for requests.
        """
        descriptor, self._ca_file = tempfile.mkstemp(suffix=".pem")
        with os.fdopen(descriptor, "wb") as ca_file:
            ca_file.write(self._certificate)
        return self

    def __exit__(self, *_: Any) -> None:
        """
        Remove the CA certificate's temporary file.

        :param _: The context's exception, if any; it propagates.
        """
        if self._ca_file is not None:
            os.remove(self._ca_file)
            self._ca_file = None

    # --- Public methods ---

    def daemonset(self, name: str) -> Dict[str, Any]:
        """
        A DaemonSet, found by its name in any namespace.

        :param name: The DaemonSet's name.
        :return: Its namespace, and each container's resource requests and limits, as the
            cluster reports them.
        :raise KubernetesApiError: If the API answers with an error.
        :raise LookupError: If the cluster has no DaemonSet of that name.
        """
        daemonsets = self.get(
            f"/apis/apps/v1/daemonsets?fieldSelector={quote(f'metadata.name={name}')}"
        ) or {"items": []}
        if not daemonsets["items"]:
            raise LookupError(f"The cluster has no DaemonSet {name}")
        daemonset = daemonsets["items"][0]
        return {
            "namespace": daemonset["metadata"]["namespace"],
            "containers": {
                container["name"]: container.get("resources", {})
                for container in daemonset["spec"]["template"]["spec"]["containers"]
            },
        }

    def delete(self, path: str) -> None:
        """
        Delete an object. One that doesn't exist is no error.

        :param path: The object's path in the API, such as ``/api/v1/namespaces/default``.
        :raise KubernetesApiError: If the API answers with another error.
        """
        self._request("DELETE", path, allow_missing=True)

    def get(self, path: str) -> Optional[Dict[str, Any]]:
        """
        Read an object or a list.

        :param path: The path in the API, with its query.
        :return: What the API returned, or ``None`` if the object doesn't exist.
        :raise KubernetesApiError: If the API answers with another error.
        """
        return self._request("GET", path, allow_missing=True)

    def node_instance_ids(self) -> Dict[str, str]:
        """
        The cluster's nodes, and the EC2 instance of each.

        :return: Each node's EC2 instance ID, by the node's name.
        :raise KubernetesApiError: If the API answers with an error.
        """
        nodes = self.get("/api/v1/nodes") or {"items": []}
        return {
            node["metadata"]["name"]: node["spec"]["providerID"].rsplit("/", 1)[-1]
            for node in nodes["items"]
        }

    def pod_nodes(self, namespace: str, selector: str) -> List[str]:
        """
        The nodes the pods of a label selector run on.

        :param namespace: The pods' namespace.
        :param selector: A label selector, such as ``k8s-app=kube-dns``.
        :return: The names of the pods' nodes, one per pod that has a node.
        :raise KubernetesApiError: If the API answers with an error.
        """
        pods = self.get(
            f"/api/v1/namespaces/{namespace}/pods?labelSelector={quote(selector)}"
        ) or {"items": []}
        return [
            pod["spec"]["nodeName"]
            for pod in pods["items"]
            if pod.get("spec", {}).get("nodeName")
        ]

    def post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create an object.

        :param path: The path of the object's collection in the API.
        :param body: The object.
        :return: The object, as the API created it.
        :raise KubernetesApiError: If the API answers with an error.
        """
        created = self._request("POST", path, body=body)
        assert created is not None
        return created

    # --- Private methods ---

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        allow_missing: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Send a request to the API.

        :param method: The HTTP method.
        :param path: The path in the API, with its query.
        :param body: The request's JSON body, if any.
        :param allow_missing: Whether a 404 answer means ``None`` rather than an error.
        :return: The answer's JSON body; ``None`` for a 404 when ``allow_missing``.
        :raise KubernetesApiError: If the API answers with an error.
        """
        assert self._ca_file is not None, "Use KubernetesApi as a context manager"
        response = requests.request(
            method,
            f"{self._endpoint}{path}",
            json=body,
            headers={"Authorization": f"Bearer {self._token()}"},
            verify=self._ca_file,
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code == 404 and allow_missing:
            return None
        if response.status_code >= 400:
            raise KubernetesApiError(
                f"{method} {path}: HTTP {response.status_code}: {response.text}"
            )
        return response.json()

    def _token(self) -> str:
        """
        An EKS token: an STS GetCallerIdentity URL presigned for the cluster, which EKS maps to the
        session's IAM principal.

        :return: The token, for an ``Authorization: Bearer`` header.
        """
        sts = self._session.client("sts", region_name=self._region)
        signer = RequestSigner(
            sts.meta.service_model.service_id,
            self._region,
            "sts",
            "v4",
            self._session.get_credentials(),
            self._session.events,
        )
        url = signer.generate_presigned_url(
            {
                "method": "GET",
                "url": (
                    f"https://sts.{self._region}.amazonaws.com/"
                    "?Action=GetCallerIdentity&Version=2011-06-15"
                ),
                "body": {},
                "headers": {"x-k8s-aws-id": self._cluster_name},
                "context": {},
            },
            region_name=self._region,
            expires_in=EKS_TOKEN_EXPIRES_IN,
            operation_name="",
        )
        encoded = base64.urlsafe_b64encode(url.encode("utf-8")).decode("utf-8")
        return EKS_TOKEN_PREFIX + encoded.rstrip("=")


class C2DnsWorkload:
    """
    The workload that resolves GuardDuty's test domain: a Deployment of one replica, with one named
    container, in a namespace of its own.
    """

    def __init__(self, kubernetes: KubernetesApi, domain: str):
        """
        :param kubernetes: The cluster's API.
        :param domain: The domain to resolve.
        """
        self._kubernetes = kubernetes
        self._domain = domain

    # --- Public properties ---

    @property
    def deployment(self) -> Dict[str, Any]:
        """
        :return: The Deployment, as the Kubernetes API takes it.
        """
        labels = {"app": WORKLOAD_NAME}
        command = (
            f"while true; do nslookup {self._domain}.; sleep {RESOLVE_INTERVAL}; done"
        )
        return {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {
                "name": WORKLOAD_NAME,
                "namespace": WORKLOAD_NAMESPACE,
                "labels": labels,
            },
            "spec": {
                "replicas": 1,
                "selector": {"matchLabels": labels},
                "template": {
                    "metadata": {"labels": labels},
                    "spec": {
                        # sh, the container's first process, ignores SIGTERM.
                        "terminationGracePeriodSeconds": 5,
                        "containers": [
                            {
                                "name": WORKLOAD_CONTAINER,
                                "image": WORKLOAD_IMAGE,
                                "command": ["sh", "-c", command],
                                "resources": {
                                    "requests": {"cpu": "10m", "memory": "16Mi"},
                                    "limits": {"memory": "64Mi"},
                                },
                            }
                        ],
                    },
                },
            },
        }

    # --- Public methods ---

    @contextmanager
    def deployed(self, keep: bool, timeout: float = 600) -> Iterator[Dict[str, Any]]:
        """
        Create the workload, wait until its pod runs, and delete it when the context ends.

        :param keep: Leave the workload in place when the context ends.
        :param timeout: How long to wait for the pod, in seconds.
        :return: The running pod, as the Kubernetes API returns it.
        :raise TimeoutError: If the pod doesn't run within the timeout.
        """
        self._kubernetes.post(
            "/api/v1/namespaces",
            {
                "apiVersion": "v1",
                "kind": "Namespace",
                "metadata": {"name": WORKLOAD_NAMESPACE},
            },
        )
        try:
            self._kubernetes.post(
                f"/apis/apps/v1/namespaces/{WORKLOAD_NAMESPACE}/deployments",
                self.deployment,
            )
            yield BoundedWait(
                f"the pod of Deployment {WORKLOAD_NAMESPACE}/{WORKLOAD_NAME} to run",
                timeout=timeout,
                interval=10,
            ).until(self._running_pod)
        finally:
            if not keep:
                self._delete(timeout)

    # --- Private methods ---

    def _delete(self, timeout: float) -> None:
        """
        Delete the workload's namespace, and with it the Deployment, and wait until it is gone.

        :param timeout: How long to wait, in seconds.
        :raise TimeoutError: If the namespace is still there after the timeout.
        """
        path = f"/api/v1/namespaces/{WORKLOAD_NAMESPACE}"
        self._kubernetes.delete(path)

        def gone() -> Tuple[Optional[bool], str]:
            """
            :return: ``True`` once the namespace is gone, else ``None``; and its phase.
            """
            namespace = self._kubernetes.get(path)
            if namespace is None:
                return True, "deleted"
            return None, f"phase {namespace.get('status', {}).get('phase')}"

        BoundedWait(
            f"namespace {WORKLOAD_NAMESPACE} to be deleted", timeout, interval=10
        ).until(gone)

    def _running_pod(self) -> Tuple[Optional[Dict[str, Any]], str]:
        """
        :return: The workload's pod once its container runs, else ``None``; and the pods' phases.
        """
        selector = quote(f"app={WORKLOAD_NAME}")
        pods = self._kubernetes.get(
            f"/api/v1/namespaces/{WORKLOAD_NAMESPACE}/pods?labelSelector={selector}"
        ) or {"items": []}
        phases = []
        for pod in pods["items"]:
            statuses = pod.get("status", {}).get("containerStatuses") or []
            phases.append(f"{pod['metadata']['name']}: {pod['status'].get('phase')}")
            if statuses and "running" in statuses[0].get("state", {}):
                return pod, "; ".join(phases)
        return None, "; ".join(phases) or "no pod yet"


class SecurityHubV2:
    """
    The new Security Hub of one Region, which ``GetFindingsV2`` reads in OCSF. Not Security Hub
    CSPM.
    """

    def __init__(self, client: Any):
        """
        :param client: A boto3 Security Hub client.
        """
        self._client = client

    # --- Public properties ---

    @property
    def is_enabled(self) -> bool:
        """
        :return: Whether the account has the new Security Hub in the Region
            (``DescribeSecurityHubV2``).
        """
        try:
            self._client.describe_security_hub_v2()
        except self._client.exceptions.ResourceNotFoundException:
            return False
        return True

    # --- Public methods ---

    @classmethod
    def field_table(
        cls, document: Dict[str, Any], values: List[FieldValue]
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Where a Security Hub finding holds each value the finding-shape check read from
        GuardDuty's finding, found by value, without assuming OCSF's paths.

        :param document: The Security Hub finding, as ``GetFindingsV2`` returns it.
        :param values: The values the check read from GuardDuty's finding.
        :return: One row per field: the field, GuardDuty's value, and the paths whose value equals
            it or contains it. Also the rows as a Markdown table.
        """
        rows: List[Dict[str, Any]] = []
        lines = [
            (
                "Field",
                "Value in GuardDuty's finding",
                "Where Security Hub's finding holds it",
            )
        ]
        for value in values:
            paths = cls.paths_of(document, value.value) if not value.is_missing else {}
            rows.append({"field": value.field.label, "value": value.value, **paths})
            where = ", ".join(paths.get("equal", [])) or (
                "contains it: " + ", ".join(paths["contains"])
                if paths.get("contains")
                else "NOT CARRIED"
            )
            lines.append((value.field.label, str(value.value), where))
        widths = [max(len(line[column]) for line in lines) for column in range(3)]
        rendered = [
            "| "
            + " | ".join(cell.ljust(width) for cell, width in zip(line, widths))
            + " |"
            for line in lines
        ]
        rendered.insert(1, "|" + "|".join("-" * (width + 2) for width in widths) + "|")
        return rows, "\n".join(rendered)

    def finding_with(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Find a finding by a value it holds anywhere, without assuming where.

        :param text: A text that some string in the finding contains, such as GuardDuty's
            finding ID.
        :return: The first finding ``GetFindingsV2`` returns that holds it, or ``None``.
        """
        kwargs: Dict[str, Any] = {}
        while True:
            response = self._client.get_findings_v2(**kwargs)
            for finding in response.get("Findings", []):
                if any(text in str(value) for _, value in self.leaves(finding)):
                    return finding
            if not response.get("NextToken"):
                return None
            kwargs["NextToken"] = response["NextToken"]

    @classmethod
    def leaves(cls, document: Any, path: str = "") -> Iterator[Tuple[str, Any]]:
        """
        Every value of a document that is neither a dictionary nor a list.

        :param document: The document.
        :param path: The path of the document itself.
        :return: Each value, with its dotted path; ``[n]`` is a list's item.
        """
        if isinstance(document, dict):
            for name, value in document.items():
                yield from cls.leaves(value, f"{path}.{name}" if path else name)
        elif isinstance(document, list):
            for index, value in enumerate(document):
                yield from cls.leaves(value, f"{path}[{index}]")
        else:
            yield path, document

    @classmethod
    def time_fields(cls, document: Any) -> Dict[str, Any]:
        """
        The document's values whose name says they are a time, without assuming OCSF's paths.

        :param document: The document.
        :return: Each value whose last name contains ``time``, by its path.
        """
        return {
            path: value
            for path, value in cls.leaves(document)
            if "time" in path.rsplit(".", 1)[-1].lower()
        }

    @classmethod
    def paths_of(cls, document: Any, value: Any) -> Dict[str, List[str]]:
        """
        Where a document holds a value, found by the value.

        :param document: The document.
        :param value: The value.
        :return: ``equal``: the paths whose value equals it, as text; ``contains``: the paths whose
            text contains it but isn't equal.
        """
        wanted = str(value)
        equal: List[str] = []
        contains: List[str] = []
        for path, leaf in cls.leaves(document):
            text = str(leaf)
            if text == wanted:
                equal.append(path)
            elif wanted and wanted in text:
                contains.append(path)
        return {"equal": equal, "contains": contains}
