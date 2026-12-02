.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

.. _developer-guide:

Maintain platforms and shared specifications
============================================

This is the maintainer guide for RADIUSS Spack Configs. Project developers
should start with :doc:`../developer_workflow/index`.

Platform configuration
----------------------

**Choose one complete stack for each build, select package features in the root
spec, and audit the concrete dependency tree.** Stack requirements select C,
C++, Fortran and MPI providers throughout dependencies and build tools, even
when the root does not use those languages or MPI. Shared platform settings
supply generic externals and machine defaults.

.. list-table:: Essential actions on TOSS/Cray
   :header-rows: 1
   :widths: 25 45 30

   * - Action
     - Setting or command
     - When
   * - Select a project build stack
     - ``RADIUSS_SPACK_STACK=<name>``
     - Before Uberenv creates the environment
   * - Select features to test
     - Root spec: ``+mpi``, ``+rocm`` or ``+cuda`` as appropriate
     - In project jobs or RSC root definitions
   * - Check the dependency tree
     - ``spack python utilities/check-stack-coherence.py``
     - After fresh concretization, with the environment active

RSC CI selects a stack per group and runs the audit automatically before
pipeline generation. Its roots concretize independently. Project CI selects
one stack for its environment and does not run this audit automatically.

Read the task sections below when making a change. Naming conventions,
compatibility exceptions and configuration caveats are collected under
:ref:`implementation details <build-stack-details>`.

.. contents:: Find a maintenance task
   :local:
   :depth: 1

.. _select-build-stack:

Select a stack for project CI
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On Dane, for example, set the stack before Uberenv creates the environment:

.. code-block:: bash

   export RADIUSS_SPACK_STACK=gcc-13.3.1-mvapich2-2.3.7.gcc_13

The platform manifest loads the machine's ``stacks/<name>.yaml`` into the
generated environment. It supplies providers and conditional GPU targets;
the root spec enables the corresponding features.

For other machines, choose a file from their ``stacks/`` directory. A missing
name fails while loading the include. With no stack selected, the platform
supplies only its generic settings.

.. _edit-build-stack:

Add or update a stack
~~~~~~~~~~~~~~~~~~~~~

Create or edit ``<platform>/<machine>/stacks/<name>.yaml``. Verify the installed
compiler, MPI and toolkit paths first, then maintain these settings together:

.. list-table:: Contents of one complete stack
   :header-rows: 1
   :widths: 35 65

   * - Setting
     - What to record
   * - ``c``, ``cxx``, ``fortran`` and ``mpi`` requirements
     - Exact providers and versions for all consumers in the dependency tree
   * - Compiler externals
     - Installation prefixes, executable paths and pairing flags in
       ``extra_attributes``
   * - Runtime requirements
     - Runtime versions and compiler bindings compatible with the selected stack
   * - MPI and ROCm externals
     - The installations available to this stack
   * - CUDA override, when used
     - One toolkit external and its exact version requirement
   * - Conditional GPU targets
     - Machine architecture requirements for consumers with ``+rocm`` or ``+cuda``

Keeping these settings in one file makes each stack independently selectable.
Compiler definitions can repeat: the same Clang version may pair with different
GCC versions in different stacks.

Use a shared stack file and machine symlinks when the definitions are identical;
keep a machine-owned file when its paths, targets or providers differ. Follow
the :ref:`stack naming convention <build-stack-names>` when adding a combination.

.. _edit-platform-settings:

Choose the file for shared settings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Edit the narrowest configuration that applies to the change:

.. list-table:: Platform configuration map
   :header-rows: 1
   :widths: 40 60

   * - File
     - Purpose
   * - Platform/machine ``spack.yaml``
     - Environment settings and includes
   * - Platform/machine ``packages.yaml``
     - Generic externals, installed CUDA catalog, CPU targets and shared provider settings
   * - ``config.yaml``
     - Storage and general Spack settings
   * - ``stacks/<name>.yaml``
     - One complete compiler/MPI/GPU combination

Shared platform files serve multiple machines; machine files refine their
settings. Inspect include paths and symlink targets before editing so the
change reaches the intended consumers. See :doc:`../reference/index` for the
full ownership and precedence reference.

The ``darwin`` configuration is a local development starting point outside LC
validation. Adapt its external paths and versions to the local installation.

.. _connect-build-stack:

Connect the stack to CI
~~~~~~~~~~~~~~~~~~~~~~~

For RSC CI, load the stack in its environment group's override:

.. code-block:: yaml

   - group: gcc-13.3.1-mvapich2-2.3.7.gcc_13
     specs: [$dane]
     override:
       include:
       - path: $env/$LCSCHEDCLUSTER/stacks/gcc-13.3.1-mvapich2-2.3.7.gcc_13.yaml
         when: env.get("LCSCHEDCLUSTER", "") == "dane"

