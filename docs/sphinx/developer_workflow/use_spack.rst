.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

.. _use_spack-label:
.. _use-spack-to-install-dependencies-and-configure-the-project-build:

.. _why-spack:
.. _end-product:

Prepare dependencies
====================

To reproduce a complete CI build and test run, use the
:ref:`reproducer printed in the CI job log <consumer-ci-reproducer>`.

RAJA records its Spack and ``spack-packages`` revisions in
``.uberenv_config.json``, and its Uberenv and RADIUSS Spack Configs revisions
as Git submodules. Start with these recorded versions. For a CPU build on Dane,
run these commands from the RAJA repository root in a compute allocation:

.. code-block:: bash

   git submodule update --init --recursive
   export SPACK_DISABLE_LOCAL_CONFIG=1
   export RADIUSS_SPACK_STACK=gcc-13.3.1-mvapich2-2.3.7.gcc_13
   python3 scripts/uberenv/uberenv.py --spec="" --prefix="${PWD}/uberenv_libs"

``SPACK_DISABLE_LOCAL_CONFIG`` excludes personal ``~/.spack`` and system
``/etc/spack`` settings. Site configuration and the selected environment,
including its stack, remain active.

``--spec`` takes a Spack spec **without the project name**. An empty spec
retains package defaults while the stack selects compilers and MPI. Pass the
empty string explicitly; omitting ``--spec`` makes Uberenv add a default
compiler constraint.

To prepare only a CI job's dependencies with Uberenv, copy
``RADIUSS_SPACK_STACK`` and ``SPEC`` from its reproducer and pass ``SPEC`` to
``--spec``. Shared Dane selections are also available in the RADIUSS Spack
Configs submodule:

.. code-block:: bash

   git -C scripts/radiuss-spack-configs grep -E 'RADIUSS_SPACK_STACK|SPEC' -- gitlab/radiuss-jobs/dane.yml

Replace ``PROJECT_DANE_VARIANTS`` and ``PROJECT_DANE_DEPS`` with their values
from the project's CI settings before using a shared spec. Use specs intended
for your machine.

Uberenv configures Spack, which concretizes the spec, installs dependencies,
and runs the project recipe through ``initconfig``. Use the generated
``.cmake`` file shown in the output to :doc:`build and test <build_and_test>`.

.. note::

   RAJAPerf gets Uberenv and RADIUSS Spack Configs through its ``tpl/RAJA``
   submodule. RAJAPerf's build/test script calls the nested Uberenv checkout
   with RAJAPerf's own ``.uberenv_config.json``.

.. _uberenv-guide:
.. _main-steps:

Integrating the same workflow in a project
------------------------------------------

Add Uberenv at ``scripts/uberenv`` and RADIUSS Spack Configs at
``scripts/radiuss-spack-configs`` as submodules. Select compatible revisions
following :doc:`../maintainer_guide/baselines` and commit the submodule references.
In this JSON **template**, replace both placeholders with tested commit hashes
and set your project's Spack package name:

.. code-block:: json

   {
     "package_name": "raja",
     "package_version": "develop",
     "package_final_phase": "initconfig",
     "package_source_dir": "../..",
     "spack_url": "https://github.com/spack/spack.git",
     "spack_commit": "<validated-spack-commit>",
     "spack_packages_url": "https://github.com/spack/spack-packages.git",
     "spack_packages_commit": "<validated-spack-packages-commit>",
     "spack_configs_path": "scripts/radiuss-spack-configs",
     "spack_setup_clingo": false
   }

In this layout ``package_source_dir`` is relative to the Uberenv script
location, so ``../..`` selects the project source directory.
``spack_configs_path`` and ``spack_packages_path`` are relative to the directory
containing ``.uberenv_config.json``. ``package_version`` determines which recipe
conditions apply to the source without changing your Git checkout.

The example uses upstream recipes. To test a project-local recipe, add
``spack_packages_path``; see :ref:`local-recipe-overrides`.
For all Uberenv options, consult the `Uberenv guide
<https://uberenv.readthedocs.io/en/latest/>`_.

.. _get-the-shared-spack-configuration:

Shared machine configuration
----------------------------

``spack_configs_path`` tells Uberenv where to find RADIUSS Spack Configs:
``scripts/radiuss-spack-configs`` in this example. Within that directory,
Uberenv selects configuration files for the platform and machine, using LC's
``SYS_TYPE`` as part of its detection. Check the paths printed by Uberenv.

On TOSS/Cray, select a complete stack available on the machine before running
Uberenv. For a ROCm build on Corona:

.. code-block:: bash

   export RADIUSS_SPACK_STACK=rocm-6.4.3-gcc-13.3.1-mvapich2-2.3.7.gcc_13

Keep project features and dependency constraints in ``SPEC``. Enable ``+rocm``
or ``+cuda`` only when the package supports them, and select a corresponding
GPU stack. Shared CI jobs set ``RADIUSS_SPACK_STACK``; custom jobs must set it
explicitly. Other platforms retain their existing compiler configuration.

The supplied TOSS/Cray environments require ``LCSCHEDCLUSTER`` to name Corona,
Dane or Matrix on TOSS, or Tioga or Tuolumne on Cray. Each platform has one
``spack.yaml``; the variable selects the machine settings and stack directory.
An unset or unsupported machine fails while loading the environment.
A selected stack is required for stable, compiler-coherent concretization.
RSC CI and maintained project jobs select one, but the Spack configuration does
not itself require this selection. On supported machines, leaving
``RADIUSS_SPACK_STACK`` unset loads generic settings and machine targets;
Spack can discover compilers on ``PATH``, without enforcing stack coherence.
Ask an RSC maintainer to
:ref:`add a validated machine stack <edit-build-stack>`, or pass a custom
environment that includes the platform ``packages.yaml``, your machine's
settings and, optionally, an RSC stack compatible with its installations:

.. code-block:: bash

   python3 scripts/uberenv/uberenv.py \
     --spack-env-file=/path/to/custom-spack.yaml \
     --spec="" --prefix="${PWD}/uberenv_libs"

To add or update a stack, follow
:doc:`stack configuration and maintenance <../maintainer_guide/index>`.
To identify the file responsible for a setting, consult
:doc:`configuration file responsibilities <../reference/index>`.

.. _generate-config-file:

.. _setup-your-spack-package-to-generate-a-configuration-file:
.. _cmake-projects-spack-cachedcmakepackage:
.. _non-cmake-projects-custom-implementation:

Generate a host configuration from a recipe
-------------------------------------------

The upstream recipe should inherit from ``CachedCMakePackage`` and generate
compiler paths, dependency paths, build flags, and project options in its
``initconfig`` phase. Setting ``package_final_phase`` to ``initconfig`` stops
before the project build, leaving that build under the developer's control.
See `Spack's CachedCMakePackage documentation
<https://spack.readthedocs.io/en/latest/build_systems/cachedcmakepackage.html>`_.

For a non-CMake project, an equivalent generated configuration and build driver
need a project-specific implementation. The workflow here assumes CMake.
