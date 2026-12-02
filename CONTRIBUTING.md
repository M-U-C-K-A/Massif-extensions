# Contributing a package

Thank you for making something for Massif. This page is the rules; the
[README](README.md) is the how-to.

## What may be published

- Your own work, or work whose authors agreed and whose licence allows it.
  Say where it comes from in the README when it builds on someone else's
  (a schematic you adapted, a palette after a photograph).
- Content that works in Massif as it is: no placeholders, no empty packs, no
  "test" packages. An early version is fine when what it holds works and
  its README says what is still to come.
- Nothing that harms users or their maps, gathers data about them, or hides
  what it does. Code that tries to leave the sandbox is removed, and its
  namespace with it.
- Nothing hateful, sexual, or made to look like someone else's package.

## Licences

`licence` is an SPDX identifier. The check accepts the Creative Commons
licences (`CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`,
and their NC forms) and the usual open source ones (`MIT`, `Apache-2.0`,
`MPL-2.0`, `BSD-3-Clause`, `GPL-3.0-or-later`…): licences that let others
share the package again. NoDerivatives and "use only" licences are refused. Good choices: `CC-BY-4.0` for builds and pictures, `MIT` for
code, `CC0-1.0` to give it away.

## Namespaces

The first part of an id is a namespace, held by the GitHub accounts
`namespaces.json` lists. Claim one in your first pull request; the check
refuses a package under a namespace you do not hold. `massif` is Massif's
own, and `reserved.json` keeps a few names for known creators and mods: a
maintainer hands one over to its owner.

## Versions

- `version` is semantic: raise the patch for a fix (1.0.1), the minor for
  something added (1.1.0), the major when maps made with the old one would
  come out differently (2.0.0).
- A published version is final. The check refuses a change to a version
  already in the index.
- Packages are not deleted: a version that must go is **yanked** by a
  maintainer (`yanked.json`). Users who have it keep it; no one else is
  offered it.

## Reviews

- Every pull request is read by a maintainer before it is merged, at least
  while the repository is young.
- Code (`script`, `extension`) may ask for a review in its pull request. A
  version reviewed is added to `certified.json` with its sha256 and shows as
  **Certified** in Massif.
- Reports of a broken or harmful package go to the *Report a package* issue
  form. A maintainer may yank a version at once and look after.

## Pull requests

One package, one version per pull request, touching only
`packages/<your-namespace>/` and, the first time, `namespaces.json`. Fill in
the template. The check must pass.
