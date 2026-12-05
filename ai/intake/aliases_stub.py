"""Stand-in for the `item_aliases` table (contracts/data/knowledge-base.md#item_aliases) until the store is wired in (T5).

Lower-case alias → sku. Rows: the contract's example aliases, plus each item's sku and lower-case name, as the loader
adds them.
"""

ALIASES: dict[str, str] = {
    "tourniquet": "tourniquet",
    "tourniquets": "tourniquet",
    "tq": "tourniquet",
    "water": "water_l",
    "litres of water": "water_l",
    "water_l": "water_l",
    "drinking water": "water_l",
    "bandage": "bandage",
    "pressure bandage": "bandage",
    "ammo_556_box": "ammo_556_box",
    "5.56 ammunition, box of 30": "ammo_556_box",
}
