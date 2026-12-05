# Triage rules

How urgent a request is. The dispatch agent computes the score in code from the values below and cites the section of every term on the proposal card. The model never sets a number. All points are our own starting guesses (`source = "assumed"`), to be tuned after the first runs.

## Urgency levels {#urgency-levels}

Every item in the catalog belongs to exactly one urgency level, and a request takes the level of its most urgent item that is still needed. Life-saving items come first because a delay can cost a life within minutes: a tourniquet or a pressure bandage stops bleeding, which kills faster than thirst or an empty magazine. Ammunition comes next because a position that cannot defend itself puts everyone in it at risk. Water and food matter within hours, not minutes. Everything else waits for those.

```toml
[[urgency_levels]]
id = "life_saving"
points = 100
description = "stops bleeding, keeps the airway open"

[[urgency_levels]]
id = "ammunition"
points = 60
description = "ammunition and weapons parts"

[[urgency_levels]]
id = "water_food"
points = 30
description = "drinking water and food"

[[urgency_levels]]
id = "other"
points = 10
description = "everything else"
```

## Items waiting for a quantity {#unclear-items}

A request can name an item without saying how many ("some water"). Such an item waits for an answer from the sender and is never loaded on a drone until it has a quantity. It still counts for urgency: the request is scored through the urgency level of every item it names, so "tourniquets, number unknown" still scores as life-saving. This keeps an urgent request near the top of the queue while the operator asks the sender, and lets the clear part of the request fly first.

## Casualties {#casualties}

Each wounded person reported in the request adds points, up to a cap. The cap stops one large group from blocking every other request; beyond it, more wounded do not move the request further up.

```toml
[params]
casualty_points = { value = 10, unit = "points per casualty" }
casualty_cap    = { value = 50, unit = "points" }
```

## Waiting time {#waiting}

Every minute a request waits adds points, up to a cap, so an old low-level request is not passed over forever. Waiting time counts from the first message about the request. It is not reset when the sender answers a question, when a repeat updates the request, or when the request is split so that its clear part can fly: the part that stays behind keeps the original time.

```toml
[params]
waiting_points_per_min = { value = 0.5, unit = "points per minute" }
waiting_cap            = { value = 60, unit = "points" }
```

## How the terms combine {#combining}

The score of a request is the sum of three terms: the points of its urgency level, the casualty points and the waiting points. A request with several items takes the level of its highest item. With the starting numbers, a life-saving request always comes before an ammunition request with the same casualties and waiting time, but a request that has waited long enough can pass one level above it.

```toml
[params]
score_combine = { value = "sum" }
request_level = { value = "highest_item" }
```

## Tie-break {#tie-break}

When two requests have the same score, the one received first goes first. The same state always gives the same order.

```toml
[params]
tie_break = { value = "older_first" }
```
