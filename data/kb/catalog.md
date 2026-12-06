# Item catalog

Every kind of supply the command post can send. The `sku` is the id that requests, stock and flight cargo use. Aliases are the words a radio message may use for the item; intake matches them (lower case), and the loader also adds each item's `sku` and name. Unit weights are our assumptions (`source = "assumed"`) and decide how much fits on one drone.

## Medical {#medical}

Items that stop bleeding. A tourniquet (a CAT-type strap with a windlass) stops bleeding from a limb; a pressure bandage closes a wound elsewhere. Both are life-saving (`kb/triage.md#urgency-levels`).

```toml
[[items]]
sku = "tourniquet"
name = "Tourniquet"
unit = "pcs"
unit_weight_kg = 0.08
urgency_level = "life_saving"
aliases = ["tourniquets", "tq", "tqs", "cat", "cats"]

[[items]]
sku = "bandage"
name = "Pressure bandage"
unit = "pcs"
unit_weight_kg = 0.1
urgency_level = "life_saving"
aliases = ["bandages", "pressure bandages", "israeli bandage", "israeli bandages", "dressing", "dressings"]
```

## Ammunition {#ammunition}

Rifle ammunition, counted in boxes of 30 rounds (one magazine).

```toml
[[items]]
sku = "ammo_556_box"
name = "5.56 ammunition, box of 30"
unit = "box"
unit_weight_kg = 0.5
urgency_level = "ammunition"
aliases = ["ammo", "ammunition", "5.56", "rounds", "mag", "mags", "magazine", "magazines", "box of ammo", "boxes of ammo"]
```

## Water and food {#water-food}

Drinking water, counted in litres (one litre weighs one kilogram).

```toml
[[items]]
sku = "water_l"
name = "Drinking water"
unit = "l"
unit_weight_kg = 1.0
urgency_level = "water_food"
aliases = ["water", "litres of water", "liters of water", "drinking water"]
```
