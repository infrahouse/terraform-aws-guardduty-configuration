#!/usr/bin/env python3
"""
Draw the module's architecture diagram, ``architecture.svg``, next to this file.

The diagram shows what the module configures: the GuardDuty detector and its features, where
GuardDuty manages Runtime Monitoring's agent, and where findings go. It is written by hand, as
SVG with real text, and needs only Python's standard library.

Usage::

    python docs/assets/architecture.py           # write architecture.svg
    python docs/assets/architecture.py --check   # exit 1 if architecture.svg is out of date

Change the diagram here, never in the SVG. ``FOUNDATIONAL``, ``ALWAYS_ON``, ``EKS_AUDIT_LOGS`` and
``AGENT_INPUTS`` name the module's features and inputs: keep them in step with ``main.tf`` and
``variables.tf``.
"""

import argparse
import sys
import textwrap
from html import escape
from pathlib import Path
from typing import List, Optional, Tuple

OUTPUT = Path(__file__).resolve().with_name("architecture.svg")

WIDTH, HEIGHT = 1480, 1000
# The SVG keeps to the line length of the rest of the repository.
LINE_LENGTH = 120

INK = "#1f2938"
MUTED = "#546173"
LINE = "#9ca3b0"
PANEL = "#f4f5f7"
WHITE = "#ffffff"
BLUE_FILL, BLUE_LINE = "#dbebff", "#1c4fd9"
GREEN_FILL, GREEN_LINE = "#dbf7e6", "#14803d"

SANS = 'Inter, "Segoe UI", "Helvetica Neue", Helvetica, Arial, "Liberation Sans", sans-serif'
MONO = (
    '"DejaVu Sans Mono", Menlo, Consolas, "Liberation Mono", "Courier New", monospace'
)

# What GuardDuty analyzes with any detector, whatever the module sets.
FOUNDATIONAL = ["CloudTrail management events", "VPC Flow Logs", "DNS query logs"]

# The features main.tf always enables: (label, GuardDuty's feature name).
ALWAYS_ON = [
    ("S3 data events", "S3_DATA_EVENTS"),
    ("EBS malware protection", "EBS_MALWARE_PROTECTION"),
    ("RDS login events", "RDS_LOGIN_EVENTS"),
    ("Lambda network logs", "LAMBDA_NETWORK_LOGS"),
]

# The feature an input sets: (label, feature name, input, what the default does).
EKS_AUDIT_LOGS = (
    "EKS audit logs",
    "EKS_AUDIT_LOGS",
    "enable_eks_audit_logs",
    "on for a new detector, unless you set it",
)

# Runtime Monitoring's agent management: (input, default, where the agent runs, how).
AGENT_INPUTS = [
    (
        "enable_ec2_agent_management",
        "on by default",
        "EC2 instances",
        "the ones Systems Manager manages",
    ),
    (
        "enable_eks_addon_management",
        "off by default",
        "EKS clusters",
        "as the add-on aws-guardduty-agent",
    ),
    (
        "enable_ecs_fargate_agent_management",
        "off by default",
        "ECS Fargate tasks",
        "as a sidecar container in new tasks",
    ),
]

# Where GuardDuty's findings go: (destination, lines of detail).
DESTINATIONS = [
    ("GuardDuty", ["console and API, kept 90 days"]),
    ("EventBridge", ["the default event bus"]),
    ("Security Hub", ["when it is on in the same", "account and Region"]),
]


