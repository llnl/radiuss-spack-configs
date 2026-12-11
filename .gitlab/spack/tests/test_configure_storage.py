"""Exercise CI storage selection without running Spack or LC commands."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "configure-storage.sh"
HARNESS = r"""
set -eo pipefail
mkdir() { printf 'mkdir %s\n' "$*"; }
stat() {
    case "$2" in
        %G) printf 'radiuss\n' ;;
        %A) printf 'drwxrwsr-x\n' ;;
        *) return 1 ;;
    esac
}
chgrp() { printf 'unexpected chgrp\n'; return 1; }
chmod() { printf 'unexpected chmod\n'; return 1; }
spack() { printf 'spack %s\n' "$*"; }
source "$1"
"""


class ConfigureStorageTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="rsc-storage-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.cache_root = self.root / "rsc-ci"
        self.install_root = self.root / "bradiuss-spack-install-dbv9"

    def run_storage(self, *, env_name="shared-ci", machine="tuolumne", target="zen4",
                    cache_target="ref-pr-4411", separate=True, configure=True):
        environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith("SPACK_CI_")
        }
        environment.update(
            MY_ENV_NAME=env_name,
            LCSCHEDCLUSTER=machine,
            SPACK_TARGET=target,
            CACHE_TARGET=cache_target,
            MY_SPACK_DEBUG="",
            SPACK_CI_STORAGE_ROOT=str(self.cache_root),
            SPACK_CI_CONFIGURE_ENV="true" if configure else "false",
        )
        if separate:
            environment["SPACK_CI_INSTALL_STORAGE_ROOT"] = str(self.install_root)
        result = subprocess.run(
            ["bash", "-c", HARNESS, "storage-test", str(SCRIPT)],
            env=environment, capture_output=True, text=True, check=True,
        )
        return result.stdout

    def record_main_database(self, root):
        database = root / "shared-ci/tuolumne/zen4/main/install/.spack-db/index.json"
        database.parent.mkdir(parents=True)
        database.touch()

    def test_dbv9_paths_for_both_environments_and_all_active_machines(self):
        for env_name in ("shared-ci", "cached-cmake"):
            for machine, target in (("corona", "zen"), ("dane", "sapphirerapids"),
                                    ("tioga", "zen3"), ("tuolumne", "zen4")):
                with self.subTest(env=env_name, machine=machine):
                    output = self.run_storage(env_name=env_name, machine=machine, target=target)
                    relative = Path(env_name) / machine / target / "ref-pr-4411"
                    install = self.install_root / relative / "install"
                    buildcache = self.cache_root / relative / "buildcache"
                    self.assertIn(f"config:install_tree:root:{install}\n", output)
                    self.assertIn(f"buildcache-destination file://{buildcache}\n", output)
                    self.assertIn(f"mkdir -p {install}\n", output)

    def test_old_main_database_is_not_added_as_upstream(self):
        self.record_main_database(self.cache_root)
        output = self.run_storage()
        self.assertNotIn("config add upstreams:radiuss-main", output)
        self.assertIn("skipping radiuss-main upstream", output)

    def test_new_main_database_is_added_as_upstream(self):
        self.record_main_database(self.install_root)
        output = self.run_storage()
        install = self.install_root / "shared-ci/tuolumne/zen4/main/install"
        self.assertIn(f"config add upstreams:radiuss-main:install_tree:{install}\n", output)

    def test_default_preserves_existing_storage_layout(self):
        output = self.run_storage(separate=False)
        install = self.cache_root / "shared-ci/tuolumne/zen4/ref-pr-4411/install"
        self.assertIn(f"config:install_tree:root:{install}\n", output)

    def test_main_does_not_add_itself_as_upstream(self):
        self.record_main_database(self.install_root)
        output = self.run_storage(cache_target="main")
        self.assertNotIn("config add upstreams:radiuss-main", output)
        self.assertNotIn("mirror add --type binary --unsigned buildcache-main", output)

    def test_reindex_preserves_buildcache_without_configuring_environment(self):
        output = self.run_storage(configure=False)
        buildcache = self.cache_root / "shared-ci/tuolumne/zen4/ref-pr-4411/buildcache"
        self.assertIn(f"buildcache-destination file://{buildcache}\n", output)
        self.assertNotIn("config add", output)


if __name__ == "__main__":
    unittest.main()
