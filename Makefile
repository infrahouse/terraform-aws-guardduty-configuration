.DEFAULT_GOAL := help

TEST_REGION="us-west-2"
TEST_ROLE="arn:aws:iam::784892938768:role/guardduty-configuration-tester"
# In this order: the check's unit tests, which need no AWS, the module's test, then the finding-shape
# test, which builds an EKS cluster. Under -x a failure in the first two builds no cluster.
TESTS=tests/test_check_finding_shape.py tests/test_module.py tests/test_finding_shape.py
# How many minutes after its first DNS request `make test-evidence` waits for the instance-only finding.
INSTANCE_FINDING_WAIT ?= 90
# Where `make test-evidence` writes the evidence. Empty: a new temporary directory, whose path it prints.
EVIDENCE_DIR ?=

define PRINT_HELP_PYSCRIPT
import re, sys

for line in sys.stdin:
    match = re.match(r'^([a-zA-Z_-]+):.*?## (.*)$$', line)
    if match:
        target, help = match.groups()
        print("%-40s %s" % (target, help))
endef
export PRINT_HELP_PYSCRIPT

help: install-hooks
	@python -c "$$PRINT_HELP_PYSCRIPT" < Makefile

.PHONY: install-hooks
install-hooks:  ## Install repo hooks
	@echo "Checking and installing hooks"
	@test -d .git/hooks || (echo "Looks like you are not in a Git repo" ; exit 1)
	@test -L .git/hooks/pre-commit || ln -fs ../../hooks/pre-commit .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit


.PHONY: test
test: test-clean  ## Run the tests and destroy their resources (CI runs this)

.PHONY: test-keep
test-keep:  ## Run the tests and keep resources
	pytest -xvvs \
		--aws-region=${TEST_REGION} \
		--test-role-arn=${TEST_ROLE} \
		--keep-after \
		${TESTS}

.PHONY: test-clean
test-clean:  ## Run the tests and destroy resources
	pytest -xvvs \
		--aws-region=${TEST_REGION} \
		--test-role-arn=${TEST_ROLE} \
		${TESTS}

.PHONY: test-evidence
test-evidence:  ## Run the finding-shape test, waiting for the instance-only finding too, and destroy resources
	pytest -xvvs \
		--aws-region=${TEST_REGION} \
		--test-role-arn=${TEST_ROLE} \
		--instance-finding-wait=${INSTANCE_FINDING_WAIT} \
		$(if ${EVIDENCE_DIR},--evidence-dir=${EVIDENCE_DIR}) \
		tests/test_check_finding_shape.py tests/test_finding_shape.py


.PHONY: bootstrap
bootstrap: install-hooks ## bootstrap the development environment
	pip install -U "pip ~= 25.2"
	pip install -U "setuptools ~= 80.9"
	pip install -r requirements.txt

.PHONY: clean
clean: ## clean the repo from cruft
	rm -rf .pytest_cache
	find . -name '.terraform' -exec rm -fr {} +

.PHONY: fmt
fmt: format

.PHONY: format
format:  ## Use terraform fmt to format all files in the repo
	@echo "Formatting terraform files"
	terraform fmt -recursive
	black tests scripts

define BROWSER_PYSCRIPT
import os, webbrowser, sys

from urllib.request import pathname2url

webbrowser.open("file://" + pathname2url(os.path.abspath(sys.argv[1])))
endef
export BROWSER_PYSCRIPT

BROWSER := python -c "$$BROWSER_PYSCRIPT"

.PHONY: docs
docs: ## generate Sphinx HTML documentation, including API docs
	$(MAKE) -C docs clean
	$(MAKE) -C docs html
	$(BROWSER) docs/_build/html/index.html

.PHONY: lint
lint:  ## Lint the module
	@echo "Check code style"
	black --check tests scripts
	terraform fmt -check
