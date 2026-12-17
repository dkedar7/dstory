"""Wind took coal's place: two matplotlib figures as scenes of a dstory story.

Run it next to uk-electricity.csv (Our World in Data, from Ember and the
Energy Institute):

    pip install "dstory[prep]" matplotlib
    python coal_to_wind.py

It writes coal-to-wind/dist/story.html, one file you can open or send.
"""
import matplotlib.pyplot as plt
import pandas as pd

import dstory
from dstory.prep import claim_from, compute_claim, compute_point_change, operand

df = pd.read_csv("uk-electricity.csv")                       # year, source, share_pct
mix = df.pivot(index="year", columns="source", values="share_pct")

# Figure 1: two lines, drawn the usual way. No colours or fonts are set.
fig, ax = plt.subplots(figsize=(7, 4))
ax.plot(mix.index, mix["Coal"], label="Coal")
ax.plot(mix.index, mix["Wind"], label="Wind")
ax.axvline(2016, color="grey", linestyle=":", linewidth=1)
ax.annotate("2016: wind passes coal", (2016, 44), xytext=(-6, 0),
            textcoords="offset points", ha="right", va="center")
ax.set_ylim(0, 47)
ax.set_ylabel("Share of UK electricity (%)")
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False)

# Figure 2: a pandas plot on its own axes. An Axes works as well as a Figure.
# Grey bars, and wind in the colour it has in figure 1 (the second default).
now = mix.loc[2024].sort_values()
_, bars = plt.subplots(figsize=(7, 3.2))
now.plot.barh(ax=bars, width=0.7, color="0.72")
bars.patches[list(now.index).index("Wind")].set_color("C1")
bars.set_xlabel("Share of UK electricity in 2024 (%)")
bars.set_ylabel("")
bars.spines[["top", "right"]].set_visible(False)


def change(cid, source, template):
    """A claim the vetter recomputes from the scene's rows."""
    return compute_claim(
        id=cid, scene="crossing", kind="pp", text_template=template,
        value=compute_point_change(after=mix.at[2024, source], before=mix.at[2000, source]),
        from_=claim_from("pp", after=operand("share_pct", source=source, year=2024),
                         before=operand("share_pct", source=source, year=2000)))


SOURCE = "Our World in Data, from Ember and the Energy Institute"
coal = change("c-coal", "Coal", "Coal's share of Britain's electricity {phrase} between 2000 and 2024")
wind = change("c-wind", "Wind", "Wind {phrase} over the same years")

dstory.build({
    "meta": {"title": "Wind took coal's place", "theme": "warm-print", "published": "2026-12-17",
             "sources": [{"name": SOURCE,
                          "url": "https://ourworldindata.org/grapher/share-elec-by-source"}]},
    "scenes": [
        {"id": "crossing", "headline": coal["text"],
         "commentary": wind["text"] + ", and passed coal in 2016.",
         "figure": fig, "dataset": "shares", "source_line": f"Source: {SOURCE}.",
         "alt": "Line chart of two shares of UK electricity from 2000 to 2024. Coal holds near "
                "a third until 2012, then drops to almost nothing. Wind climbs from almost "
                "nothing to more than a quarter. The lines cross in 2016."},
        {"id": "now", "headline": "Wind is now a close second to gas",
         "commentary": "Coal, the largest source in 2012, is the smallest of the five.",
         "figure": bars, "dataset": "now", "source_line": f"Source: {SOURCE}.",
         "alt": "Bar chart of UK electricity by source in 2024, largest first: gas, wind, "
                "nuclear, solar, coal. Only the wind bar is coloured."},
    ],
    "datasets": {
        "shares": df[df["source"].isin(["Coal", "Wind"])].to_dict("records"),
        "now": [{"source": s, "share_pct": v} for s, v in now[::-1].items()],
    },
    "claims": [coal, wind],
}, "coal-to-wind")
