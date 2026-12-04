"""Exercise wrapper arguments with fake Docker; no daemon or image required."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WRAPPER = Path(__file__).with_name("pi").resolve()


class WrapperTestCase(unittest.TestCase):
    wrapper = WRAPPER

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.capture = self.root / "docker-args.json"
        self.executable("docker", """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1] == "run":
    with open(os.environ["DOCKER_ARGS_FILE"], "w") as output:
        json.dump(sys.argv[2:], output)
""")
        # Avoid leaving the wrapper's browser bridge following a log in tests.
        self.executable("tail", "#!/bin/sh\nexit 0\n")
        self.env = {"HOME": str(self.root / "home"),
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                    "DOCKER_ARGS_FILE": str(self.capture)}

    def executable(self, name, content):
        path = self.bin / name
        path.write_text(content)
        path.chmod(0o755)

    def invoke_wrapper(self, *args):
        result = subprocess.run(["bash", str(self.wrapper), *args],
                                cwd=self.workspace, env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(self.capture.read_text())

    def invoke(self, *args):
        return self.invoke_wrapper("--", *args)


class WrapperTests(WrapperTestCase):
    def test_launch_without_attachments(self):
        args = self.invoke()
        self.assertNotIn("", args)
        self.assertIn("pi-yolo:base", args)
        self.assertIn("type=bind,source=" + str(self.workspace) + ",target=" + str(self.workspace) + ",readonly=false", args)
        self.assertEqual(args[args.index("--workdir") + 1], str(self.workspace))
        self.assertNotIn("--tmpfs", args)

    def test_external_file_arguments_are_forwarded_without_mounts(self):
        attachment = self.root / "input.json"
        extension = self.root / "extension.ts"
        attachment.write_text("{}")
        extension.write_text("export default function () {}")
        pi_args = ["@" + str(attachment), "--extension", str(extension)]
        args = self.invoke(*pi_args)
        self.assertEqual(args[-len(pi_args):], pi_args)
        for option in ("--volume", "--mount"):
            mounts = [args[i + 1] for i, arg in enumerate(args) if arg == option]
            self.assertFalse(any(str(path) in mount for path in (attachment, extension) for mount in mounts))

    def test_state_dir_replaces_default_agent_mount(self):
        state = self.root / "state"
        state.mkdir()
        args = self.invoke_wrapper("--state-dir", str(state), "--")
        self.assertIn(str(state) + ":/home/piuser/.pi/agent:rw", args)
        self.assertNotIn(str(self.root / "home/.pi/agent") + ":/home/piuser/.pi/agent:rw", args)

    def test_additional_files_and_directories_are_mounted(self):
        directory = self.root / "repository"
        directory.mkdir()
        result = self.root / "result.json"
        result.write_text("")
        args = self.invoke_wrapper("--mount", str(directory) + ":ro",
                                   "--mount", str(result) + ":rw", "--")
        self.assertIn(str(directory) + ":" + str(directory) + ":ro", args)
        self.assertIn(str(result) + ":" + str(result) + ":rw", args)

    def test_invalid_state_dir_and_mounts_are_rejected(self):
        symlink = self.root / "state-link"
        symlink.symlink_to(self.workspace, target_is_directory=True)
        for args in [("--state-dir", str(symlink), "--"),
                     ("--mount", str(self.workspace) + ":bad", "--"),
                     ("--mount", "relative:ro", "--")]:
            with self.subTest(args=args):
                result = subprocess.run(["bash", str(self.wrapper), *args],
                                        cwd=self.workspace, env=self.env,
                                        capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
