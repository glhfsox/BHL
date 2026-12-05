# Operations

What happens around a flight: losses, partial loads and flights that do not report. All values are our assumptions (`source = "assumed"`).

## Loss limit {#loss-limit}

After a lost flight the agent offers a retry and says what it changed. After two lost flights to the same destination it offers no retry on its own: something there (fire, a jammer on the route, terrain) keeps killing drones, and only the operator decides whether to send a third.

```toml
[params]
loss_limit = { value = 2, unit = "lost flights per destination" }
```

## Partial delivery {#partial-delivery}

When not everything fits on one drone (payload, stock), the drone carries part of the request and the rest stays open. Cargo is cut starting from the lowest urgency level, so the life-saving items fly first.

```toml
[params]
partial_cut_order = { value = "lowest_urgency_first" }
```

## Overdue flights {#overdue}

A flight with no report after twice its expected flight time (distance and speed of the drone type) is marked overdue. The operator then confirms what happened: delivered, lost or returned.

```toml
[params]
overdue_factor = { value = 2, unit = "times the expected flight time" }
```
