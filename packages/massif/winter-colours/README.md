# Winter Colours

Three composite nodes for the Terrain Generator, in the Node Library's
Composites once installed. Each colours a relief and gives the blocks Apply
lays to match:

- **Snowfield**: snow from a third of the height up over grey scree, green
  only at the very bottom, pale rock. Lays snow, gravel and grass, diorite
  and calcite on the faces.
- **Frozen Coast**: grey-green shores and moors, bare earth, stone, then snow
  from halfway up. Lays grass, coarse dirt, stone and snow.
- **Taiga Night**: dark spruce green low down, brown earth, grey stone, then
  snow on the tops. Lays grass, coarse dirt, stone and snow.

Connect your relief to **Height** (and an Erosion node's Flow, Wear and
Deposition for colours that follow its gullies). Connect its **Colour** to
the Map Output's Albedo, and its **Terrain** to the Map Output's Terrain: Apply
then lays exactly these blocks. Its settings: **Shift** moves the colours and
the blocks together (negative: snow lower), Rock from, Variation, Seed. Open
it to see or change its colour ramps.

Picking one from the library copies it into your graph, so the graph keeps
working on a computer where the package is not installed.

Free to use for anything (CC0).
