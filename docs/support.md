# Support and maintenance

laminate is open-source software that you run yourself. There is no service, no service level and no helpdesk.

## Getting help

- **Questions and bugs:** [GitHub issues](https://github.com/datagems-eosc/eosc-croissant-laminate/issues).
  Answers are best effort, usually within two weeks while the DataGEMS project runs.
- **Security problems:** privately, as described in the
  [security policy](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/SECURITY.md)
  (contact: mxydas@athenarc.gr).
- **Maintainer:** Mike Xydas, Athena Research Center
  ([ORCID 0000-0002-8057-7023](https://orcid.org/0000-0002-8057-7023)).

## Releases

- Versions follow [semantic versioning](https://semver.org/); every change to what a profile contains is listed
  under **Output changes** in the [changelog](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/CHANGELOG.md).
- Each release publishes the container images, the TOSCA recipe, an SBOM and a Zenodo archive with a DOI.
- Security fixes ship as new patch releases; only the latest release is supported.
- The EOSC recipe is updated with every release.

## After the DataGEMS project (from January 2028)

The DataGEMS project ends on 31 December 2027. After that:

- the maintainer keeps laminate on a best-effort basis: dependency and security updates, no new features;
- **deprecation rule:** if a critical vulnerability stays unfixed for 90 days, or no release has been made for
  12 months, the recipe is marked **deprecated** in the EOSC catalogues and withdrawn 6 months later. The withdrawal is
  announced in the repository and in the catalogue record;
- whatever happens, released images, source code (also archived at Software Heritage) and Zenodo records stay
  available, and anyone may fork and continue laminate under its MIT licence.
