"""Tests for the rad-bat generic workflow."""

import json
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from rad_bat import cli, logs
from rad_bat.config import load_project_config
from rad_bat.errors import RadBatError
from rad_bat.provenance import (
    check_provenance,
    collect_provenance,
    read_provenance,
    write_provenance,
)
from rad_bat.runner import expand_command, run_command, scheduler_pass_fds
from rad_bat.workflows import (
    _git_checkout,
    _project_spec,
    _render_machine_environment,
    _reset_environment,
    _spack_process_environment,
    run_spack,
)


SPACK_COMMIT = "2a4c87fd44bd303643c0b0e0d7ed6fe1d1a23937"


def write_config(root: Path, command=None, spec_fragments=None) -> None:
    document = {
        "schema_version": 1,
        "project": {
            "package": "umpire",
            "command": command or ["project-driver", "{host_config}", "{work_dir}", "{jobs}"],
        },
        "spack": {
            "url": "https://example.invalid/spack.git",
            "commit": SPACK_COMMIT,
            "environment": "machine/{sys_type}/spack.yaml",
            "repositories": [{"path": "local-repo"}],
        },
    }
    if spec_fragments is not None:
        document["spack"]["spec_fragments"] = spec_fragments
    (root / ".rad-bat.json").write_text(json.dumps(document), encoding="utf-8")


class ConfigTests(unittest.TestCase):
    def test_valid_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            config = load_project_config(root)
            self.assertEqual(config.package, "umpire")
            self.assertEqual(config.spack.commit, SPACK_COMMIT)

    def test_rejects_partial_placeholder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root, ["project-driver", "--prefix={work_dir}"])
            with self.assertRaisesRegex(RadBatError, "partial placeholder"):
                load_project_config(root)

    def test_rejects_moving_spack_reference(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            document = json.loads((root / ".rad-bat.json").read_text(encoding="utf-8"))
            document["spack"]["commit"] = "develop"
            (root / ".rad-bat.json").write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaisesRegex(RadBatError, "full 40-character"):
                load_project_config(root)

    def test_loads_multiple_conditional_spec_fragments(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root, spec_fragments=[
                {"if_env": "CAMP_REFERENCE", "value": "^camp@git.{CAMP_REFERENCE}=main"},
                {"if_env": "CHAI_REFERENCE", "value": "^chai@git.{CHAI_REFERENCE}=develop"},
            ])
            config = load_project_config(root)
            self.assertEqual(len(config.spack.spec_fragments), 2)
            self.assertEqual(config.spack.spec_fragments[0].if_env, "CAMP_REFERENCE")

    def test_rejects_invalid_spec_fragment_environment_variable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root, spec_fragments=[
                {"if_env": "CAMP-REFERENCE", "value": "^camp@git.{CAMP-REFERENCE}=main"},
            ])
            with self.assertRaisesRegex(RadBatError, "environment-variable name"):
                load_project_config(root)

    def test_rejects_mismatched_spec_fragment_placeholder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root, spec_fragments=[
                {"if_env": "CAMP_REFERENCE", "value": "^camp@git.{OTHER_REFERENCE}=main"},
            ])
            with self.assertRaisesRegex(RadBatError, "CAMP_REFERENCE"):
                load_project_config(root)


class RunnerTests(unittest.TestCase):
    def test_expands_whole_arguments(self):
        self.assertEqual(
            expand_command(["driver", "{work_dir}"], {"work_dir": "/tmp/build"}),
            ["driver", "/tmp/build"],
        )

    def test_rejects_partial_arguments(self):
        with self.assertRaisesRegex(RadBatError, "partial"):
            expand_command(["--work-dir={work_dir}"], {"work_dir": "/tmp/build"})

    def test_preserves_valid_pmi_descriptor(self):
        read_descriptor, write_descriptor = os.pipe()
        try:
            environment = {"PMI_FD": str(read_descriptor)}
            self.assertEqual(scheduler_pass_fds(environment), (read_descriptor,))
            with mock.patch("rad_bat.runner.subprocess.run") as run:
                run_command(["project-driver"], env=environment)
            self.assertEqual(run.call_args.kwargs["pass_fds"], (read_descriptor,))
        finally:
            os.close(read_descriptor)
            os.close(write_descriptor)

    def test_ignores_invalid_pmi_descriptor(self):
        self.assertEqual(scheduler_pass_fds({"PMI_FD": "not-a-number"}), ())

    def test_pmi_descriptor_survives_two_python_subprocesses(self):
        read_descriptor, write_descriptor = os.pipe()
        environment = os.environ.copy()
        environment["PMI_FD"] = str(read_descriptor)
        inner = "import os; os.fstat(int(os.environ['PMI_FD']))"
        outer = (
            "import subprocess, sys; "
            "from rad_bat.runner import scheduler_pass_fds; "
            "subprocess.run([sys.executable, '-c', {!r}], check=True, "
            "pass_fds=scheduler_pass_fds())"
        ).format(inner)
        try:
            run_command([sys.executable, "-c", outer], env=environment)
        finally:
            os.close(read_descriptor)
            os.close(write_descriptor)


