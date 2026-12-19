# Testing

The tests run in CI on every pull request: CI runs `make test`, the same as `make test-clean`. They run in
InfraHouse's standalone test account, an AWS account outside InfraHouse's organization, so no organization's GuardDuty
administrator owns a detector there. `TEST_ROLE` in the Makefile names the account's tester role. The tests assume it
from CI's role, so its session lasts one hour at most: no single Terraform run in the tests takes that long, and the
waits in Python use pytest-infrahouse's `boto3_session`, which renews its credentials.

## What `make test` runs

`make test` runs these test files, in this order, and stops at the first failure, so a failure in the unit tests
builds nothing in AWS, and a failure in `tests/test_module.py` builds no cluster:

1. The unit tests, which need no AWS:
    - `tests/test_check_finding_shape.py`: unit tests of the finding-shape check, `scripts/check_finding_shape.py`.
    - `tests/test_module_source.py`: every call of the module in README.md, docs/ and examples/ uses the source
      `registry.infrahouse.com/infrahouse/guardduty-configuration/aws`, with the current version of
      `.bumpversion.cfg` on the next line. `.bumpversion.cfg` lists every file that shows the version, and each file it
      lists holds its search string, so a release rewrites them all.
    - `tests/test_architecture_diagram.py`: `docs/assets/architecture.svg` is what `docs/assets/architecture.py`
      draws, and it names every input of `variables.tf` but `tags`, and every feature `main.tf` manages.
    - `tests/test_examples.py`: each example of examples/ pins the current version, and passes
      `terraform init -backend=false` and `terraform validate` against the checkout, with no AWS credentials.
      `terraform init` downloads hashicorp/aws.
    - `tests/test_install_hooks.py`: `make install-hooks`, run in a new Git repository with this Makefile and
      hooks/, installs both hooks as regular files, also where each hook is a symlink to hooks/, as an older
      `install-hooks` left pre-commit, and leaves hooks/ unchanged. The symlink case skips where the test can't create
      a symlink.
2. `tests/test_module.py`. For each configuration (`defaults`, `kubernetes` and `inverted`) and each hashicorp/aws
   version (`6.70.0`, the oldest the module allows, and `~> 6.70`, the latest), one after another, the test:
    1. checks that the Region has no GuardDuty detector;
    2. applies `test_data/guardduty-configuration`;
    3. checks that the `detector_id` output is the detector GuardDuty's API lists in the Region, and that
       `detector_arn` is the ARN of that ID in the account and the Region;
    4. reads the detector with GuardDuty's API (`GetDetector`) and asserts the status of every feature and Runtime
       Monitoring agent setting the module manages, and the finding publishing frequency, against the inputs;
    5. checks that the module manages nothing but GuardDuty resources, and that a second plan has no changes;
    6. destroys it, and checks that the Region has no detector left.

    Then it checks that an invalid `finding_publishing_frequency` fails at plan.
3. `tests/test_finding_shape.py`, the finding-shape test. It proves that GuardDuty's finding from a pod names the pod,
   its container and its process:
    1. pytest-infrahouse's `eks` fixture builds an EKS cluster in the private subnets of the plugin's
       `service_network`: Kubernetes 1.37, with a managed node group of two t3.medium nodes.
    2. The test checks that the Region has no detector, and applies the module with the `kubernetes` configuration
       (README's "Kubernetes on EC2") on the latest hashicorp/aws the module allows.
    3. It turns on the new Security Hub (`aws_securityhub_account_v2`, in `test_data/security-hub`).
    4. It waits until GuardDuty's `ListCoverage` reports the cluster `HEALTHY`, with every node covered.
    5. It runs a Deployment whose container resolves `guarddutyc2activityb.com` every 10 seconds, waits for the
       cluster's `Backdoor:Runtime/C&CActivity.B!DNS` finding, and runs the check on it. It asserts that the finding
       names the test's cluster, pod, namespace, container and image, and one of the cluster's nodes.
    6. It records the instance-only finding, `Backdoor:EC2/C&CActivity.B!DNS`, for the test domain on any node of the
       cluster, if GuardDuty has produced it. By default it doesn't wait for it.
    7. It reads the runtime finding through the new Security Hub's `GetFindingsV2`, and fails if it doesn't arrive
       within 30 minutes. It records which of the check's values Security Hub's finding holds, and where.
    8. It destroys what it made, and checks that the Region has no detector and no Security Hub. Then the fixtures
       destroy the cluster and the network.

    It prints the field tables of GuardDuty's finding and of Security Hub's. It writes its evidence as each step
    completes, to `--evidence-dir` or to a temporary directory whose path it prints: the findings as `GetFindings` and
    `GetFindingsV2` returned them, and `summary.json`, with the field tables, the timings and the versions. The
    evidence holds the account's resource IDs: keep it out of the repository.

## How long it takes

In a run on 2026-12-16 the finding-shape test took 39 minutes: 15 minutes to build the network and the cluster, 9
until GuardDuty covered the cluster, 3 until the runtime finding, and 12 to tear down. `make test` added about 4
minutes for `tests/test_check_finding_shape.py` and `tests/test_module.py`. GuardDuty covered the cluster 8 to 54
minutes after the module's apply in the runs of that day, CI's included, and the test waits up to 60. The evidence
runs took 61 minutes and, with the full 90-minute wait, 2 hours.

## One test at a time

The test account allows 5 vCPUs of on-demand standard instances in us-west-2 (read 2026-12-15), and the cluster's two
t3.medium nodes take 4. GuardDuty allows one detector per account and Region, and the account has room for one
cluster, so:

- Don't run the tests while CI's test runs in the same account and Region.
- Never interrupt a running test: an interrupted teardown leaves a detector, a cluster or a VPC behind, and the next
  run fails on it. To remove what a test left, run `terraform destroy -var-file=terraform.tfvars` with the credentials
  the test used, in this order: in `test_data/security-hub` and `test_data/guardduty-configuration` here, then in
  pytest-infrahouse's `data/eks` and `data/service-network`, in the Python environment's `site-packages`. The plugin
  keeps the cluster's tfvars and state there, as it keeps the network's.

## Run it yourself

With credentials that may assume `TEST_ROLE`:

```bash
make bootstrap
make test-clean
```

The unit tests alone need no AWS credentials, only Terraform and network access for `terraform init`, and Git and
make for `tests/test_install_hooks.py`:

```bash
pytest tests/test_check_finding_shape.py tests/test_module_source.py tests/test_architecture_diagram.py \
  tests/test_examples.py tests/test_install_hooks.py
```

`make test-evidence` runs the check's unit tests and the finding-shape test for evidence: it also waits for the
instance-only finding, until 90 minutes after the pod's first DNS request (`INSTANCE_FINDING_WAIT`), and writes the
evidence to `EVIDENCE_DIR` if you set it:

```bash
make test-evidence EVIDENCE_DIR=/tmp/finding-shape-evidence
```

`make test-keep` keeps what the tests make, for debugging. GuardDuty allows one detector per account and Region, so
only one test can keep its resources: with all of them, the second configuration of `tests/test_module.py` fails on
the first one's detector. Give it the test to keep, for example the finding-shape test, and destroy what it kept
afterwards, as above:

```bash
make test-keep TESTS=tests/test_finding_shape.py
```

## The documentation and the diagram

`make docs` builds this site with `mkdocs build --strict`, which fails on a warning, such as a link to a page or an
anchor that doesn't exist. `make lint` checks, among the rest, that `docs/assets/architecture.svg` is what
`docs/assets/architecture.py` draws; after a change to the script, `python docs/assets/architecture.py` writes the
SVG again.