class Drawing:
    """An SVG document built element by element."""

    def __init__(self, width: int, height: int, title: str, description: str) -> None:
        """
        Start a drawing on a white background.

        :param width: Width of the drawing, in pixels.
        :param height: Height of the drawing, in pixels.
        :param title: Short name of the drawing, for screen readers.
        :param description: What the drawing shows, for screen readers.
        """
        self._lines: List[str] = []
        self._element(
            "svg",
            [
                'xmlns="http://www.w3.org/2000/svg"',
                f'width="{width}"',
                f'height="{height}"',
                f'viewBox="0 0 {width} {height}"',
                'role="img"',
                'aria-labelledby="title desc"',
            ],
            close=False,
        )
        self._element("title", ['id="title"'], title)
        self._lines.append('<desc id="desc">')
        self._lines.extend(textwrap.wrap(escape(description), LINE_LENGTH - 4))
        self._lines.append("</desc>")
        self._lines.extend(
            [
                "<style>",
                f"text {{ font-family: {SANS}; }}",
                f".mono {{ font-family: {MONO}; }}",
                "</style>",
            ]
        )
        self._element(
            "rect", [f'width="{width}"', f'height="{height}"', f'fill="{WHITE}"']
        )

    def _element(
        self,
        name: str,
        attributes: List[str],
        content: Optional[str] = None,
        close: bool = True,
    ) -> None:
        """
        Add an element, breaking it between attributes so that no line passes ``LINE_LENGTH``.

        Text content is never broken or padded: whitespace there would move the text.

        :param name: The element's name.
        :param attributes: Its attributes, each as ``name="value"``.
        :param content: Its text content, or None for an element with none.
        :param close: False to leave the element open, as the root element is until ``svg()``.
        :raises ValueError: If an attribute or the content can't fit a line.
        """
        if content is not None:
            ending = f">{escape(content)}</{name}>"
        else:
            ending = "/>" if close else ">"
        lines: List[str] = []
        current = f"<{name}"
        for attribute in attributes:
            if len(current) + 1 + len(attribute) > LINE_LENGTH:
                lines.append(current)
                current = "  " + attribute
            else:
                current += " " + attribute
        if len(current) + len(ending) > LINE_LENGTH:
            lines.append(current)
            current = "  " + ending
        else:
            current += ending
        lines.append(current)
        too_long = [line for line in lines if len(line) > LINE_LENGTH]
        if too_long:
            raise ValueError(
                f"Can't fit {LINE_LENGTH} characters: {too_long[0]!r}. Shorten the text."
            )
        self._lines.extend(lines)

    def box(
        self,
        box: Tuple[int, int, int, int],
        fill: str,
        line: str,
        radius: int = 14,
        width: float = 2.5,
        dashed: bool = False,
    ) -> None:
        """
        Draw a rounded rectangle.

        :param box: Left, top, width and height.
        :param fill: Fill color.
        :param line: Border color.
        :param radius: Corner radius.
        :param width: Border width.
        :param dashed: Whether the border is dashed.
        """
        left, top, box_width, box_height = box
        attributes = [
            f'x="{left}"',
            f'y="{top}"',
            f'width="{box_width}"',
            f'height="{box_height}"',
            f'rx="{radius}"',
            f'fill="{fill}"',
            f'stroke="{line}"',
            f'stroke-width="{width}"',
        ]
        if dashed:
            attributes.append('stroke-dasharray="9 6"')
        self._element("rect", attributes)

    def text(
        self,
        left: int,
        baseline: int,
        content: str,
        size: int = 18,
        bold: bool = False,
        color: str = INK,
        mono: bool = False,
        anchor: Optional[str] = None,
    ) -> None:
        """
        Draw one line of text.

        :param left: Where the text starts, or its middle or end, depending on ``anchor``.
        :param baseline: The text's baseline.
        :param content: The text.
        :param size: Font size, in pixels.
        :param bold: Whether the text is bold.
        :param color: Text color.
        :param mono: Whether to use the monospace font, for names from the code.
        :param anchor: ``middle`` or ``end`` to center the text on ``left`` or end it there.
        """
        attributes = [
            f'x="{left}"',
            f'y="{baseline}"',
            f'font-size="{size}"',
            f'fill="{color}"',
        ]
        if bold:
            attributes.append('font-weight="700"')
        if mono:
            attributes.append('class="mono"')
        if anchor:
            attributes.append(f'text-anchor="{anchor}"')
        self._element("text", attributes, content)

    def arrow(self, start: int, end: int, height: int, color: str = INK) -> None:
        """
        Draw a horizontal arrow that points right.

        :param start: Where the arrow starts.
        :param end: Where its head ends.
        :param height: The arrow's vertical position.
        :param color: Arrow color.
        """
        self._element(
            "path",
            [
                f'd="M{start} {height} H{end - 12}"',
                f'stroke="{color}"',
                'stroke-width="4"',
                'fill="none"',
            ],
        )
        self._element("path", [f'd="M{end} {height} l-18 -9 v18 z"', f'fill="{color}"'])

    def svg(self) -> str:
        """
        Return the drawing.

        :return: The SVG document, ending with a newline.
        """
        return "\n".join(self._lines + ["</svg>"]) + "\n"


