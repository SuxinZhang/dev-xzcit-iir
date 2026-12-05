"""Contract checks for the local fleet deployment MCP server."""

import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SERVER = Path(__file__).with_name("server.py")


class FleetMcpTest(unittest.TestCase):
    def test_activation_preserves_existing_camera_and_starts_no_inactive_drive_services(self):
        script = SERVER.with_name("activate.sh")
        self.assertTrue(script.is_file(), "activation script is missing")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            release = root / "release"
            systemd = home / ".config/systemd/user"
            (home / ".config/iir").mkdir(parents=True)
            (home / ".config/iir/wp5.env").write_text("ROS_LOCALHOST_ONLY=0\nIIR_CAMERA_WIDTH=640\n")
            (release / "tree/deploy/systemd").mkdir(parents=True)
            systemd.mkdir(parents=True)
            for name in ("iir.target", "iir-camera.service", "iir-camera-bridge.service",
                         "iir-mapping.service"):
                (release / "tree/deploy/systemd" / name).write_text("[Unit]\n")
            commands = root / "commands"
            commands.mkdir()
            log = root / "systemctl.log"
            systemctl = commands / "systemctl"
            systemctl.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$SYSTEMCTL_LOG\"\n"
                                 "case \"$*\" in *is-active*iir-web.service|*is-active*iir-camera.service) exit 0;;"
                                 " *is-active*) exit 3;; esac\n")
            systemctl.chmod(0o755)
            import os
            import subprocess
            env = os.environ | {"HOME": str(home), "PATH": str(commands) + ":" + os.environ["PATH"],
                                "SYSTEMCTL_LOG": str(log)}
            subprocess.run(["bash", str(script), str(release)], env=env, check=True,
                           capture_output=True, text=True)
            wp5 = (home / ".config/iir/wp5.env").read_text()
            self.assertIn("ROS_LOCALHOST_ONLY=1", wp5)
            self.assertIn("IIR_CAMERA_DEVICE=auto", wp5)
            self.assertIn("IIR_CAMERA_WIDTH=640", wp5)
            calls = log.read_text()
            self.assertIn("restart iir-camera.service", calls)
            self.assertNotIn("restart iir-chassis.service", calls)
            self.assertNotIn("start iir-nav.service", calls)

    def test_existing_https_setting_is_used_for_caddy_validation(self):
        script = SERVER.with_name("stage.sh")
        self.assertTrue(script.is_file(), "staging script is missing")
        text = script.read_text()
        self.assertIn('source "$HOME/.config/iir/fleet-https-20261205.env"', text)

    def test_server_exposes_deployment_tools_over_stdio(self):
        self.assertTrue(SERVER.is_file(), "MCP server is missing")
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def check():
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as client:
                    await client.initialize()
                    result = await client.list_tools()
                    names = {tool.name for tool in result.tools}
                    self.assertEqual(names, {"inspect_robot", "prepare_release", "deploy_robot"})

        asyncio.run(check())

    def test_deployment_rejects_a_different_robot_before_transferring(self):
        self.assertTrue(SERVER.is_file(), "MCP server is missing")
        spec = importlib.util.spec_from_file_location("fleet_mcp_server", SERVER)
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory)
            (bundle / "manifest.json").write_text(json.dumps({"git_sha": "a" * 40}))
            with patch.object(server, "inspect_robot", return_value={"hostname": "iir-2"}):
                with patch.object(server, "_run") as run:
                    with self.assertRaisesRegex(ValueError, "iir-2"):
                        server.deploy_robot("192.0.2.1", "operator", "iir-1", str(bundle))
                    run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
