# Contributing

So you want to contribute to uMap? Great news 🙌

We've put together this document so you have a brief overview of how things work.
You can help on different areas: translation, bug triage, documentation and development.

## Translating

uMap is translated to more than 50 languages! The translation is managed through [Transifex](https://www.transifex.com/openstreetmap/umap/). You will need an account to get started, and then you'll be able to translate easily.

## Bug Triage

You are very welcome to help us triage [uMap issues](https://github.com/umap-project/umap/issues). Don't hesitate to help other users by answering questions, give your point of view in discussions and just report bugs!

## Reporting a bug

If you've encountered a bug, don't hesitate to tell us about it. The best way to do this is by [opening a ticket on the bug tracker](https://github.com/umap-project/umap/issues/new/choose). But please, first, [have a look around](https://github.com/umap-project/umap/issues?q=is%3Aissue+is%3Aopen+sort%3Aupdated-desc) to see if other users already reported something 😅

## Hacking on the code

Following the [installation instructions](install.md) should get you started to hack on the code.

### Installing dev dependencies

To be sure to install all the dev dependencies, and have everything working locally
(commands are run with [just](https://just.systems/), `just` alone lists them).

```bash
just develop
```

Then run the dev server (on `0.0.0.0:8020` by default, with `DEBUG=1` unless
`DEBUG` is set), which also rebuilds the JS on change:

```bash
just runserver
```

#### JavaScript

For JavaScript, here is the tooling we use:

- Format your code with [Biome](https://biomejs.dev/)
- Be sure to configure your editor to insert new lines at the end of files.

### Hack!

You can now do your changes in a specific branch, and when you're ready you can open a pull-request for us to review.

### Running tests

Multiple tests suites are in use in the project. You can run all the tests by using:

```
just test
```

This will run JavaScript and Python unittests + Playwright integration tests.

To run only the Python tests, with any pytest argument:

```
just pytest umap/tests/test_views.py -k share
```

#### Python unit tests

Python unit tests require you to have a PostgreSQL server with either:

1. Super-user access (the `postgres` user) with password
   authentication, as you might have in a Docker container.  This is
   how the GitHub CI tests run.
2. A `test_umap` database already created with PostGIS enabled.

If you are running PostgreSQL on a Debian installation with peer
authentication (meaning, your PostgreSQL username is the same as your
Unix username), you will need to create the test database before
running tests, like this:

```bash
sudo -u postgres createdb test_umap -O $USER
sudo -u postgres psql test_umap -c "CREATE EXTENSION postgis"
```

You will also need to run the tests with `pytest -n 0` to prevent
`pytest` from running multiple processes, each of which requires its
own database.  Alternately, you can manually create a database for
each process as shown above - the databases will be named
`test_umap_gw0` through `test_umap_gw3`.

The Django configuration for testing is **not** in
`umap/settings/local.py` but in `umap/tests/settings.py`.  If you need
to configure a specific remote PostgreSQL server for testing, you can
set `DATABASES` in this file.

Now you can run the unit tests:

```bash
pytest . --ignore umap/tests/integration
```

By default, the tests are run in parallel to reduce the time taken to run them. You can run them in serial mode by using the `-n 0` option.

If you only want to run one test, you can add `-k specific-test-name` to the command line.

All the tests are run when you're creating a pull request, to avoid regressions.

#### Integration tests

```bash
pytest umap/tests/integration
```

The tests are using [Playwright](https://playwright.dev), which spawns a headless browser and runs the tests on it.
If the tests are failing, it might be useful to step through the tests in the browser. This will let you go step by step with a debugger, so you can see what is happening on a real browser.

```bash
PWDEBUG=1 pytest --headed -n1 -k specific-test-name
```

#### JS tests

```bash
just testjs
```

These tests are located in `umap/static/test`, and we are currently using a mocha test runner.

### Merging rules

Pull requests need to be accepted by one maintainer of the project. Please be patient, we try to do our best, but it sometimes takes time.

## Update the translations

Install needed tools:

    apt install gettext transifex-client

Pull the translations from transifex website:

    tx pull -f

Then you will need to update binary files with command:

    just compilemessages

Done. You can now review and commit modified/added files.
