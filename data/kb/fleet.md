# Fleet: drones and fiber spools

What a drone model and a fiber spool can do. Single drones (D-3) and the spools on hand are in the store (`fleet`, `spools`). No real numbers were available, so every value here is our assumption (`source = "assumed"`).

## Grid and distance {#grid}

Places are points on a local grid in kilometres, with the command post at (0, 0). The distance of a flight is the straight line from the post to the destination. Real terrain and the route of the fiber are covered by the slack factor of the spool.

```toml
[params]
post_x_km = { value = 0, unit = "km" }
post_y_km = { value = 0, unit = "km" }
distance  = { value = "straight_line" }
```

## Drone types {#drone-types}

A fiber-optic FPV drone is steered through a thin optical fiber that unwinds from a spool it carries, so radio jamming cannot stop it. Its payload covers the cargo and the spool together. The battery check: the flight distance, counted twice for a round trip, must fit the range minus the reserve kept unused. Range does not depend on the load in this model. The drone flies back after the drop and is free again after a delivered flight.

```toml
[[drone_types]]
type_id = "fpv-fiber-10"
name = "Fiber FPV, 10 km class"
payload_kg = 3.0
range_km = 24
battery_reserve = 0.2
round_trip = true
speed_kmh = 60
```

## Spool types {#spool-types}

A spool holds a fixed length of fiber. The fiber check: the straight-line distance times the slack factor must fit the spool length, because the fiber never lies in a straight line. A longer spool reaches further but weighs more and leaves less payload for cargo, so the planner takes the shortest spool that reaches. The fiber is laid out behind the drone and cut, so a spool is used up on every flight, also when the drone comes back.

```toml
[[spool_types]]
type_id = "spool-5km"
length_km = 5
weight_kg = 0.5
slack_factor = 1.2
spent = true

[[spool_types]]
type_id = "spool-10km"
length_km = 10
weight_kg = 0.9
slack_factor = 1.2
spent = true
```
