import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

DEPLOY = Path(__file__).resolve().parents[1]


class DeploymentTest(unittest.TestCase):
    def test_mediamtx_audio_only_has_no_camera_path(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'media.json'
            env = os.environ | {'IIR_MEDIA_AUTH_SECRET': 'test-token',
                                'IIR_CAMERA_UPSTREAM': '',
                                'IIR_MEDIAMTX_CONFIG': str(target)}
            subprocess.run(['python3', str(DEPLOY / 'mediamtx/render.py')], env=env, check=True)
            self.assertEqual(set(json.loads(target.read_text())['paths']),
                             {'robot_mic', 'platform_voice'})

    def test_aec_load_failure_leaves_no_state_file(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\nimport sys\n'
                            'args=sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]: print("1 mic")\n'
                            'elif args == ["list", "short", "sinks"]: print("2 speaker")\n'
                            'elif args[0] == "load-module": sys.exit(1)\n'
                            'else: sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = os.environ | {'PATH': directory + ':' + os.environ['PATH'],
                                'IIR_AEC_SOURCE_MASTER': 'mic',
                                'IIR_AEC_SINK_MASTER': 'speaker',
                                'PULSE_SERVER': 'unix:/run/user/1000/pulse/native',
                                'IIR_AEC_STATE': str(state)}
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'start'], env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(state.exists())

    def _aec_env(self, state, pactl, systemctl=None):
        env = os.environ | {'IIR_PACTL': str(pactl),
                            'IIR_AEC_SOURCE_MASTER': 'mic',
                            'IIR_AEC_SINK_MASTER': 'speaker',
                            'IIR_AEC_CHECK_SECONDS': '0',
                            'PULSE_SERVER': 'unix:/run/user/1000/pulse/native',
                            'IIR_AEC_STATE': str(state)}
        if systemctl is not None:
            env['IIR_SYSTEMCTL'] = str(systemctl)
        return env

    def _fake_systemctl(self, directory):
        fake = Path(directory) / 'systemctl'
        fake.write_text('#!/usr/bin/env python3\n'
                        'import sys\n'
                        'print("systemctl", *sys.argv[1:], file=sys.stderr)\n')
        fake.chmod(0o755)
        return fake

    def test_aec_start_loads_module_when_none_is_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("1 mic")\n'
                            'elif args == ["list", "short", "sinks"]:\n'
                            '    print("2 speaker")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    pass\n'
                            'elif args[0] == "load-module":\n'
                            '    print(21)\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            # A stale id from before the module was unloaded must not be trusted.
            state.write_text('12\n')
            env = self._aec_env(state, fake)
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'start'], env=env,
                                    capture_output=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(state.read_text(), '21\n')

    def test_aec_start_reuses_live_module(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("1 mic\\n2 iir_aec_source")\n'
                            'elif args == ["list", "short", "sinks"]:\n'
                            '    print("2 speaker")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    print("12 module-echo-cancel source_name=iir_aec_source")\n'
                            'elif args[0] == "load-module":\n'
                            '    sys.exit(1)\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake)
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'start'], env=env,
                                    capture_output=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(state.read_text(), '12\n')

    def test_aec_start_replaces_module_without_its_source(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("1 mic")\n'
                            'elif args == ["list", "short", "sinks"]:\n'
                            '    print("2 speaker")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    print("12 module-echo-cancel source_name=iir_aec_source")\n'
                            'elif args[0] == "unload-module":\n'
                            '    sys.exit(0)\n'
                            'elif args[0] == "load-module":\n'
                            '    print(33)\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake)
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'start'], env=env,
                                    capture_output=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(state.read_text(), '33\n')

    def test_aec_stop_tolerates_vanished_module(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "modules"]:\n'
                            '    pass\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            state.write_text('12\n')
            env = self._aec_env(state, fake)
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'stop'], env=env,
                                    capture_output=True)
            self.assertEqual(result.returncode, 0)
            self.assertFalse(state.exists())

    def test_aec_watch_restarts_asr_after_reloading_module(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("1 mic")\n'
                            'elif args == ["list", "short", "sinks"]:\n'
                            '    print("2 speaker")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    pass\n'
                            'elif args[0] == "load-module":\n'
                            '    print(44)\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake, self._fake_systemctl(directory))
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'watch', '2'], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(state.read_text(), '44\n')
            # The module is new, so the running parec is on a source that no
            # longer exists: ASR must be restarted to reattach it.
            self.assertIn('restart iir-asr.service', result.stderr)

    def test_aec_watch_waits_for_second_bad_round_before_restarting(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("19 mic\\n31 iir_aec_source")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    print("12 module-echo-cancel source_name=iir_aec_source")\n'
                            'elif args == ["list", "short", "clients"]:\n'
                            '    print("160 protocol-native.c parec")\n'
                            'elif args == ["list", "short", "source-outputs"]:\n'
                            '    print("40 19 160 protocol-native.c s16le 1ch 16000Hz")\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake, self._fake_systemctl(directory))
            one = subprocess.run([str(DEPLOY / 'aec.sh'), 'watch', '1'], env=env,
                                 capture_output=True, text=True)
            self.assertEqual(one.returncode, 0)
            # A single round is not enough: the stream may just be moving.
            self.assertNotIn('restart iir-asr', one.stderr)
            two = subprocess.run([str(DEPLOY / 'aec.sh'), 'watch', '2'], env=env,
                                 capture_output=True, text=True)
            self.assertEqual(two.returncode, 0)
            self.assertIn('restart iir-asr.service', two.stderr)

    def test_aec_watch_leaves_asr_alone_when_module_is_healthy(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("1 mic\\n2 iir_aec_source")\n'
                            'elif args == ["list", "short", "sinks"]:\n'
                            '    print("2 speaker")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    print("12 module-echo-cancel source_name=iir_aec_source")\n'
                            'elif args[0] == "load-module":\n'
                            '    sys.exit(1)\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake, self._fake_systemctl(directory))
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'watch', '1'], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(state.read_text(), '12\n')
            self.assertNotIn('restart iir-asr', result.stderr)

    def test_aec_watch_keeps_going_when_master_source_is_gone(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'pactl'
            fake.write_text('#!/usr/bin/env python3\n'
                            'import sys\n'
                            'args = sys.argv[1:]\n'
                            'if args == ["list", "short", "sources"]:\n'
                            '    print("9 other")\n'
                            'elif args == ["list", "short", "modules"]:\n'
                            '    pass\n'
                            'else:\n'
                            '    sys.exit(2)\n')
            fake.chmod(0o755)
            state = Path(directory) / 'aec-state'
            env = self._aec_env(state, fake, self._fake_systemctl(directory))
            result = subprocess.run([str(DEPLOY / 'aec.sh'), 'watch', '1'], env=env,
                                    capture_output=True, text=True)
            # A missing microphone must not kill the watchdog: the USB device
            # comes back and the next round repairs the path.
            self.assertEqual(result.returncode, 0)
            self.assertIn('master source or sink is missing', result.stderr)
            self.assertNotIn('restart iir-asr', result.stderr)
            self.assertFalse(state.exists())

    def test_mediamtx_config_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'media.json'
            env = os.environ | {'IIR_MEDIA_AUTH_SECRET': 'test-password',
                                'IIR_CAMERA_UPSTREAM': 'rtsp://127.0.0.1:9999/camera',
                                'IIR_MEDIAMTX_CONFIG': str(target)}
            subprocess.run(['python3', str(DEPLOY / 'mediamtx/render.py')], env=env, check=True)
            config = json.loads(target.read_text())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(config['webrtcAddress'], '127.0.0.1:8889')
            self.assertEqual(config['rtspAddress'], '127.0.0.1:8554')
            self.assertEqual(config['paths']['camera']['source'], env['IIR_CAMERA_UPSTREAM'])
            users = config['authInternalUsers']
            self.assertEqual(users[0]['ips'], ['127.0.0.1'])
            self.assertEqual(users[0]['permissions'], [
                {'action': 'publish', 'path': 'platform_voice'},
                {'action': 'read', 'path': 'robot_mic'},
                {'action': 'read', 'path': 'camera'}])
            self.assertEqual(users[1]['permissions'], [
                {'action': 'publish', 'path': 'robot_mic'},
                {'action': 'read', 'path': 'platform_voice'}])

    def test_udev_uses_selected_devices_and_rejects_overlap(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'udevadm'
            fake.write_text('#!/usr/bin/env python3\nimport sys\ndev=sys.argv[-1]\n'
                            'assert sys.argv[1:4] == ["info", "--query=property", "--name"]\n'
                            'print("DEVPATH=/devices/" + dev.rsplit("/", 1)[-1])\n'
                            'print("SUBSYSTEM=" + ("video4linux" if dev.endswith("camera") else "tty"))\n')
            fake.chmod(0o755)
            env = os.environ | {'PATH': directory + ':' + os.environ['PATH']}
            cmd = ['python3', str(DEPLOY / 'generate-udev.py'), '--chassis', '/dev/chassis',
                   '--lidar', '/dev/lidar', '--camera', '/dev/camera']
            result = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(), [
                'SUBSYSTEM=="tty", DEVPATH=="/devices/chassis", SYMLINK+="iir_chassis"',
                'SUBSYSTEM=="tty", DEVPATH=="/devices/lidar", SYMLINK+="iir_lidar"',
                'SUBSYSTEM=="video4linux", DEVPATH=="/devices/camera", SYMLINK+="iir_camera"'])
            cmd[5] = '/dev/chassis'
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')

    def test_keywords_file_installs_on_fresh_target(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / 'models' / 'iir-keywords.txt'
            result = subprocess.run(['bash', str(DEPLOY / 'install-keywords.sh'),
                                     str(DEPLOY / 'kws/keywords.txt'), str(dest)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(dest.read_bytes(), (DEPLOY / 'kws/keywords.txt').read_bytes())
            self.assertEqual(dest.stat().st_mode & 0o777, 0o644)

    def test_keywords_file_keeps_on_site_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / 'iir-keywords.txt'
            dest.write_text('x iǎo x ún @小巡\n')
            result = subprocess.run(['bash', str(DEPLOY / 'install-keywords.sh'),
                                     str(DEPLOY / 'kws/keywords.txt'), str(dest)],
                                    capture_output=True, text=True)
            # A reinstall must not silently revert on-site keyword tuning.
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(dest.read_text(), 'x iǎo x ún @小巡\n')
            self.assertIn('Keeping existing keywords', result.stderr)

    def test_keywords_file_accepts_identical_target(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / 'iir-keywords.txt'
            dest.write_bytes((DEPLOY / 'kws/keywords.txt').read_bytes())
            result = subprocess.run(['bash', str(DEPLOY / 'install-keywords.sh'),
                                     str(DEPLOY / 'kws/keywords.txt'), str(dest)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('already current', result.stdout)

    def test_keywords_file_rejects_missing_or_empty_source(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory) / 'empty.txt'
            empty.write_text('')
            for source in (Path(directory) / 'absent.txt', empty):
                with self.subTest(source=source.name):
                    result = subprocess.run(['bash', str(DEPLOY / 'install-keywords.sh'),
                                             str(source), str(Path(directory) / 'out.txt')],
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse((Path(directory) / 'out.txt').exists())

    def test_install_installs_keyword_file(self):
        script = (DEPLOY / 'install.sh').read_text()
        self.assertIn('install-keywords.sh', script)
        self.assertIn('kws/keywords.txt', script)

    def test_install_python_deps_repairs_an_existing_venv(self):
        """A pre-existing venv is reused and FastAPI imports are verified.
        复用既有 venv，并校验 FastAPI 导入，避免部署因缺依赖无法启动。
        """
        install = (DEPLOY / 'install.sh').read_text()
        deps = (DEPLOY / 'install-python-deps.sh').read_text()
        self.assertIn('install-python-deps.sh', install)
        self.assertIn('Reusing existing virtual environment', install)
        self.assertNotIn('test ! -e "$venv_dir"', install)
        for token in ('pyvenv.cfg', 'ensurepip', 'import fastapi',
                      'Master/Gateway/requirements.txt',
                      'Master/OTA/requirements.txt'):
            self.assertIn(token, deps)

    def test_launchers_change_into_source_directories(self):
        """Launchers supply the env-dependent cwd that systemd cannot expand.
        启动脚本提供 systemd 无法展开的环境相关工作目录。
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            fake = base / 'python'
            fake.write_text('#!/usr/bin/env bash\n'
                            'printf "%s\\n" "$PWD"\n'
                            'printf "%s\\n" "$*"\n')
            fake.chmod(0o755)
            ros_setup = base / 'ros_setup.sh'
            ros_setup.write_text('export IIR_FAKE_ROS=1\n')
            ws_setup = base / 'ws_setup.sh'
            ws_setup.write_text('export IIR_FAKE_WS=1\n')
            env = os.environ | {
                'IIR_DEPLOY_DIR': str(DEPLOY),
                'IIR_PYTHON': str(fake),
                'IIR_ROS_SETUP': str(ros_setup),
                'IIR_ROS_WS_SETUP': str(ws_setup),
            }
            for script, expected in (
                ('run-gateway.sh', DEPLOY.parent / 'Master' / 'Gateway'),
                ('run-ota-agent.sh', DEPLOY.parent / 'Master' / 'OTA'),
            ):
                result = subprocess.run(['bash', str(DEPLOY / script)], env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertEqual(Path(lines[0]).resolve(), expected.resolve())
                self.assertEqual(lines[1], '-m app')

    def test_shipped_keywords_cover_observed_spellings(self):
        lines = [line.split() for line in
                 (DEPLOY / 'kws/keywords.txt').read_text().splitlines() if line.strip()]
        labels = [words[-1] for words in lines]
        # wake.py maps every label back to 小巡, so a new spelling must not
        # introduce a second wake name the ASR text path cannot match.
        self.assertTrue(all(label.startswith('@小巡') for label in labels), labels)
        self.assertIn('@小巡', labels)
        self.assertIn('@小巡小巡', labels)
        # 小能 is a distinct acoustic spelling (the ASR hears 小能小的意思);
        # 小寻/小群 are the same token sequence as 小巡 and need no line.
        self.assertIn(['x', 'iǎo', 'n', 'éng', '@小巡'], lines)

    def test_bridge_skips_cleanly_when_not_configured(self):
        # The legacy 8088 service owns the bridge role on the current board;
        # an empty IIR_WEB_BRIDGE must end the unit successfully, not failed.
        with tempfile.TemporaryDirectory() as directory:
            env = os.environ | {'IIR_WEB_BRIDGE': '', 'HOME': directory}
            result = subprocess.run(['bash', str(DEPLOY / 'run-bridge.sh')], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('bridge disabled', result.stdout)

    def test_bridge_requires_ros_setup_when_configured(self):
        with tempfile.TemporaryDirectory() as directory:
            env = os.environ | {'IIR_WEB_BRIDGE': str(Path(directory) / 'shim.py')}
            env.pop('IIR_ROS_SETUP', None)
            env.pop('IIR_ROS_WS_SETUP', None)
            result = subprocess.run(['bash', str(DEPLOY / 'run-bridge.sh')], env=env,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

    def test_audio_readiness_rejects_blocked_and_unavailable(self):
        script = r"""
import io, json, os, runpy, sys
from unittest.mock import patch
body = {'available': sys.argv[1] == 'true', 'blocked': None if sys.argv[2] == 'none' else 'failure',
        'owner': None, 'sos': False, 'sessions': {}}
os.environ['IIR_INTERACTION_TOKEN'] = 'token'
sys.argv = ['wait-ready.py', 'audio']
def response(request, timeout):
    assert request.get_header('Authorization') == 'Bearer token'
    return io.BytesIO(json.dumps(body).encode())
with patch('urllib.request.urlopen', response):
    runpy.run_path(os.environ['IIR_TEST_READY_SCRIPT'], run_name='__main__')
"""
        env = os.environ | {'IIR_TEST_READY_SCRIPT': str(DEPLOY / 'wait-ready.py')}
        for available, blocked, expected in [('true', 'none', True), ('true', 'failed', False), ('false', 'none', False)]:
            result = subprocess.run(['python3', '-c', script, available, blocked], env=env, capture_output=True)
            self.assertEqual(result.returncode == 0, expected)

    def test_gateway_readiness_allows_absent_rknn_backend_by_default(self):
        """wait-ready.py gateway passes when status=='ok' without RKNN model unless explicitly required.
        未部署 RKNN 模型时 wait-ready.py gateway 仅校验 Gateway 自身存活，显式开启要求时才拦截。
        """
        script = r"""
import io, json, os, runpy, sys
from unittest.mock import patch
body = {'status': 'ok', 'backend': {'ready': False}}
sys.argv = ['wait-ready.py', 'gateway']
with patch('urllib.request.urlopen', lambda req, timeout=0.5: io.BytesIO(json.dumps(body).encode())):
    runpy.run_path(os.environ['IIR_TEST_READY_SCRIPT'], run_name='__main__')
"""
        env = os.environ | {'IIR_TEST_READY_SCRIPT': str(DEPLOY / 'wait-ready.py')}
        env.pop('IIR_REQUIRE_VISION_BACKEND', None)
        ok = subprocess.run(['python3', '-c', script], env=env, capture_output=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        strict = subprocess.run(['python3', '-c', script],
                                env=env | {'IIR_REQUIRE_VISION_BACKEND': 'true'},
                                capture_output=True)
        self.assertNotEqual(strict.returncode, 0)

    def test_run_chassis_uses_v3_and_supports_env_overrides(self):
        """run-chassis.sh enforces device presence, defaults to protocol=v3 and 1.0 m/s, and honors env overrides.
        验证 run-chassis.sh 校验运行串口存在、默认启用 protocol=v3 与 1.0 m/s 限速并支持环境变量覆盖。
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            fake_ros2 = base / 'ros2'
            fake_ros2.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*"\n')
            fake_ros2.chmod(0o755)
            ros_setup = base / 'ros_setup.sh'
            ros_setup.write_text('export IIR_FAKE_ROS=1\n')
            ws_setup = base / 'ws_setup.sh'
            ws_setup.write_text('export IIR_FAKE_WS=1\n')
            dev = base / 'iir_chassis'
            dev.write_text('')

            env = os.environ | {
                'PATH': str(base) + ':' + os.environ['PATH'],
                'IIR_DEPLOY_DIR': str(DEPLOY),
                'IIR_ROS_SETUP': str(ros_setup),
                'IIR_ROS_WS_SETUP': str(ws_setup),
                'IIR_CHASSIS_DEVICE': str(dev),
            }
            res = subprocess.run(['bash', str(DEPLOY / 'run-chassis.sh')], env=env,
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn('run c50c_uart3 c50c_uart3_node', res.stdout)
            self.assertIn('drive_firmware_protocol:=v3', res.stdout)
            self.assertIn('drive_max_linear_mps:=1.0', res.stdout)
            self.assertIn('drive_enable:=true', res.stdout)
            self.assertIn('drive_input_enable:=true', res.stdout)
            self.assertIn('drive_fd_authorised:=true', res.stdout)

            # Verify env override works and missing serial device fails closed.
            # 验证环境变量覆盖生效，且串口缺失时失败关闭。
            env_override = env | {'IIR_CHASSIS_MAX_LINEAR_MPS': '0.8'}
            res_over = subprocess.run(['bash', str(DEPLOY / 'run-chassis.sh')], env=env_override,
                                      capture_output=True, text=True)
            self.assertEqual(res_over.returncode, 0, res_over.stderr)
            self.assertIn('drive_max_linear_mps:=0.8', res_over.stdout)

            env_missing = env | {'IIR_CHASSIS_DEVICE': str(base / 'missing_tty')}
            res_missing = subprocess.run(['bash', str(DEPLOY / 'run-chassis.sh')], env=env_missing,
                                         capture_output=True, text=True)
            self.assertNotEqual(res_missing.returncode, 0)

    def test_run_nav_launches_perception_ekf_and_nav2_with_env_overrides(self):
        """run-nav.sh launches opi_robot, static TFs, ekf, optional vision, and Nav2 stacks.
        验证 run-nav.sh 启动 opi_robot、静态 TF、ekf、导航视觉与 Nav2 定位导航栈。
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            log_file = base / 'ros2_calls.log'
            fake_ros2 = base / 'ros2'
            fake_ros2.write_text(
                '#!/usr/bin/env bash\n'
                f'printf "%s\\n" "$*" >> "{log_file}"\n'
                'sleep 0.15\n'
            )
            fake_ros2.chmod(0o755)
            ros_setup = base / 'ros_setup.sh'
            ros_setup.write_text('export IIR_FAKE_ROS=1\n')
            ws_setup = base / 'ws_setup.sh'
            ws_setup.write_text('export IIR_FAKE_WS=1\n')

            env = os.environ | {
                'PATH': str(base) + ':' + os.environ['PATH'],
                'IIR_DEPLOY_DIR': str(DEPLOY),
                'IIR_ROS_SETUP': str(ros_setup),
                'IIR_ROS_WS_SETUP': str(ws_setup),
                'IIR_NAV_VISION_ENABLE': 'true',
                'IIR_NAV_MAX_SPEED': '0.25',
            }
            res = subprocess.run(['bash', str(DEPLOY / 'run-nav.sh')], env=env,
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            calls = log_file.read_text(encoding='utf-8')
            self.assertIn('launch opi_robot robot.launch.py', calls)
            self.assertIn('enable_navigation_vision:=true', calls)
            self.assertIn('run tf2_ros static_transform_publisher', calls)
            self.assertIn('run robot_localization ekf_node', calls)
            self.assertIn('nav2_localization.launch.py', calls)
            self.assertIn('nav2_navigation.launch.py', calls)
            self.assertIn('max_speed:=0.25', calls)
            camera_args = next(line.split() for line in calls.splitlines()
                               if '--child-frame-id camera_link' in line)
            laser_args = next(line.split() for line in calls.splitlines()
                              if '--child-frame-id laser' in line)
            camera_x = float(camera_args[camera_args.index('--x') + 1])
            camera_y = float(camera_args[camera_args.index('--y') + 1])
            camera_z = float(camera_args[camera_args.index('--z') + 1])
            camera_roll = float(camera_args[camera_args.index('--roll') + 1])
            camera_pitch = float(camera_args[camera_args.index('--pitch') + 1])
            camera_yaw = float(camera_args[camera_args.index('--yaw') + 1])
            laser_x = float(laser_args[laser_args.index('--x') + 1])
            laser_y = float(laser_args[laser_args.index('--y') + 1])
            laser_z = float(laser_args[laser_args.index('--z') + 1])
            self.assertAlmostEqual(laser_x + 0.10 - camera_x, 0.37)
            self.assertAlmostEqual(camera_y, laser_y)
            self.assertAlmostEqual(camera_z - laser_z, 0.45)

            # Check independent measured ground points using undistorted camera rays.
            # 使用去畸变的相机射线检查未参与拟合的实测地面点。
            cr, sr = math.cos(camera_roll), math.sin(camera_roll)
            cp, sp = math.cos(camera_pitch), math.sin(camera_pitch)
            cy, sy = math.cos(camera_yaw), math.sin(camera_yaw)
            checks = [
                ((0.07305149, -0.04478870), (0.955, 0.0)),
                ((0.18278610, -0.11514888), (1.205, -0.15)),
                ((0.00866562, -0.21936702), (1.605, 0.12)),
            ]
            for (optical_x, optical_y), (expected_x, expected_y) in checks:
                x, y, z = 1.0, -optical_x, -optical_y
                y, z = cr * y - sr * z, sr * y + cr * z
                x, z = cp * x + sp * z, -sp * x + cp * z
                x, y = cy * x - sy * y, sy * x + cy * y
                self.assertLess(z, 0)
                distance = -camera_z / z
                error = math.hypot(camera_x + distance * x - expected_x,
                                   camera_y + distance * y - expected_y)
                self.assertLessEqual(error, 0.10)

    def test_chassis_nav_units_and_iir_target_contracts(self):
        """Verify iir-chassis, iir-nav, iir.target, install.sh, and health.sh contracts.
        验证 iir-chassis、iir-nav、iir.target、install.sh 与 health.sh 的部署契约。
        """
        chassis = (DEPLOY / 'systemd/iir-chassis.service').read_text(encoding='utf-8')
        nav = (DEPLOY / 'systemd/iir-nav.service').read_text(encoding='utf-8')
        target = (DEPLOY / 'systemd/iir.target').read_text(encoding='utf-8')
        install = (DEPLOY / 'install.sh').read_text(encoding='utf-8')
        health = (DEPLOY / 'health.sh').read_text(encoding='utf-8')

        self.assertIn('PartOf=iir.target', chassis)
        self.assertIn('run-chassis.sh', chassis)
        self.assertIn('WantedBy=default.target', chassis)

        self.assertIn('PartOf=iir.target', nav)
        self.assertIn('After=iir-chassis.service', nav)
        self.assertIn('Wants=iir-chassis.service', nav)
        self.assertIn('run-nav.sh', nav)
        self.assertIn('WantedBy=default.target', nav)

        req_line = next(line for line in target.splitlines() if line.startswith('Requires='))
        wants_line = next(line for line in target.splitlines() if line.startswith('Wants='))
        # iir-chassis.service must be in Wants= (not Requires=) so OTA stopping it
        # does not cascade-stop iir.target / iir-gateway / iir-https during flashing.
        # iir-chassis.service 必须位于 Wants= 而非 Requires=，防止 OTA 刷机停底盘桥时级联拉停网关与 HTTPS。
        self.assertIn('iir-chassis.service', wants_line)
        self.assertNotIn('iir-chassis.service', req_line)
        self.assertIn('iir-chassis.service', health)
        for core in ('iir-nav.service', 'iir-gateway.service',
                     'iir-web.service', 'iir-web-bridge.service', 'iir-https.service'):
            self.assertIn(core, req_line)
            self.assertIn(core, health)
        for opt in ('iir-asr.service', 'iir-aec.service', 'iir-aec-watch.service',
                    'iir-vision-rknn.service', 'iir-mediamtx.service'):
            self.assertIn(opt, wants_line)
            self.assertNotIn(opt, req_line)
            self.assertNotIn(opt, health)
        self.assertNotIn('iir-ota-agent.service', target)

        self.assertIn('systemctl --user enable --now iir-ota-agent.service', install)
        self.assertIn('c50c-chassis.service', install)
        self.assertIn('loginctl show-user', install)
        self.assertIn('sudo loginctl enable-linger', install)
        self.assertIn('/opt/iir', install)
        self.assertIn('dialout', install)
        for pkg in ('c50c_odom', 'c50c_uart3', 'opi_robot'):
            self.assertIn(pkg, install)

    def test_install_preflight_checks_root_writable_and_dialout_group(self):
        """install.sh fails fast when IIR_OTA_ROOT is unwritable/missing or user lacks dialout group.
        验证 install.sh 在 /opt/iir 不可写/缺失或当前用户不在 dialout 组时快速失败并给出明确提示。
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            fake_bin = base / 'bin'
            fake_bin.mkdir()
            # Fake `id` returning a user without the dialout group.
            # 模拟未加入 dialout 组的 id 命令输出。
            fake_id = fake_bin / 'id'
            fake_id.write_text('#!/usr/bin/env bash\n'
                               'if [ "${1:-}" = "-nG" ]; then echo "orangepi sudo"; else echo "orangepi"; fi\n')
            fake_id.chmod(0o755)

            common_env = os.environ | {
                'PATH': f'{fake_bin}:{os.environ["PATH"]}',
                'USER': 'orangepi',
                'IIR_DEPLOY_DIR': str(DEPLOY),
                'IIR_PYTHON': str(base / 'venv/bin/python'),
                'IIR_MEDIAMTX_BIN': str(base / 'mediamtx'),
                'IIR_KWS_KEYWORDS': str(base / 'keywords.txt'),
            }

            # Case 1: missing IIR_OTA_ROOT must fail with sudo mkdir/chown hint.
            # 用例 1：IIR_OTA_ROOT 缺失时报错并提示 mkdir/chown。
            res_missing = subprocess.run(
                ['bash', str(DEPLOY / 'install.sh')],
                env=common_env | {'IIR_OTA_ROOT': str(base / 'absent_opt_iir')},
                capture_output=True, text=True,
            )
            self.assertNotEqual(res_missing.returncode, 0)
            self.assertIn('not writable', res_missing.stderr)

            # Case 2: writable IIR_OTA_ROOT but missing dialout group must fail with usermod hint.
            # 用例 2：IIR_OTA_ROOT 可写但用户不在 dialout 组时报错并提示 usermod -aG dialout。
            writable_root = base / 'opt_iir'
            writable_root.mkdir()
            res_nodialout = subprocess.run(
                ['bash', str(DEPLOY / 'install.sh')],
                env=common_env | {'IIR_OTA_ROOT': str(writable_root)},
                capture_output=True, text=True,
            )
            self.assertNotEqual(res_nodialout.returncode, 0)
            self.assertIn('dialout', res_nodialout.stderr)
            self.assertIn('usermod -aG dialout', res_nodialout.stderr)

    def test_run_vision_uses_capture_only_with_old_model_environment(self):
        """Start capture-only mode even when an older environment names an RKNN model.
        旧环境仍配置 RKNN 模型时也启动纯抓拍模式。
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            fake_ros2 = base / 'ros2'
            fake_ros2.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*"\n')
            fake_ros2.chmod(0o755)
            ros_setup = base / 'ros_setup.sh'
            ros_setup.write_text('export IIR_FAKE_ROS=1\n')
            ws_setup = base / 'ws_setup.sh'
            ws_setup.write_text('export IIR_FAKE_WS=1\n')

            env = os.environ | {
                'PATH': str(base) + ':' + os.environ['PATH'],
                'IIR_ROS_SETUP': str(ros_setup),
                'IIR_ROS_WS_SETUP': str(ws_setup),
            }
            env.update({'IIR_RKNN_BACKEND': 'rknn',
                        'IIR_RKNN_MODEL': '/missing/model.rknn',
                        'IIR_VISION_ALLOW_LABELS': 'person'})
            res = subprocess.run(['bash', str(DEPLOY / 'run-vision.sh')], env=env,
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn('backend:=passthrough', res.stdout)
            self.assertNotIn('model_file:=', res.stdout)
            self.assertNotIn('allow_labels:=', res.stdout)


if __name__ == '__main__':
    unittest.main()
