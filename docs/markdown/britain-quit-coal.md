---
title: Britain quit coal in twelve years
subtitle: Share of UK electricity by source, 2000 to 2024
theme: warm-print
published: 2026-12-21
data: uk-electricity.csv
source: Our World in Data, from Ember and the Energy Institute
---

## Coal made {=value(share_pct, source="Coal", year=2012, rank=year)}% of Britain's electricity in 2012 and {=value(share_pct, source="Coal", year=2024):.1f}% in 2024

Its share {=pp(share_pct, source="Coal", year=2012..2024)} in twelve years. No year since 2000 had a higher share than 2012.

::: chart line-reveal x=year y=share_pct where source=Coal
:::

## Wind took most of its place

Wind's share {=pp(share_pct, source="Wind", year=2012..2024)} over the same years, to {=value(share_pct, source="Wind", year=2024)}%. The panels share one scale, so heights compare directly.

::: chart small-multiples x=year series=source y=share_pct
:::

## Since 2000 coal's share {=pp(share_pct, source="Coal", year=2000..2024, rank=source)}, the biggest shift of any source

Gas is still the largest source, at {=value(share_pct, source="Gas", year=2024, rank=source)}%, and solar started from {=value(share_pct, source="Solar", year=2000)}%.

::: chart slope-chart label=source x=year y=share_pct start=2000 end=2024 highlight=Coal,Wind
:::
