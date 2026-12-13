"""A command shown in the terminal can be copied and run as is in a shell."""

import json
import subprocess
import sys

import pytest

from scaldys_project.common.utils import format_command
from tests.helpers import write_file

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("info_logs")]


def test_a_shown_command_runs_as_is_in_the_shell(tmp_path):
    """Run the shown line through the platform's shell: the program gets the same arguments."""
    args = ["plain", "with space", 'say "hi"', str(tmp_path / "a folder" / "file.txt"), ""]
    script = write_file(
        tmp_path / "echo args.py", "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"
    )
    line = format_command([sys.executable, str(script), *args])
    result = subprocess.run(line, shell=True, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == args
