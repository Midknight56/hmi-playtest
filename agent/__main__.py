# SPDX-License-Identifier: Apache-2.0
"""Command line entry point for the playtest agent."""
import argparse
import sys
from pathlib import Path

from agent.run import SetupError, run


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"Error. {message}\n")


def port_number(value):
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("The port must be from 1 to 65535")
    return port


def action_budget(value):
    budget = int(value)
    if budget < 0:
        raise argparse.ArgumentTypeError("The action budget cannot be negative")
    return budget


def main(argv=None):
    parser = Parser(prog="python -m agent")
    commands = parser.add_subparsers(dest="command", required=True)
    playtest = commands.add_parser("run", help="Explore an app and write an offline report")
    playtest.add_argument("--machine", required=True, help="Name of the test machine")
    playtest.add_argument("--port", required=True, type=port_number, help="Local probe port")
    playtest.add_argument("--app", required=True, help="Exact executable name")
    playtest.add_argument("--budget", type=action_budget, default=60, help="Exploration input count")
    playtest.add_argument("--out", required=True, type=Path, help="Report folder")
    playtest.add_argument("--restart", help="Local shell command that restarts the app")
    playtest.add_argument("--adviser", action="store_true", help="Enable the optional local adviser")
    args = parser.parse_args(argv)

    try:
        report, count = run(machine=args.machine, port=args.port, app=args.app,
                            budget=args.budget, out=args.out, restart=args.restart,
                            adviser=args.adviser)
    except SetupError as error:
        print(f"Error. {error}", file=sys.stderr)
        return 2
    print(f"{count} {'finding' if count == 1 else 'findings'}. Report at {report}.")
    return int(count > 0)


if __name__ == "__main__":
    sys.exit(main())
