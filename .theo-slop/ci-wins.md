# CI execution time

One opportunity in the sole workflow, .github/workflows/ci.yml lines 23-29. The job installs locked dependencies on every fresh runner without an explicit Poetry environment cache.

On this VM with CPython 3.12.14 and Poetry 2.5.3, set POETRY_CACHE_DIR to an empty temporary directory, unset VIRTUAL_ENV and time three consecutive runs of `poetry install --no-interaction --no-ansi` from the checkout. Bash real times were 5.107 s cold, 0.683 s warm and 0.625 s warm. Both warm installs reported no dependency changes.

The mean warm time of 0.654 s saves **4.453 execution seconds per hit** before cache transfer. This measures the install step only. The workflow uses Python 3.14. Hosted runner savings depend on network and cache overhead. Verify restore and save costs against that budget before adopting.

Install Poetry before the setup-python cache lookup so it can discover the virtualenv. Use setup-python's Poetry cache keyed by poetry.lock and interpreter, retaining the install step to reconcile changes. Confirm the Poetry command uses the selected Python.

Concurrency with cancellation already exists (11-13), the job timeout is 15 minutes (18), no --max-jobs 1 occurs, and the package builds once (32-33). No queue time counted. No action reference changes or lock update needed for this audit.
