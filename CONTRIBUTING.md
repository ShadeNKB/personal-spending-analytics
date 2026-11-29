# Contributing

This is one person's finished analysis, so the conclusions are mine to change, but corrections are welcome: a query that is wrong, a test that is missing, a sentence that claims more than the data supports.

1. Make the sample data and run the checks (see the [README](README.md#run-it-in-two-minutes)). Python 3.11 or newer, no packages.
2. Put a failing test in `tests/` first when behaviour changes. `python -m unittest discover -s tests -v` must pass.
3. Open a pull request against `main`. CI runs the pipeline on three Python versions.

Never add a data file, an item name or a screenshot of real entries. The tests refuse tracked data files.

Be kind and assume good intent: [code of conduct](CODE_OF_CONDUCT.md).
