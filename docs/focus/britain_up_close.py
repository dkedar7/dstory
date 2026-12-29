"""Britain's power, up close: one matplotlib chart, and a camera that moves over it.

Run it next to uk-electricity.csv (Our World in Data, from Ember and the
Energy Institute):

    pip install "dstory[prep]" matplotlib
    python britain_up_close.py

It writes britain-up-close/dist/story.html, one file you can open or send.
"""
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Rectangle

import dstory
from dstory.prep import claim_from, compute_claim, compute_point_change, operand

df = pd.read_csv("uk-electricity.csv")                       # year, source, share_pct
mix = df.pivot(index="year", columns="source", values="share_pct")

# One chart, drawn the usual way. gid= names a part, so a step can zoom to it
# or light it up.
fig, ax = plt.subplots(figsize=(7, 4))
for source in ["Gas", "Coal", "Nuclear", "Wind", "Solar"]:
    ax.plot(mix.index, mix[source], label=source, gid=source.lower())
# Three boxes nobody sees: the parts of the chart the camera goes to.
ax.add_patch(Rectangle((2009.5, 24), 5, 17, alpha=0, gid="coal-peak"))
ax.add_patch(Rectangle((2014.5, 4), 3, 12, alpha=0, gid="crossing"))
ax.add_patch(Rectangle((2019.5, -0.5), 5.2, 6, alpha=0, gid="coal-end"))
ax.set_xlim(2000, 2025)
ax.set_ylim(0, 50)
ax.set_ylabel("Share of UK electricity (%)")
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, ncol=5, loc="upper center")

coal = compute_claim(
    id="c-coal", scene="mix", kind="pp",
    text_template="Coal's share {phrase} between 2012 and 2024",
    value=compute_point_change(after=mix.at[2024, "Coal"], before=mix.at[2012, "Coal"]),
    from_=claim_from("pp", after=operand("share_pct", source="Coal", year=2024),
                     before=operand("share_pct", source="Coal", year=2012)))

SOURCE = "Our World in Data, from Ember and the Energy Institute"
dstory.build({
    "meta": {"title": "Britain's power, up close", "theme": "warm-print",
             "published": "2026-12-22",
             "sources": [{"name": SOURCE,
                          "url": "https://ourworldindata.org/grapher/share-elec-by-source"}]},
    "scenes": [{
        "id": "mix", "kind": "focus", "figure": fig, "dataset": "shares",
        "headline": "Twenty-five years of Britain's electricity",
        "commentary": "Five sources made almost all of it. As you scroll, the chart comes "
                      "closer to the years that changed it.",
        "alt": "Line chart of the shares of UK electricity from gas, coal, nuclear, wind and "
               "solar, 2000 to 2024. Coal rises to 39% in 2012, then falls to almost nothing. "
               "Wind passes coal in 2016 and reaches 29% in 2024, close to gas.",
        "source_line": f"Source: {SOURCE}.",
        "steps": [
            {"headline": "In 2012 coal made 39.2% of Britain's electricity",
             "commentary": "More than gas, for the last time.",
             "zoom_to": "#coal-peak", "highlight": "#coal"},
            {"headline": "In 2016 wind passed coal",
             "commentary": "Wind made 11.0%, coal 9.0%.",
             "zoom_to": "#crossing", "highlight": ["#coal", "#wind"]},
            {"headline": "By 2024 coal was down to 0.7%",
             "commentary": "Britain's last coal power station, Ratcliffe-on-Soar, closed that "
                           "September, ending 142 years of coal power in Britain.",
             "zoom_to": "#coal-end", "highlight": "#coal"},
            {"headline": coal["text"],
             "commentary": "Wind took its place: at 29.3% it is close behind gas, at 30.4%.",
             "scale": 1, "highlight": ["#wind", "#gas"]},
        ],
    }],
    "datasets": {"shares": df.to_dict("records")},
    "claims": [coal],
}, "britain-up-close")