class LogTests(unittest.TestCase):
    def test_section_context_is_inherited_and_nested(self):
        environment = {key: value for key, value in os.environ.items() if key not in {
            logs.START_ENV, logs.DEPTH_ENV
        }}
        output = io.StringIO()
        with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
            "rad_bat.logs.time.time", side_effect=[100, 101, 102, 103, 104, 105]
        ), redirect_stdout(output):
            parent = logs.SectionManager()
            with parent.section("parent", "Parent"):
                self.assertEqual(os.environ[logs.START_ENV], "100")
                self.assertEqual(os.environ[logs.DEPTH_ENV], "1")
                child = logs.SectionManager()
                self.assertEqual(child.start, 100)
                self.assertEqual(child.base_depth, 1)
                with child.section("child", "Child"):
                    self.assertEqual(os.environ[logs.DEPTH_ENV], "2")
                self.assertEqual(os.environ[logs.DEPTH_ENV], "1")
            self.assertNotIn(logs.DEPTH_ENV, os.environ)

        text = output.getvalue()
        self.assertIn("~ Parent", text)
        self.assertIn("  ~ Child", text)

    def test_command_uses_shell_safe_quoting(self):
        output = io.StringIO()
        with redirect_stdout(output):
            logs.command(["tool", "argument with spaces"])
        self.assertEqual(output.getvalue(), "+ tool 'argument with spaces'\n")


