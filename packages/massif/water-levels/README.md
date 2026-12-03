# Water Levels

For the **Water Levels** mod by Argent (Arda), made for Conquest Reforged and
ArdaCraft maps: water whose height is kept to an eighth of a block.

Massif keeps the water of streams painted with **Smooth water** to an eighth
of a block. On export this extension writes the block the water's surface
lies in as water and tells the mod how much of it is water, in a
`waterlevels:levels` compound in each chunk that has such water. The mod adds
no block: without it, the world loads with the game's own water, rounded up
to whole blocks.

Switch it off in **Settings ▸ Extensions** to export the game's water alone.

The mod is not published yet: the packing of the levels is read from its
author's description and may change with it (see `main.luau`).
