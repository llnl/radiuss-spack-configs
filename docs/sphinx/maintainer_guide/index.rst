.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

.. _developer-guide:

Maintain platforms and shared specifications
============================================

For dependency preparation, local builds and project CI, follow the
:doc:`project development workflow <../developer_workflow/index>`.

Platform configuration
----------------------

**Choose one complete stack for each build, select package features in the root
spec, and audit the concrete dependency tree.** Stack requirements select C,
C++, Fortran and MPI providers throughout dependencies and build tools, even
when the root does not use those languages or MPI. Platform settings supply
generic externals; machines supply conditional GPU targets, and machines or
stacks supply CPU targets.

.. list-table:: Essential actions on TOSS/Cray
   :header-rows: 1
   :widths: 25 45 30

   * - Action
     - Setting or command
     - When
   * - Select a project build stack
     - ``RADIUSS_SPACK_STACK=<name>``
     - Before rad-bat creates the environment
   * - Select features to test
     - Root spec: ``+mpi``, ``+rocm`` or ``+cuda`` as appropriate
     - In project jobs or RSC root definitions
   * - Check the dependency tree
     - ``spack python utilities/check-stack-coherence.py``
     - After fresh concretization, with the environment active

RADIUSS Spack Configs CI (RSC CI) selects a stack per group and runs the audit
before pipeline generation. Its roots concretize independently. Project CI
selects one stack for its environment and does not run this audit automatically.

.. contents:: Find a maintenance task
   :local:
   :depth: 1

.. _select-build-stack:

Select a stack for project CI
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On Dane, for example, set the stack before rad-bat creates the environment:

.. code-block:: bash

   export RADIUSS_SPACK_STACK=gcc-13.3.1-mvapich2-2.3.7.gcc_13

The platform manifest loads the machine's ``stacks/<name>.yaml`` into the
generated environment. Stack requirements select providers; machine settings
supply conditional GPU targets, and the root spec enables the features.

The configured TOSS 4 machines are Corona, Dane and Matrix on
``toss_4_x86_64_ib``, and Tioga and Tuolumne on ``toss_4_x86_64_ib_cray``.
Choose a file from the machine's ``stacks/`` directory. With
``LCSCHEDCLUSTER`` unset or naming an unsupported machine, the platform
manifest fails while loading the required machine configuration. A missing
stack also fails when selected. Without a selected stack, a supported machine
loads generic settings and targets; Spack may discover compilers on ``PATH``.
This mode does not enforce stack coherence.

A selected stack is required for stable, compiler-coherent concretization.
RSC CI and maintained TOSS/Cray project jobs select one; the Spack configuration
does not itself reject an absent selection.

For another LC machine, :ref:`add a validated machine stack <edit-build-stack>`
or select a custom environment with ``spack.environment`` in the project's
``.rad-bat.json``. A custom environment may include the platform
``packages.yaml`` and its own machine configuration, with an RSC stack whose
installations match the machine.
Compiler and MPI installations, runtime settings and GPU targets must match
that machine.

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

Keeping these settings in one file makes each stack independently selectable.
Compiler definitions can repeat: the same Clang version may pair with different
GCC versions in different stacks.

Use a shared stack file and machine symlinks when the definitions are identical;
keep a machine-owned file when its installation paths, providers or CPU target
differ.
Put conditional GPU targets and CPU targets common to all stacks in
``<platform>/<machine>/machine.yaml``.

Dane's stack files contain the compiler definitions and require a CPU target:
``cascadelake`` for GCC 10, ``sapphirerapids`` for the other stacks.
Use a simple ``target=...`` requirement: Spack 1.2.2 does not use conditional
target requirements to complete external specs
(`Spack issue #53453 <https://github.com/spack/spack/issues/53453>`_).
Follow the :ref:`stack naming convention <build-stack-names>` when adding a combination.

.. _edit-platform-settings:

Choose the file for shared settings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Edit the narrowest configuration that applies to the change:

.. list-table:: Platform configuration map
   :header-rows: 1
   :widths: 40 60

   * - File
     - Purpose
   * - Root ``spack.yaml``
     - Shared include template for the platform entry points
   * - Root ``config.yaml``
     - Common storage, cache, concretizer and view settings
   * - ``<platform>/packages.yaml``
     - Generic externals, installed CUDA catalog, broad CPU defaults and provider preferences
   * - ``<platform>/<machine>/machine.yaml``
     - Targets common to the machine's stacks and installation differences from the platform catalog
   * - ``stacks/<name>.yaml``
     - One compiler/MPI/toolkit combination and any stack-specific CPU target

Includes apply in this order of precedence: stack, machine, platform.
The platform catalog uses ``packages::`` to discard lower-priority package
configuration. Machine settings use ``packages:`` to extend that catalog.
For a machine-only installation difference, override only the relevant entry
or list; for example, ``externals::`` replaces an inherited external list.
See :doc:`../reference/index` for the full precedence reference.

Each TOSS/Cray platform has one ``spack.yaml`` entry linked to the root template.
``LCSCHEDCLUSTER`` selects the machine configuration and stack directory.
Local ``config.yaml`` links provide the common settings; a machine's
``platform.yaml`` exposes its platform catalog to RSC CI. These local includes
let Spack copy the settings when creating an environment elsewhere. Relative
paths resolve from the platform entry-point directory.

The ``darwin`` configuration is a local development starting point outside LC
validation. Adapt its external paths and versions to the local installation.

.. _connect-build-stack:

Connect the stack to CI
~~~~~~~~~~~~~~~~~~~~~~~

In ``.gitlab/spack/envs/shared-ci/spack.yaml``, add the stack group under
``specs``:

.. code-block:: yaml

   - group: gcc-13.3.1-mvapich2-2.3.7.gcc_13
     specs: [$dane]
     override:
       include:
       - path: $env/$LCSCHEDCLUSTER/stacks/gcc-13.3.1-mvapich2-2.3.7.gcc_13.yaml
         when: env.get("LCSCHEDCLUSTER", "") == "dane"

Use the existing ``dane`` definition to keep the group's roots inactive on
other machines. Each root concretizes independently within its selected stack;
roots may choose different dependency versions.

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

The :ref:`stack coherence audit <stack-coherence-audit>` checks the concrete
selections and fails on mismatches. RSC CI runs it before pipeline generation.

Validate every affected :doc:`environment <../ci_implementation/index>` and
representative consumer builds. Build and runtime tests are needed to establish
binary compatibility, including for externals with unknown compiler provenance.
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

Use the full filename stem for machine symlinks and CI selection, without short
aliases. ``mvapich2-unavailable`` marks a stack without a verified MPI
installation.

Provider selection and externals
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Use requirements on the ``c``, ``cxx``, ``fortran`` and ``mpi`` virtuals in each
stack, and record compiler executables in the stack's externals. The MPI
requirement reaches dependency-only consumers. Shared ``providers: mpi`` lists
are preferences; select MPI through its virtual rather than a blanket dependency
constraint in ``all.require``.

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

Check :ref:`GPU target requirement precedence <stack-gpu-target-precedence>`
when adding package-specific requirements, which can bypass machine targets.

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

* :doc:`../ci_implementation/index`: run validation environments and inspect
  their pipelines.
* :doc:`rad_bat`: understand the native-Spack driver boundary, persistent
  consumer storage, and scheduler descriptor handling.
* :doc:`track_spack_packages`: review upstream recipe updates and validate the
  proposed revision.
* :doc:`baselines`: publish a tested baseline and record its revisions and results.