def render() -> str:
    """
    Draw the diagram.

    :return: The diagram as an SVG document.
    """
    drawing = Drawing(
        WIDTH,
        HEIGHT,
        "What the module configures",
        "Your Terraform applies the module in one AWS account and Region. The module creates one "
        "GuardDuty detector. It always turns on S3 data events, EBS malware protection, RDS login "
        "events, Lambda network logs and Runtime Monitoring. Inputs set EKS audit logs and choose "
        "where GuardDuty manages Runtime Monitoring's agent: EC2 instances, EKS clusters and ECS "
        "Fargate tasks. Findings go to GuardDuty, EventBridge and, when it is on, Security Hub.",
    )

    # Your Terraform, on the left.
    drawing.box((24, 24, 240, 170), PANEL, LINE)
    drawing.text(44, 66, "Your Terraform", size=24, bold=True)
    drawing.text(44, 102, 'module "guard_duty"', size=16, mono=True)
    drawing.text(44, 140, "one AWS account,", size=18, color=MUTED)
    drawing.text(44, 165, "one Region", size=18, color=MUTED)
    drawing.arrow(264, 312, 109)
    for line, content in enumerate(
        [
            "The module creates",
            "only GuardDuty",
            "resources: one detector",
            "and its features.",
        ]
    ):
        drawing.text(28, 236 + 25 * line, content, size=18, color=MUTED)

    # The detector.
    drawing.box((312, 24, 728, 816), WHITE, INK, radius=20, width=3)
    drawing.text(336, 70, "GuardDuty detector", size=30, bold=True)
    drawing.text(
        1016, 70, "one per account and Region", size=19, color=MUTED, anchor="end"
    )

    drawing.text(336, 110, "Part of every detector", size=18, color=MUTED)
    left = 332
    for label, chip_width in zip(FOUNDATIONAL, (308, 174, 180)):
        drawing.box((left, 122, chip_width, 48), PANEL, LINE, radius=10, width=2)
        drawing.text(left + chip_width // 2, 153, label, size=18, anchor="middle")
        left += chip_width + 13

    drawing.text(336, 208, "Turned on by the module", size=18, color=MUTED)
    for index, (label, feature) in enumerate(ALWAYS_ON):
        left = 332 + 350 * (index % 2)
        top = 220 + 82 * (index // 2)
        drawing.box((left, top, 338, 70), BLUE_FILL, BLUE_LINE, radius=10, width=2)
        drawing.text(left + 18, top + 31, label, size=21, bold=True)
        drawing.text(left + 18, top + 55, feature, size=16, mono=True, color=MUTED)

    drawing.text(336, 410, "Set by an input", size=18, color=MUTED)
    label, feature, variable, default = EKS_AUDIT_LOGS
    drawing.box((332, 422, 688, 70), WHITE, BLUE_LINE, radius=10, width=2, dashed=True)
    drawing.text(350, 453, label, size=21, bold=True)
    drawing.text(350, 477, feature, size=16, mono=True, color=MUTED)
    drawing.text(1002, 452, variable, size=18, mono=True, anchor="end")
    drawing.text(1002, 477, default, size=17, color=MUTED, anchor="end")

    # Runtime Monitoring, its agent inputs, and where the agent runs.
    drawing.box((332, 516, 688, 304), GREEN_FILL, GREEN_LINE, radius=14)
    drawing.text(350, 556, "Runtime Monitoring", size=24, bold=True)
    drawing.text(
        1002, 555, "RUNTIME_MONITORING", size=16, mono=True, color=MUTED, anchor="end"
    )
    drawing.text(
        350,
        586,
        "Always on. Inputs choose where GuardDuty manages its agent:",
        size=18,
        color=MUTED,
    )
    drawing.text(1100, 582, "The agent runs on", size=22, bold=True)
    for index, (variable, default, target, how) in enumerate(AGENT_INPUTS):
        top = 602 + 70 * index
        drawing.box(
            (350, top, 652, 60), WHITE, GREEN_LINE, radius=10, width=2, dashed=True
        )
        drawing.text(368, top + 37, variable, size=18, mono=True)
        drawing.text(984, top + 37, default, size=18, color=MUTED, anchor="end")
        drawing.arrow(1040, 1100, top + 30, color=GREEN_LINE)
        drawing.box((1100, top, 356, 60), PANEL, LINE, radius=10, width=2)
        drawing.text(1118, top + 26, target, size=19, bold=True)
        drawing.text(1118, top + 48, how, size=16, color=MUTED)

    # Where findings go, on the right.
    drawing.box((1100, 24, 356, 436), PANEL, LINE)
    drawing.text(1120, 66, "Findings go to", size=24, bold=True)
    drawing.arrow(1040, 1100, 240)
    top = 84
    for destination, details in DESTINATIONS:
        height = 40 + 22 * len(details)
        drawing.box((1116, top, 324, height), WHITE, LINE, radius=10, width=2)
        drawing.text(1134, top + 28, destination, size=20, bold=True)
        for line, detail in enumerate(details):
            drawing.text(1134, top + 50 + 22 * line, detail, size=16, color=MUTED)
        top += height + 10
    drawing.box((1116, top + 6, 324, 96), WHITE, INK, radius=10, width=2, dashed=True)
    drawing.text(1134, top + 36, "finding_publishing_frequency", size=16, mono=True)
    drawing.text(1134, top + 62, "how often GuardDuty sends", size=16, color=MUTED)
    drawing.text(1134, top + 84, "updates of a finding", size=16, color=MUTED)

    # The legend and the tag that overrides an agent input.
    drawing.box((24, 872, 34, 24), PANEL, LINE, radius=6, width=2)
    drawing.text(68, 891, "part of every detector", size=18, color=MUTED)
    drawing.box((300, 872, 34, 24), BLUE_FILL, BLUE_LINE, radius=6, width=2)
    drawing.text(344, 891, "turned on by the module", size=18, color=MUTED)
    drawing.box((596, 872, 34, 24), WHITE, INK, radius=6, width=2, dashed=True)
    drawing.text(640, 891, "set by an input", size=18, color=MUTED)
    for line, content in enumerate(
        [
            "Tag an instance or a cluster GuardDutyManaged = false to leave it out. With an agent input off,",
            "GuardDuty manages the agent only on the resources tagged GuardDutyManaged = true.",
        ]
    ):
        drawing.text(24, 940 + 26 * line, content, size=18, color=MUTED)
    return drawing.svg()


def main() -> int:
    """
    Write the diagram, or check that the committed one is up to date.

    :return: 0, or 1 when ``--check`` finds the committed diagram out of date.
    """
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="don't write: exit 1 if architecture.svg differs from what this script draws",
    )
    args = parser.parse_args()
    svg = render()
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != svg:
            print(f"{OUTPUT.name} is out of date: run python {Path(__file__).name}")
            return 1
        return 0
    # newline="\n" keeps the file the same on every platform.
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as output:
        output.write(svg)
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
