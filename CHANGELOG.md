# Changelog

All notable changes to this project will be documented in this file.

## [0.4.0] - 2026-12-16

### Bug Fixes

- Encrypt the findings topic at rest (SEC-46 slice 6)
- Leave the findings topic as it was and skip CKV_AWS_26 (SEC-46 slice 6)
- The frequency's validation message renders a null value (IH-235)
- Read a list the GuardDuty API leaves out of a response as empty (IH-235)
- Read the container where the first real finding holds it (IH-235)
- The check exits with 5 when AWS answers with an error (IH-235)

### Documentation

- Add the terraform-docs markers (SEC-46 slice 6)
- Run the manual test's aws commands as the test's role (SEC-46 slice 6)
- The new inputs, Kubernetes on EC2, and the test running in CI (IH-235)
- Releases after 0.3.0 require hashicorp/aws 6.70, and the test plans again (IH-235)
- No email notifications; where findings go, and upgrading from 0.3.0 (IH-235)
- An upgrade from 0.3.0 changes nothing on the detector (IH-235)
- Drop the agent's namespace, which the linked page doesn't state (IH-235)
- Wrap the opening line at 120 characters (IH-235)
- GuardDuty sends a new finding in near real time, not right away (IH-235)
- The finding-shape test, and checking a runtime finding in your own account (IH-235)
- What the runtime finding names, from a real run (IH-235)
- The instance-only finding names the node that runs CoreDNS (IH-235)
- GuardDuty's time to cover the cluster, and the instance-only finding in two runs (IH-235)
- Link the instance-only finding's facts, coverage, exit code 5, make test-keep (IH-235)
- The architecture diagram and the script that draws it (IH-238)
- Examples/basic and examples/kubernetes, complete root modules (IH-238)
- The examples' links to the documentation site within 120-character lines (IH-238)
- README in the module standard's structure, with the badges and the diagram (IH-238)
- Getting started, architecture, examples, troubleshooting, upgrading and testing pages (IH-238)
- The registry source, and getting a runtime finding's container back (IH-238)
- Mkdocs.yml with every page, glightbox and the site's name, and changelog.md (IH-238)
- When to use the basic example, in plainer words (IH-238)
- CHANGELOG.md for the released versions, made by git-cliff (IH-238)
- The tags input, and an example that sets every input (IH-238)
- What puts the agent on a cluster, GuardDuty's VPC endpoint, what the changelog holds (IH-238)
- Drop the claim that the basic example keeps GuardDuty's own settings (IH-238)
- Date the metadata.profiles observation, and link OCSF's Container object (IH-238)
- List tests/test_install_hooks.py with the unit tests (IH-238)
- Describe created_by_module without the module's address (IH-238)
- GuardDuty covered the cluster 8 to 54 minutes after the apply in 2026-12-16's runs (IH-238)

### Features

- Add .checkov.yml (SEC-46 slice 6)
- Inputs for EKS audit logs, Runtime Monitoring's agents and the finding frequency (IH-235)
- Require hashicorp/aws 6.70 or later (IH-235)
- Remove the email notifications (IH-235)
- A check of the runtime finding's shape that users run in their account (IH-235)
- Detector_id and detector_arn outputs (IH-238)

### Miscellaneous Tasks

- Drop the CKV_AWS_26 skip: the module has no SNS topic (IH-235)
- A release rewrites the version in every page and example that shows it (IH-238)
- Makefile release targets, both git hooks, make docs with MkDocs, unit tests first (IH-238)
- Checkov ~= 3.2 in requirements.txt, the module requirements' security dependency (IH-238)
- Install-hooks removes each hook before it writes it, and the unit tests run its test (IH-238)

### Security

- Require pytest-infrahouse 0.26, with pytest 9 and black 26 (IH-235)

### Styling

- Format tests/helpers.py with black 26 (IH-235)

### Testing

- Tag test resources with this repository (SEC-46 slice 6)
- Make test does nothing; the test is run by hand (SEC-46 slice 6)
- Check the detector through GuardDuty's API in three configurations (IH-235)
- Make test runs the test again, in the standalone test account (IH-235)
- Write terraform.tfvars as terraform fmt aligns it (IH-235)
- Run on hashicorp/aws 6.70.0 and the latest 6.x, and plan again after each apply (IH-235)
- No email notifications; assert the module manages only GuardDuty (IH-235)
- Docstrings for ModuleInputs._status and RootModule._remove_init_state (IH-235)
- Unit tests of the finding-shape check (IH-235)
- The eks fixture's Terraform root, an EKS cluster with EC2 nodes (IH-235)
- The finding-shape test, as far as the check on the runtime finding (IH-235)
- Record the instance-only finding and the finding in the new Security Hub (IH-235)
- The runtime finding names the workload as the pod (IH-235)
- Name GuardDuty's EKS add-on with a constant of its own (IH-235)
- Look for the instance-only finding on every node of the cluster (IH-235)
- Compare Security Hub's finding with GuardDuty's read at the same time (IH-235)
- Wait up to 60 minutes for GuardDuty to cover the cluster (IH-235)
- The unit tests' helpers in classes, and an exit code for AWS errors (IH-235)
- Docstrings for the finding-shape test's probes and KubernetesApi's context methods (IH-235)
- A ternary for test_data/eks's nullable role_arn validation (IH-235)
- README, docs and examples call the registry module at the current version (IH-238)
- The architecture diagram is what its script draws, and names every input and feature (IH-238)
- Validate examples/basic and examples/kubernetes against this checkout (IH-238)
- Assert the detector_id and detector_arn outputs against GuardDuty's API (IH-238)
- Make install-hooks replaces a hook that is a symlink, and leaves hooks/ unchanged (IH-238)
- A module source followed by a comment is checked too (IH-238)
- The coverage wait's comment gives 2026-12-16's range, 8 to 54 minutes (IH-238)

### Build

- MkDocs in requirements.txt, which make bootstrap installs for the docs workflow (SEC-46 slice 6)
- The release rewrites the module version in docs/ examples too (IH-235)
- Make test runs the check's tests, the module's test, then the finding-shape test (IH-235)

## [0.2.0] - 2025-03-02

<!-- generated by git-cliff -->