The example uses the machine-gated ``dane`` definition in
``.gitlab/spack/envs/shared-ci/spack.yaml``. Each root concretizes independently
within its selected stack; roots may choose different dependency versions.

For shared project jobs, set ``RADIUSS_SPACK_STACK`` in
``gitlab/radiuss-jobs/<machine>.yml``. Review the corresponding feature and
dependency variables and job names, which consuming projects may override.
RSC environment roots and project jobs are maintained separately, so update
both paths when changing test coverage.

Keep ``unify: false`` for the RSC multi-root validation environments, with
``compiler_mixing: false`` and ``reuse: false``. Unification controls shared
dependency choices across roots; stack requirements enforce compiler coherence.

.. _validate-build-stack:

Audit and test the stack
~~~~~~~~~~~~~~~~~~~~~~~~

From the RSC repository root, with the freshly concretized environment active:

.. code-block:: bash

   spack python utilities/check-stack-coherence.py

RSC CI runs this audit automatically after concretization and before pipeline
generation. It checks recorded language/MPI bindings, compiler pairing flags,
runtime pins, CUDA toolkit selection and conditional GPU targets. An empty
concrete environment or a mismatch fails the audit and stops generation.

Validate every affected :doc:`environment <../ci_implementation/index>` and
representative consumer builds. Project CI does not run this audit automatically.
Build and runtime tests are still needed to establish binary compatibility;
externals with absent compiler bindings are reported separately by the audit.
Record the tested revisions and results when :doc:`publishing a baseline <baselines>`.

.. _build-stack-details:

Implementation details and maintenance tips
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. _build-stack-names:

Stack names
^^^^^^^^^^^

Name the complete combination: compiler versions, GCC pairing where needed,
and MPI provider/version, including its compiler-labelled external suffix.
CUDA stacks append ``-cuda-<version>``. For example:

.. code-block:: text

   clang-18.1.8-gcc-13.3.1-mvapich2-2.3.7.gcc_13-cuda-12.6.0

Use the same full name for the file, machine symlinks and CI selection.
``mvapich2-unavailable`` marks a stack without a verified MPI installation.
Full names are the maintained interface; additional short or legacy aliases
would require keeping multiple selectors synchronized.

Provider selection and externals
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Use requirements on the ``c``, ``cxx``, ``fortran`` and ``mpi`` virtuals in each
stack. Compiler definitions belong in stack files rather than a separate legacy
``compilers.yaml``. The MPI requirement reaches dependency-only consumers;
shared ``providers: mpi`` lists are preferences, so blanket ``^mpi-provider``
requirements in ``all.require`` are unnecessary.

Recursive ``%%`` compiler preferences can supersede applicable variant defaults
when generic externals have no matching compiler metadata. Stack-local virtual
requirements preserve those externals while enforcing providers for compiler
consumers.

Corona ROCm and Clang 18 currently accept a prebuilt GCC MPI external without
its solver-visible compiler binding. Keep the installation's provenance in its
prefix and comments, and validate compatibility through builds and runtime tests.
Stacks without a verified MPI installation leave that provider non-buildable
and fail when MPI is requested. Accepting generic externals with unknown
compiler provenance does not establish binary coherence.

GPU toolkits and targets
^^^^^^^^^^^^^^^^^^^^^^^^

The shared CUDA catalog lists installed versions, not every compatible
compiler/toolkit combination. A verified CUDA stack replaces it using ``cuda::``
with one external, an exact version requirement and ``buildable: false``.
CPU stack files contain no CUDA catalog; ROCm stacks expose only their version
and keep absent components non-buildable.

GPU targets use ``all.require`` conditional on ``+rocm`` or ``+cuda``. In Spack
1.2.2, a package-specific ``require`` can replace that fallback. Review such
requirements when editing environments; the DAG audit detects missing or
incorrect machine targets.

Machine conditions
^^^^^^^^^^^^^^^^^^

Spack 1.2.2 has no group-level ``when``. The environment definitions therefore
provide empty root lists outside the intended machines, alongside conditional
stack includes. Disabling only the include would leave roots active without
their intended stack. Check both conditions when adding machine coverage, and
use syntax supported by the tested Spack and recipe revisions.

Repository maintenance
----------------------

The optional ``spack_repo/llnl_radiuss`` repository is for local recipe testing
in RADIUSS Spack Configs. Shared recipes belong upstream in
`spack/spack-packages <https://github.com/spack/spack-packages>`_. For testing
inside a consuming project, use :ref:`local-recipe-overrides`.

* :doc:`../ci_implementation/index` describes validation purposes, manual
  environment selection, and storage lifetimes.
* :doc:`track_spack_packages` describes automated recipe revision proposals.
* :doc:`baselines` describes recording and publishing tested combinations.
