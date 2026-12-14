.. Copyright (c) 2026, Lawrence Livermore National Security, LLC and
.. other RADIUSS Project Developers. See the top-level COPYRIGHT file.
.. SPDX-License-Identifier: (MIT)

Terminology and configuration responsibilities
==============================================

.. _reference-ownership:

References and their owners
---------------------------

.. list-table:: Independently selected inputs
   :header-rows: 1
   :widths: 25 40 35

   * - Input
     - Consumer selection
     - Meaning
   * - Project source
     - Project checkout; ``package_version`` selects applicable recipe conditions
     - Source being built; ``develop`` is not a recipe-repository revision
   * - Recipe repository
     - ``spack_packages_commit`` in ``.uberenv_config.json``
     - Upstream recipes and build systems used by Spack
   * - Spack
     - ``spack_commit`` or ``spack_branch`` in ``.uberenv_config.json``
     - Package manager, including the concretizer and installer
   * - Shared configuration
     - RADIUSS Spack Configs submodule commit; ``spack_configs_path`` locates
       the checkout
     - Machine settings and shared CI specifications
   * - Uberenv
     - Uberenv submodule commit
     - Setup and dependency preparation driver
   * - Shared CI
     - Versioned GitLab component reference in the consumer pipeline
     - CI execution, allocation, and reporting infrastructure
   * - Generated host configuration
     - Explicit ``.cmake`` file passed to ``cmake -C``
     - Output tied to a specification, machine, and dependency installation

The generated host configuration is an initial CMake cache script, not the
build directory's ``CMakeCache.txt``. Keep the compiler and dependency
installations referenced by the host configuration available at the recorded
paths.

File responsibilities
---------------------

.. list-table:: Where changes belong
   :header-rows: 1
   :widths: 48 52

   * - Location
     - Responsibility
   * - ``spack-packages/repos/spack_repo/builtin/packages/<name>/package.py``
     - Upstream versions, variants, dependencies, and build behavior;
       package directory names replace hyphens with underscores
   * - ``spack_repo/llnl_radiuss/repo.yaml`` and adjacent ``packages/``
     - Local recipe testing in RADIUSS Spack Configs
   * - Platform ``spack.yaml``
     - TOSS/Cray entry points linked to the root template;
       ``LCSCHEDCLUSTER`` selects the machine
   * - Platform ``packages.yaml``
     - TOSS/Cray: generic externals, CUDA catalog, broad CPU defaults and provider
       preferences; ``packages::`` isolates this catalog from lower-priority settings.
       Other platforms: compiler configuration.
   * - TOSS/Cray ``<platform>/<machine>/machine.yaml``
     - Machine targets and installation overrides, merged above the platform catalog
   * - TOSS/Cray ``stacks/<name>.yaml``
     - Language/MPI selection, compiler flags, runtimes and stack-specific externals
   * - ``config.yaml`` and ``modules.yaml``
     - Root ``config.yaml``: common TOSS/Cray storage, concretizer and view settings;
       ``modules.yaml``: module generation settings
   * - ``gitlab/radiuss-jobs/<machine>.yml``
     - Shared consumer jobs, ``RADIUSS_SPACK_STACK`` selection and ``SPEC`` variable hooks
   * - ``.gitlab/spack/envs/<environment>/spack.yaml``
     - Repository validation specs and ``spack.repos.builtin.commit`` recipe pin
   * - ``.gitlab/spack/envs/<environment>/pipeline.yml``
     - Spack revision and machine pipeline includes for repository CI

.. _essential-precedence:

Essential precedence rules
--------------------------

* In Uberenv, ``spack_commit`` takes precedence over ``spack_branch``.
  ``spack_packages_commit`` takes precedence over ``spack_packages_branch``,
  which takes precedence over ``spack_packages_tag``. Remove obsolete selectors
  when changing selection strategy. To use a new package version, normally
  update ``spack_packages_commit``; Spack itself may not need an update.
* ``spack_packages_path`` selects optional local recipe directories; it does
  not pin the upstream recipe repository. Each ``packages`` directory needs
  a ``repo.yaml`` in its parent directory. In a list, the rightmost local
  repository has highest priority; local recipes can hide upstream fixes.
* Configuration includes, scopes, and override keys affect the effective Spack
  settings. Inspect ``spack config blame packages`` and
  ``spack config blame repos`` in the generated environment rather than
  inferring the result from one file. See `Spack configuration scopes
  <https://spack.readthedocs.io/en/latest/configuration.html>`_.
* RADIUSS Spack Configs CI selects an environment using GitLab's
  ``MY_ENV_NAME`` variable. The CI Spack checkout uses ``MY_SPACK_COMMIT`` when set,
  otherwise ``MY_SPACK_BRANCH`` (which can name a tag). A project's
  ``.uberenv_config.json`` does not configure these pipelines.
* Consumer CI combines shared jobs with project settings. Inspect the final
  merged GitLab configuration when names collide; see :doc:`../developer_workflow/ci`.

See the `Uberenv guide <https://uberenv.readthedocs.io/en/latest/>`_ for setup
options and their mechanics. For release selection, use
:doc:`../developer_workflow/releases`.

.. _stack-gpu-target-precedence:

GPU target requirements
~~~~~~~~~~~~~~~~~~~~~~~

Machine GPU targets use ``packages:all:require`` conditional on ``+rocm`` or
``+cuda``; they do not enable those features. In Spack 1.2.2, a package-specific
``require`` replaces these fallback requirements. The :ref:`stack coherence
audit <stack-coherence-audit>` detects missing or incorrect machine targets
after concretization.

.. _diagram-conventions:

Diagram symbols and relationships
----------------------------------

.. list-table:: Node shapes
   :header-rows: 1
   :widths: 35 65

   * - Shape
     - Meaning
   * - Folder
     - Git repository or checkout
   * - Note with a folded corner
     - Package recipe
   * - Tab
     - Configuration or input specification
   * - Small rectangle
     - Selected revision or pin
   * - Rounded rectangle
     - Action or command
   * - Parallelogram
     - Generated artifact or storage area

* **Solid arrows:** execution steps or generated outputs.
* **Dashed arrows with open heads:** inputs, dependencies or ownership;
  the edge label gives the relationship.
* **Dotted arrows with V-shaped heads:** adoption of a selected revision.
