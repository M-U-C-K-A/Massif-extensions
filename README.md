# Massif extensions

The community packages of [Massif](https://github.com/M-U-C-K-A/Massif), the
Minecraft map editor: brushes, trees, materials, node graphs, structures and
maps. Massif's **Workshop** (its button at the top right,
beside Versions) lists everything published here and installs it in one click.

**Using packages?** You need nothing from this page: open Massif's
Workshop.

**Making one?** Read on.

## Publish a package in five steps

1. **Fork** this repository and make a folder
   `packages/<your-namespace>/<package-name>/`. Your namespace is yours alone:
   your GitHub login in lowercase is a good one. Add it to `namespaces.json`
   with your login in the same pull request.
2. **Put your files in it** as your package's kind wants them (see
   [Kinds](#kinds)), and a `massif-package.json`:

   ```json
   {
     "$schema": "https://m-u-c-k-a.github.io/Massif-extensions/schema/massif-package.schema.json",
     "format": 1,
     "id": "yournamespace.snowy-peaks",
     "name": "Snowy Peaks",
     "version": "1.0.0",
     "kind": "brush-pack",
     "summary": "Brushes for high snowy ranges: cornices, couloirs, seracs.",
     "authors": [{ "name": "Your name", "github": "yourlogin" }],
     "licence": "CC-BY-4.0",
     "massif": ">=1.4.0",
     "tags": ["snow", "mountains"],
     "icon": "icon.png",
     "previews": ["previews/1.png"]
   }
   ```

   Add a `README.md`: it is your package's page in Massif.
3. **Check it** on your machine (Python 3.9 or later, nothing to install):

   ```bash
   python3 tools/massif_pkg.py check packages/yournamespace/snowy-peaks
   ```

4. **Open a pull request.** The same check runs on it; fix what it says
   until it passes. A maintainer looks at it (at launch, every package is
   looked at before it is merged).
5. **Merged, it is published**: the repository packs it, publishes the zip and
   adds it to the index. Massif users see it within the hour.

To **update** a package, raise its `version` and open a pull request again.
A published version never changes.

## Categories

The Workshop's categories, and what to put in your folder (`kind` in the
manifest):

| Category | `kind` | Put in your folder |
|---|---|---|
| Structures | `structure` | `structures/…`: schematics (`.schem`, `.nbt`, `.litematic`…) |
| Brushes | `brush-pack` | `brushes/*.png` (greyscale, white paints) |
| Trees | `tree-pack` | `pack.massifpack` with object layers of trees (Massif's Packs ▸ Share) |
| Materials | `material-pack` | `pack.massifpack` with terrains, mixes, ground covers |
| Presets | `preset` | `presets/pattern/*.json`: grounds of the Pattern tool (a name, a pattern, terrains and their weights) |
| Node graphs | `graph-template` | `graphs/*.terrain.json`, as the Terrain Generator saves them; composite nodes under `composites/*.json`; SatMap palettes under `palettes/*.json`. A pack brings its landforms as composite nodes of its own, never as presets of Massif's nodes |
| Maps | `map` | `map.massif` |
| Village Packs, Architecture Packs | — | come with Massif 1.5, whose villages define them |
| Shaders, Extensions | — | come with later versions of Massif |

Packs may depend on others (`dependencies`). The full format is in Massif's
[docs/packages.md](https://github.com/M-U-C-K-A/Massif/blob/main/docs/packages.md).
The examples in [`packages/massif/`](packages/massif) are complete packages
to copy from.

## Code, permissions and the Certified mark

Scripts and extensions run in Massif's sandbox: no network, no other
processes, no files but their own and those the user picks. They declare in
`permissions` what else they need (`map.read`, `map.write`, `terrain.nodes`,
`world.tools`, `export.hooks`, `files.pick`, `files.saves`); Massif shows that
list before installing.

Every version of code passes the automated check. A maintainer may also read
it on request: a version so reviewed is marked **Certified** in Massif. An
update loses the mark until it is reviewed again. Packages without code need
no review and carry no mark.

## Repository layout

```
packages/<namespace>/<name>/   one folder per package (its latest version)
schema/                        the manifest's JSON Schema
tools/massif_pkg.py            check, pack, build the index
tools/make_examples.py         the example packages' pictures and structures
namespaces.json                who may publish under each namespace
certified.json                 the versions maintainers reviewed (by sha256)
yanked.json                    versions withdrawn (still installed, no longer offered)
.github/workflows/check.yml    the check of every pull request
.github/workflows/publish.yml  releases and the index, once merged
```

The index Massif reads is `https://m-u-c-k-a.github.io/Massif-extensions/index.json`,
on the `gh-pages` branch, written only by the publish workflow.

## Licence

The tools of this repository are under the MIT licence (`LICENSE`). Each
package is under the licence its manifest names.
