# Caldera

A volcano whose top fell in: a wide caldera ringed by steep walls, a crater
lake on its floor, and dense ridges cut by fine gullies all around, coloured
dark navy and petrol blue with rust on the slopes that face the sun.

Once installed:

- **The whole graph** is in the Terrain Generator's Library, under *From the
  Workshop*: **Caldera**. It is made for a terrain of 4096 blocks; Apply
  lays it on the map with its lake.
- **Two composite nodes** are in the Node Library's Composites:
  - **Caldera** (Shapes): the relief, with its **Water** (the lake), and its
    Flow, Wear, Deposition, Scree and Rock masks. Settings: **Size**,
    **Depth** (of the floor below the rim), **Lake level** (the water's
    height in blocks; its bed shelves down from the walls), **Erosion** (how
    deep the valleys between the ridges), **Gullies**, **Seed**.
  - **Volcanic Night** (Color): navy and petrol-blue rock, rust orange on
    steep slopes facing **Sun from**, teal in the wet hollows, the lowest
    ground (the lake's bed) turquoise shading to deep teal. Its **Terrain**
    lays basalt, smooth basalt, blackstone, tuff, gravel and coarse dirt.
    Connect a relief to Height (and an Erosion node's masks), its Colour to
    the Map Output's Albedo and its Terrain to the Map Output's Terrain.

Picking a composite copies it into your graph, so the graph keeps working on
a computer where the package is not installed.

## The Render look

Massif's Render keeps no saved looks yet, so set these by hand on the Render
side for the pictures of this page: **Time** about 19:00, the sun turned
(with **North**) to come from the west-north-west, 9° up; **Haze** 3;
**Fog** seen through about 2400 blocks, its **Fog height** some 90 blocks
over the caldera's floor; **Shafts of light** on; **Exposure** 2.2; a lens of
40°. For the hazy aerial view, put the camera high above the rim, two to three
thousand blocks out, looking down at the lake. Volumetric clouds come with
Massif 1.4.1.

Free to use for anything (CC0).