class WorkflowTests(unittest.TestCase):
    def test_rad_bat_stack_maps_to_radiuss_spack_stack(self):
        environment = {
            "RAD_BAT_STACK": "rad-bat-stack",
            "RADIUSS_SPACK_STACK": "native-stack",
            "SPACK_DISABLE_LOCAL_CONFIG": "1",
        }

        mapped = _spack_process_environment(environment)

        self.assertEqual(mapped["RAD_BAT_STACK"], "rad-bat-stack")
        self.assertEqual(mapped["RADIUSS_SPACK_STACK"], "rad-bat-stack")
        self.assertNotIn("SPACK_DISABLE_LOCAL_CONFIG", mapped)
        self.assertEqual(environment["RADIUSS_SPACK_STACK"], "native-stack")

    def test_radiuss_spack_stack_remains_a_fallback(self):
        mapped = _spack_process_environment(
            {"RADIUSS_SPACK_STACK": "shared-job-stack"}
        )

        self.assertEqual(mapped["RADIUSS_SPACK_STACK"], "shared-job-stack")

    def test_conditional_spec_fragments_are_independent_and_optional(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root, spec_fragments=[
                {"if_env": "CAMP_REFERENCE", "value": "^camp@git.{CAMP_REFERENCE}=main"},
                {"if_env": "CHAI_REFERENCE", "value": "^chai@git.{CHAI_REFERENCE}=develop"},
            ])
            config = load_project_config(root)
            self.assertEqual(
                _project_spec(
                    config,
                    "+openmp",
                    {"CAMP_REFERENCE": "abc123", "CHAI_REFERENCE": ""},
                ),
                "umpire@develop +openmp ^camp@git.abc123=main",
            )
            self.assertEqual(
                _project_spec(config, "+openmp", {}),
                "umpire@develop +openmp",
            )

    def test_pinned_checkout_preserves_isolation_changes_when_commit_matches(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origin = root / "origin"
            origin.mkdir()
            subprocess.run(["git", "init", str(origin)], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(
                ["git", "-C", str(origin), "config", "user.email", "rad-bat@example.invalid"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(origin), "config", "user.name", "rad-bat test"],
                check=True,
            )
            tracked = origin / "include.yaml"
            tracked.write_text("original\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(origin), "add", "include.yaml"], check=True)
            subprocess.run(
                ["git", "-C", str(origin), "commit", "-m", "initial"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            commit = subprocess.check_output(
                ["git", "-C", str(origin), "rev-parse", "HEAD"], universal_newlines=True
            ).strip()
            checkout = root / "checkout"
            _git_checkout(str(origin), commit, checkout)
            (checkout / "include.yaml").write_text("isolated\n", encoding="utf-8")
            _git_checkout(str(origin), commit, checkout)
            self.assertEqual(
                (checkout / "include.yaml").read_text(encoding="utf-8"), "isolated\n"
            )

    def test_reset_environment_ignores_concretization_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            template = root / "template"
            (template / ".spack-env").mkdir(parents=True)
            (template / "spack.yaml").write_text("spack: {}\n", encoding="utf-8")
            (template / "packages.yaml").write_text("packages: {}\n", encoding="utf-8")
            (template / "spack.lock").write_text("{}\n", encoding="utf-8")
            destination = root / "environment"
            _reset_environment(template / "spack.yaml", destination)
            self.assertTrue((destination / "spack.yaml").is_file())
            self.assertTrue((destination / "packages.yaml").is_file())
            self.assertFalse((destination / "spack.lock").exists())
            self.assertFalse((destination / ".spack-env").exists())

    def test_reset_environment_copies_stack_layout_and_dereferences_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shared = root / "shared"
            shared.mkdir()
            (shared / "spack.yaml").write_text("spack:\n  include: []\n", encoding="utf-8")
            template = root / "platform"
            (template / "dane" / "stacks").mkdir(parents=True)
            (template / "spack.yaml").symlink_to(shared / "spack.yaml")
            (template / "dane" / "machine.yaml").write_text(
                "packages: {}\n", encoding="utf-8"
            )
            (template / "dane" / "stacks" / "gcc.yaml").write_text(
                "packages: {}\n", encoding="utf-8"
            )

            destination = root / "environment"
            _reset_environment(template / "spack.yaml", destination)

            self.assertTrue((destination / "spack.yaml").is_file())
            self.assertFalse((destination / "spack.yaml").is_symlink())
            self.assertTrue((destination / "dane" / "machine.yaml").is_file())
            self.assertTrue(
                (destination / "dane" / "stacks" / "gcc.yaml").is_file()
            )

    def test_machine_environment_preserves_configured_symlink_entry_point(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            shared = root / "shared"
            shared.mkdir()
            (shared / "spack.yaml").write_text("spack: {}\n", encoding="utf-8")
            platform = root / "machine" / "test-system"
            platform.mkdir(parents=True)
            (platform / "spack.yaml").symlink_to(shared / "spack.yaml")

            config = load_project_config(root)
            with mock.patch.dict(os.environ, {"SYS_TYPE": "test-system"}):
                entry_point = _render_machine_environment(config)

            self.assertEqual(
                entry_point,
                config.root / "machine" / "test-system" / "spack.yaml",
            )
            self.assertTrue(entry_point.is_symlink())

    def test_host_config_mode_only_runs_project_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            host_config = root / "existing.cmake"
            host_config.touch()
            with mock.patch("rad_bat.workflows.run_command") as command:
                self.assertEqual(cli.main([
                    "host-config", "--source", str(root),
                    "--host-config", str(host_config),
                    "--work-dir", "work with spaces", "--jobs", "3",
                ]), 0)
            command.assert_called_once()
            self.assertEqual(command.call_args.args[0][0], "project-driver")
            self.assertIn(str(host_config.resolve()), command.call_args.args[0])
            self.assertIn(str((root / "work with spaces").resolve()), command.call_args.args[0])
            self.assertTrue((root / "work with spaces").is_dir())

    def test_host_config_provenance_is_readable_and_machine_parseable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            config = load_project_config(root)
            host_config = root / "generated.cmake"
            host_config.write_text("# generated\n", encoding="utf-8")
            provenance = collect_provenance(
                config,
                "umpire@develop +tools",
                root / "install",
                {
                    "SYS_TYPE": "test-system",
                    "RAD_BAT_STACK": "gcc",
                    "CI_PIPELINE_URL": "https://ci.invalid/pipelines/42",
                },
            )

            write_provenance(host_config, provenance)

            text = host_config.read_text(encoding="utf-8")
            self.assertIn(
                '# rad-bat provenance project_spec: "umpire@develop +tools"',
                text,
            )
            self.assertIn('# rad-bat provenance stack: "gcc"', text)
            self.assertIn(
                '# rad-bat provenance spack_commit: "{}"'.format(SPACK_COMMIT),
                text,
            )
            self.assertEqual(read_provenance(host_config), provenance)

    def test_provenance_policy_can_warn_or_error_without_running_spack(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            config = load_project_config(root)
            host_config = root / "generated.cmake"
            host_config.write_text("# generated\n", encoding="utf-8")
            recorded = collect_provenance(
                config,
                "umpire@develop +tools",
                environment={"SYS_TYPE": "test-system", "RAD_BAT_STACK": "gcc"},
            )
            write_provenance(host_config, recorded)
            current = dict(recorded)
            current["project_spec"] = "umpire@develop +mpi"

            output = io.StringIO()
            with redirect_stdout(output):
                check_provenance(host_config, current, "warn")
            self.assertIn("project_spec differs", output.getvalue())
            with self.assertRaisesRegex(RadBatError, "provenance differs"):
                check_provenance(host_config, current, "error")

    def test_spack_mode_prepares_dependencies_and_retains_host_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            (root / "machine" / "test-system").mkdir(parents=True)
            (root / "machine" / "test-system" / "spack.yaml").write_text(
                "spack:\n  view: false\n", encoding="utf-8"
            )
            (root / "local-repo").mkdir()
            (root / "local-repo" / "repo.yaml").write_text(
                "repo:\n  namespace: test\n", encoding="utf-8"
            )
            config = load_project_config(root)
            commands = []

            def fake_checkout(url, commit, destination):
                del url, commit
                (destination / ".git").mkdir(parents=True)
                (destination / "bin").mkdir()
                (destination / "bin" / "spack").touch()

            def fake_command(command, cwd=None, env=None):
                del env
                commands.append(command)
                if "isolate" in command:
                    checkout = Path(command[0]).parents[1]
                    (checkout / "etc" / "spack" / "isolate").mkdir(parents=True)
                if "install" in command:
                    (Path(cwd) / "umpire-test.cmake").write_text(
                        "# generated\n", encoding="utf-8"
                    )

            destination = root / "destination"
            install_tree = root / "persistent-install"
            output_dir = root / "artifacts"
            with mock.patch.dict(os.environ, {"SYS_TYPE": "test-system"}, clear=False), mock.patch(
                "rad_bat.workflows._git_checkout", side_effect=fake_checkout
            ), mock.patch("rad_bat.workflows.run_command", side_effect=fake_command):
                run_spack(
                    config,
                    "+tools",
                    str(destination),
                    None,
                    str(install_tree),
                    str(output_dir),
                    [],
                    "oci://registry.invalid/project",
                    "CI_REGISTRY_USER",
                    "CI_JOB_TOKEN",
                    False,
                    "job.cmake",
                    4,
                    None,
                )

            retained = output_dir / "job.cmake"
            self.assertTrue(retained.is_file())
            retained_provenance = read_provenance(retained)
            self.assertEqual(
                retained_provenance["project_spec"], "umpire@develop +tools"
            )
            self.assertEqual(
                retained_provenance["install_tree"], str(install_tree.resolve())
            )
            flattened = [argument for command in commands for argument in command]
            self.assertIn("concretize", flattened)
            self.assertIn("initconfig", flattened)
            self.assertIn(
                "config:install_tree:root:{}".format(install_tree.resolve()), flattened
            )
            add_command = next(
                command for command in commands
                if len(command) == 5 and command[-2] == "add"
            )
            self.assertIn("umpire@develop +tools", add_command)
            mirror_command = next(command for command in commands if "mirror" in command)
            self.assertIn("--oci-username-variable", mirror_command)
            self.assertIn("CI_REGISTRY_USER", mirror_command)
            self.assertIn("--oci-password-variable", mirror_command)
            self.assertIn("CI_JOB_TOKEN", mirror_command)
            repo_command = next(command for command in commands if "repo" in command)
            self.assertEqual(
                repo_command[1:3],
                ["-e", str(destination.resolve() / ".rad-bat" / "spack-env")],
            )
            self.assertEqual(repo_command[3:5], ["repo", "add"])
            self.assertIn("oci://registry.invalid/project", mirror_command)
            self.assertEqual(commands[-1][0], "project-driver")
            self.assertIn(str(destination.resolve()), commands[-1])

    def test_buildcache_push_requires_a_buildcache(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            config = load_project_config(root)
            with self.assertRaisesRegex(RadBatError, "requires --buildcache"):
                # Validate this before any external work by using a deliberately
                # missing destination setup.
                run_spack(
                    config,
                    "umpire@develop",
                    str(root / "destination"),
                    None,
                    None,
                    None,
                    [],
                    None,
                    None,
                    None,
                    True,
                    None,
                    1,
                    None,
                )


class EnvironmentTests(unittest.TestCase):
    def _run_with_mocked_workflows(self, environment):
        output = io.StringIO()
        with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
            "rad_bat.cli.run_host_config"
        ) as host_config, mock.patch(
            "rad_bat.cli.run_spack"
        ) as spack, redirect_stdout(output):
            status = cli.main([])
        return status, output.getvalue(), host_config, spack

    def test_infers_spack_from_spec_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RADIUSS_SPACK_SPEC": "+tools",
                "RAD_BAT_WORK_DIR": str(root / "work"),
                "RAD_BAT_INSTALL_TREE": str(root / "install"),
            }
            status, output, host_config, spack = self._run_with_mocked_workflows(
                environment
            )
            self.assertEqual(status, 0)
            self.assertIn(
                "RAD_BAT_MODE unset, HOST_CONFIG unset, SPEC set => Spack mode selected",
                output,
            )
            host_config.assert_not_called()
            spack.assert_called_once()

    def test_rad_bat_spec_takes_precedence_over_radiuss_spack_spec(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_SPEC": "+tools",
                "RADIUSS_SPACK_SPEC": "+examples",
                "RAD_BAT_WORK_DIR": str(root / "work"),
                "RAD_BAT_INSTALL_TREE": str(root / "install"),
            }
            status, _, host_config, spack = self._run_with_mocked_workflows(
                environment
            )
            self.assertEqual(status, 0)
            host_config.assert_not_called()
            self.assertEqual(spack.call_args.args[1], "+tools")

    def test_infers_host_config_from_host_config_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_HOST_CONFIG_DIR": "host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "job.cmake",
            }
            status, output, host_config, spack = self._run_with_mocked_workflows(
                environment
            )
            self.assertEqual(status, 0)
            self.assertIn(
                "RAD_BAT_MODE unset, HOST_CONFIG set, SPEC unset "
                "=> Host-config mode selected",
                output,
            )
            host_config.assert_called_once()
            spack.assert_not_called()

    def test_infers_host_config_when_both_inputs_are_set(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_SOURCE_DIR": str(root),
                "RADIUSS_SPACK_SPEC": "+tools",
                "RAD_BAT_HOST_CONFIG_DIR": "host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "job.cmake",
            }
            status, output, host_config, spack = self._run_with_mocked_workflows(
                environment
            )
            self.assertEqual(status, 0)
            self.assertIn(
                "RAD_BAT_MODE unset, HOST_CONFIG set, SPEC set "
                "=> Host-config mode selected",
                output,
            )
            host_config.assert_called_once()
            spack.assert_not_called()

    def test_explicit_mode_overrides_inference(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "spack",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RADIUSS_SPACK_SPEC": "+tools",
                "RAD_BAT_HOST_CONFIG_DIR": "host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "job.cmake",
                "RAD_BAT_WORK_DIR": str(root / "work"),
                "RAD_BAT_INSTALL_TREE": str(root / "install"),
            }
            status, output, host_config, spack = self._run_with_mocked_workflows(
                environment
            )
            self.assertEqual(status, 0)
            self.assertIn(
                "RAD_BAT_MODE set to spack, HOST_CONFIG set, SPEC set "
                "=> Spack mode selected",
                output,
            )
            host_config.assert_not_called()
            spack.assert_called_once()

    def test_rejects_environment_without_mode_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            status, output, host_config, spack = self._run_with_mocked_workflows(
                {"RAD_BAT_SOURCE_DIR": str(root)}
            )
            self.assertEqual(status, 2)
            self.assertIn(
                "RAD_BAT_MODE unset, HOST_CONFIG unset, SPEC unset "
                "=> mode selection failed",
                output,
            )
            host_config.assert_not_called()
            spack.assert_not_called()

    def test_bare_command_maps_host_config_name_and_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "host-config",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_HOST_CONFIG_DIR": "maintained-host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "job.cmake",
                "RAD_BAT_WORK_DIR": str(root / "work"),
                "RAD_BAT_JOBS": "2",
            }
            with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
                "rad_bat.cli.run_host_config"
            ) as workflow:
                self.assertEqual(cli.main([]), 0)
            self.assertEqual(
                workflow.call_args.args[1],
                str(Path("maintained-host-configs") / "job.cmake"),
            )
            self.assertEqual(workflow.call_args.args[2], str(root / "work"))
            self.assertEqual(workflow.call_args.args[3], 2)

    def test_bare_command_maps_provenance_policy_and_spec(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_SPEC": "+tools",
                "RAD_BAT_HOST_CONFIG_DIR": "host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "job.cmake",
                "RAD_BAT_PROVENANCE_POLICY": "warn",
            }
            with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
                "rad_bat.cli.run_host_config"
            ) as workflow:
                self.assertEqual(cli.main([]), 0)
            self.assertEqual(workflow.call_args.args[5], "warn")
            self.assertEqual(workflow.call_args.args[6], "+tools")

    def test_missing_host_config_does_not_fall_back_to_spack(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "host-config",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_HOST_CONFIG_DIR": "host-configs",
                "RAD_BAT_HOST_CONFIG_NAME": "missing.cmake",
            }
            with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
                "rad_bat.cli.run_spack"
            ) as spack_workflow:
                self.assertEqual(cli.main([]), 2)
            spack_workflow.assert_not_called()

    def test_ci_spack_requires_persistent_install_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "spack",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_SPEC": "umpire@develop",
                "RAD_BAT_WORK_DIR": str(root / "work"),
            }
            with mock.patch.dict(os.environ, environment, clear=True):
                self.assertEqual(cli.main([]), 2)

    def test_ci_spack_maps_install_tree_and_output_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_config(root)
            environment = {
                "RAD_BAT_MODE": "spack",
                "RAD_BAT_SOURCE_DIR": str(root),
                "RAD_BAT_SPEC": "umpire@develop",
                "RAD_BAT_WORK_DIR": str(root / "work"),
                "RAD_BAT_INSTALL_TREE": str(root / "persistent"),
                "RAD_BAT_OUTPUT_DIR": str(root / "artifacts"),
                "RAD_BAT_BUILDCACHE": "oci://registry.invalid/project",
                "RAD_BAT_BUILDCACHE_USERNAME_VARIABLE": "CI_REGISTRY_USER",
                "RAD_BAT_BUILDCACHE_PASSWORD_VARIABLE": "CI_JOB_TOKEN",
            }
            with mock.patch.dict(os.environ, environment, clear=True), mock.patch(
                "rad_bat.cli.run_spack"
            ) as workflow:
                self.assertEqual(cli.main([]), 0)
            self.assertEqual(workflow.call_args.args[4], str(root / "persistent"))
            self.assertEqual(workflow.call_args.args[2], str(root / "work"))
            self.assertEqual(workflow.call_args.args[5], str(root / "artifacts"))
            self.assertEqual(workflow.call_args.args[7], "oci://registry.invalid/project")
            self.assertEqual(workflow.call_args.args[8], "CI_REGISTRY_USER")
            self.assertEqual(workflow.call_args.args[9], "CI_JOB_TOKEN")


if __name__ == "__main__":
    unittest.main()
