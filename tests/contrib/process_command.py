"""
Run by ``test_prometheus`` as a command of the command line: the project of an
application with the pages of Prometheus and metrics that go elsewhere.
"""

import sys

from ingots.defaults.cli import CommandRunner

from .test_prometheus import PushedProject

if __name__ == "__main__":
    sys.exit(CommandRunner(PushedProject, sys.argv[1:]).run())
