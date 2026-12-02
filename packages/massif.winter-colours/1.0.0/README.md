# Winter Colours

Three composite nodes for the Terrain Generator, in the Node Library's
Composites once installed:

- **Snowfield**: green only at the very bottom, snow from a third of the
  height up, pale rock.
- **Frozen Coast**: a grey shore, grey grass, snow above, dark slate cliffs and
  icy peaks.
- **Taiga Night**: dark podzol and spruce green low down, coarse earth, then
  snow; dark tuff for the rock.

Each is a SatMap node set to Custom with its own colour ramps: connect your
relief to Height (and an Erosion node's Flow, Wear and Deposition for colours
that follow its gullies), and its Colour to the Map Output's Albedo. Open it to
see or change its ramps. Its settings: Shift, Rock from, Variation, Seed.

Picking one from the library copies it into your graph, so the graph keeps
working on a computer where the package is not installed.
