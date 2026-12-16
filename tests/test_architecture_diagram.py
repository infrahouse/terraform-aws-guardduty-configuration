"""
Unit tests of the architecture diagram, ``docs/assets/architecture.svg``, which
``docs/assets/architecture.py`` draws. They need no AWS.

The committed SVG is what the script draws, and it names every input of the module but ``tags``,
and every GuardDuty feature the module manages.
"""

import sys
from pathlib import Path
from shutil import copy2
from subprocess import CompletedProcess, run

from tests.repository import REPO_ROOT, ArchitectureDiagram, TerraformModule

ASSETS = REPO_ROOT / "docs" / "assets"
DIAGRAM = ArchitectureDiagram(ASSETS / "architecture.svg")
MODULE = TerraformModule(REPO_ROOT)


class DiagramScript:
    """
    ``architecture.py``, run as a reader runs it.
    """

    @staticmethod
    def check(directory: Path) -> CompletedProcess:
        """
        Run ``architecture.py --check`` in a directory.

        :param directory: Where the script and the SVG it checks are.
        :return: The finished command, with ``stdout`` and ``stderr`` as text.
        """
        return run(
            [sys.executable, str(directory / "architecture.py"), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )


def test_committed_diagram_is_what_the_script_draws() -> None:
    """``architecture.py --check`` passes on the committed SVG."""
    result = DiagramScript.check(ASSETS)
    assert result.returncode == 0, result.stdout + result.stderr


def test_check_fails_on_a_changed_diagram(tmp_path: Path) -> None:
    """``--check`` exits with 1 when the SVG isn't what the script draws."""
    copy2(ASSETS / "architecture.py", tmp_path / "architecture.py")
    svg = (ASSETS / "architecture.svg").read_text(encoding="utf-8")
    (tmp_path / "architecture.svg").write_text(
        svg.replace("GuardDuty detector", "GuardDuty"), encoding="utf-8", newline="\n"
    )
    result = DiagramScript.check(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "out of date" in result.stdout


def test_check_fails_without_a_diagram(tmp_path: Path) -> None:
    """``--check`` exits with 1 when there is no SVG."""
    copy2(ASSETS / "architecture.py", tmp_path / "architecture.py")
    assert DiagramScript.check(tmp_path).returncode == 1


def test_module_has_the_inputs_and_features_the_diagram_draws() -> None:
    """The names below are what the module has today: a change to them must reach the diagram."""
    assert MODULE.inputs == [
        "enable_ec2_agent_management",
        "enable_ecs_fargate_agent_management",
        "enable_eks_addon_management",
        "enable_eks_audit_logs",
        "finding_publishing_frequency",
        "tags",
    ]
    assert MODULE.features == [
        "EBS_MALWARE_PROTECTION",
        "EKS_AUDIT_LOGS",
        "LAMBDA_NETWORK_LOGS",
        "RDS_LOGIN_EVENTS",
        "RUNTIME_MONITORING",
        "S3_DATA_EVENTS",
    ]


def test_diagram_names_every_input_but_tags() -> None:
    """Each input of ``variables.tf``, but ``tags``, is in the diagram."""
    inputs = [name for name in MODULE.inputs if name != "tags"]
    assert DIAGRAM.missing(inputs) == []


def test_diagram_names_every_feature() -> None:
    """Each GuardDuty feature ``main.tf`` manages is in the diagram."""
    assert DIAGRAM.missing(MODULE.features) == []


def test_new_feature_missing_from_the_diagram_is_reported(tmp_path: Path) -> None:
    """A feature added to ``main.tf`` and not drawn is reported."""
    for name in ("main.tf", "variables.tf"):
        copy2(REPO_ROOT / name, tmp_path / name)
    main_tf = tmp_path / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            '"LAMBDA_NETWORK_LOGS",',
            '"LAMBDA_NETWORK_LOGS",\n      "EKS_RUNTIME_MONITORING",',
        ),
        encoding="utf-8",
    )
    features = TerraformModule(tmp_path).features
    assert "EKS_RUNTIME_MONITORING" in features
    assert DIAGRAM.missing(features) == ["EKS_RUNTIME_MONITORING"]


def test_new_input_missing_from_the_diagram_is_reported(tmp_path: Path) -> None:
    """An input added to ``variables.tf`` and not drawn is reported."""
    variables_tf = tmp_path / "variables.tf"
    variables_tf.write_text(
        (REPO_ROOT / "variables.tf").read_text(encoding="utf-8")
        + '\nvariable "enable_s3_malware_protection" {\n  type = bool\n}\n',
        encoding="utf-8",
    )
    inputs = [name for name in TerraformModule(tmp_path).inputs if name != "tags"]
    assert DIAGRAM.missing(inputs) == ["enable_s3_malware_protection"]
