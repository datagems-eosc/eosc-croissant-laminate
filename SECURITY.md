# Security policy

## Reporting a vulnerability

Report vulnerabilities privately, either through GitHub (**Security → Report a vulnerability** on
[datagems-eosc/eosc-croissant-laminate](https://github.com/datagems-eosc/eosc-croissant-laminate/security/advisories/new))
or by e-mail to the security contact, **mxydas@athenarc.gr**. Please don't open a public issue. We aim to
acknowledge reports within 5 working days.

## Supported versions

The latest release receives security fixes. Fixes are published as new releases and container images; deployers are
expected to update.

## What we do

- Every build of the container images is scanned with [Trivy](https://trivy.dev/); builds fail on fixable critical
  vulnerabilities, and the latest code is scanned nightly.
- Dependencies (Python packages, the lockfile, base images, GitHub Actions) are kept current by Renovate: a weekly
  batch, and security updates as soon as they are published.
- Images run as a non-root user and contain no build tools.

## Deploying safely

- The HTTP API has no authentication: keep it on localhost or behind your own authenticating proxy.
- Use a read-only database account for profiling.
- Ray, when used, listens on the network: run it on a trusted network only.

See [Data handling and privacy](docs/data-handling.md).
