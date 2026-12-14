# Verification and releases

From a clean checkout with CPython 3.14, run `python scripts/verify.py`.
It runs the static source review, Peaches lint and the full test suite in
both the base and optional Markdown environments. Evok Build produces the
wheel and source archive; fresh installs verify the built and rebuilt wheels
with and without the optional registry dependencies. The exact registry
versions for optional tests match the previous lock.

Hosted verification is manual on GitHub and GitLab. Release publication is
off by default and requires an explicit dispatch on a protected matching tag.
