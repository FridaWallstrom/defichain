#!/usr/bin/env python3
"""Append the Task 2.3B section to report.odt (and write a Markdown copy).

Usage:
    .venv/bin/python3 pysdk/examples/write_task23_report.py --out /tmp/opencode/report_test.odt
    .venv/bin/python3 pysdk/examples/write_task23_report.py --out report.odt

The script loads the existing report, finds the body paragraph that starts with
"Research – task B", removes everything after it (the empty placeholders), and appends
the finished section.  It does not touch the earlier warm-up text or the images.
"""
import argparse
import os
import struct

from odf import teletype
from odf.draw import Frame, Image
from odf.opendocument import load
from odf.style import (ParagraphProperties, Style, TableCellProperties,
                       TableColumnProperties, TableProperties, TextProperties)
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import P, Span

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIG = os.path.join(ROOT, "results", "task23", "figures")


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def make_styles(doc):
    # Heading 2: bold, 14 pt, a little space before.
    h2 = Style(name="Task23H2", family="paragraph")
    h2.addElement(ParagraphProperties(margintop="0.28in", marginbottom="0.10in", keepwithnext="always"))
    h2.addElement(TextProperties(fontsize="13pt", fontweight="bold"))
    doc.styles.addElement(h2)

    # Heading 3: bold, 11.5 pt.
    h3 = Style(name="Task23H3", family="paragraph")
    h3.addElement(ParagraphProperties(margintop="0.18in", marginbottom="0.06in", keepwithnext="always"))
    h3.addElement(TextProperties(fontsize="11.5pt", fontweight="bold"))
    doc.styles.addElement(h3)

    # Body paragraph: match the report's Liberation Serif body.
    body = Style(name="Task23Body", family="paragraph")
    body.addElement(ParagraphProperties(marginbottom="0.08in", lineheight="115%"))
    body.addElement(TextProperties(fontsize="10.5pt"))
    doc.styles.addElement(body)

    bold = Style(name="Task23Bold", family="text")
    bold.addElement(TextProperties(fontweight="bold"))
    doc.styles.addElement(bold)

    caption = Style(name="Task23Caption", family="paragraph")
    caption.addElement(ParagraphProperties(marginbottom="0.16in", textalign="center"))
    caption.addElement(TextProperties(fontsize="9pt", fontstyle="italic"))
    doc.styles.addElement(caption)

    table_style = Style(name="Task23Table", family="table")
    table_style.addElement(TableProperties(width="100%", align="margins", bordermodel="collapsing"))
    doc.styles.addElement(table_style)

    cell_style = Style(name="Task23Cell", family="table-cell")
    cell_style.addElement(TableCellProperties(border="0.5pt solid #808080", padding="0.03in"))
    doc.styles.addElement(cell_style)

    cell_p = Style(name="Task23CellP", family="paragraph")
    cell_p.addElement(ParagraphProperties(marginbottom="0in", lineheight="100%"))
    cell_p.addElement(TextProperties(fontsize="9pt"))
    doc.styles.addElement(cell_p)
    return h2, h3, body, bold, caption, table_style, cell_style, cell_p


def add_text(doc, text, stylename):
    p = P(stylename=stylename)
    p.addElement(Span(text=text))
    doc.text.addElement(p)


def add_bullets(doc, items, stylename):
    for item in items:
        add_text(doc, "• " + item, stylename)


def add_table(doc, rows, cell_style, cell_p, bold):
    table = Table(name="Task23Table", stylename="Task23Table")
    ncols = max(len(r) for r in rows)
    for _ in range(ncols):
        table.addElement(TableColumn())
    for i, row in enumerate(rows):
        tr = TableRow()
        for j in range(ncols):
            tc = TableCell(stylename=cell_style)
            p = P(stylename=cell_p)
            text = str(row[j]) if j < len(row) else ""
            if i == 0:
                p.addElement(Span(stylename=bold, text=text))
            else:
                p.addElement(Span(text=text))
            tc.addElement(p)
            tr.addElement(tc)
        table.addElement(tr)
    doc.text.addElement(table)


def add_figure(doc, filename, caption, width_cm, caption_style):
    path = os.path.join(FIG, filename)
    w, h = png_size(path)
    height_cm = width_cm * h / w
    href = doc.addPicture(path)
    frame = Frame(width=f"{width_cm}cm", height=f"{height_cm}cm")
    frame.addElement(Image(href=href))
    p = P(stylename="Task23Body")
    p.addElement(frame)
    doc.text.addElement(p)
    add_text(doc, caption, caption_style)


def build_content(doc):
    h2, h3, body, bold, caption, table_style, cell_style, cell_p = make_styles(doc)

    add_text(doc, "1. Question and hypotheses", h2)
    add_text(doc, "The research question is: when the lending market uses the AMM spot "
                  "price as its oracle, how do AMM depth and exchange depth affect the number "
                  "of liquidations and the amount of bad debt? Can an attacker profit from "
                  "manipulating the spot price, and does a TWAP oracle stop the attack without "
                  "making legitimate liquidations too slow?", body)
    add_text(doc, "I test four hypotheses:", body)
    add_bullets(doc, [
        "H1 (pool depth): under the spot oracle, shallower AMMs produce more wrongful "
        "liquidations and more bad debt; the feed oracle is the control.",
        "H2 (exchange depth): a shallower exchange strengthens the feedback loop, because "
        "on-chain selling moves the exchange price and then the feed oracle.",
        "H3 (attacker): manipulation is profitable when the 5% liquidation bonus plus the "
        "seized collateral exceeds the round-trip AMM fee and price impact; profit should "
        "fall as the pool deepens, and arbitrage should reduce it.",
        "H4 (TWAP): a time-weighted average blocks a single-block price push, but it must "
        "eventually follow a sustained move; the cost is a delay in real crashes.",
    ], body)

    add_text(doc, "2. Scenario and mechanism", h2)
    add_text(doc, "Four borrowers deposit 50 WETH each and borrow 62–71% of its value. The "
                  "lending contract liquidates a position when its health factor falls below 1:", body)
    add_text(doc, "HF = 0.80 × collateral × P_oracle / debt < 1", body)
    add_text(doc, "so the liquidation price is P_liq = debt / (0.80 × collateral). A borrower "
                  "at 71% LTV is liquidated after roughly an 11% price fall; one at 62% after "
                  "roughly 22%. The liquidator repays at most half the debt, receives collateral "
                  "worth that repayment plus a 5% bonus, and may sell the seized WETH into the AMM.", body)
    add_text(doc, "The feed oracle pushes the exchange price on-chain every second. The spot "
                  "oracle instead reads the AMM directly: P_spot = reserveUSD / reserveWETH. "
                  "Any trade in the pool therefore moves the price the lending market uses. If "
                  "an attacker sells WETH into the pool, the spot price falls immediately; if "
                  "the pool is shallow, only a small sale is needed.", body)
    add_text(doc, "In the cleanest run, the attacker sold 7.24 WETH into a 100 WETH pool, "
                  "moving the spot price from 2000 to 1739.5. The 71%-LTV borrower's liquidation "
                  "price was 1775, so the position became liquidatable even though it was healthy "
                  "at the true price. The attacker repaid 35,501 USD, seized 21.43 WETH, bought "
                  "the sold WETH back, and finished with a net profit of 7,275 USD. This is a "
                  "wrongful liquidation: the borrower did nothing wrong, but lost collateral and "
                  "paid the liquidation penalty.", body)

    add_text(doc, "3. Experimental design and controls", h2)
    add_text(doc, "All runs use the same market and the same seeds; only one variable changes "
                  "between conditions. Every condition has three random seeds, four borrowers, "
                  "one liquidator unless stated otherwise, and the built-in arbitrageur and noise "
                  "traders. The feed oracle is the control for the spot oracle; the no-attacker "
                  "run is the control for the attacker; the spot-control run is the control for "
                  "the TWAP defense.", body)
    add_table(doc, [
        ["Experiment", "Plain-English question", "Conditions", "Seeds"],
        ["calm", "Can ordinary trading alone cause wrongful liquidations?", "feed/spot × pool 20/100/500", "1,2,3"],
        ["depth", "How does AMM depth change bad debt in a crash?", "feed/spot × pool 20/100/500", "1,2,3"],
        ["exchange", "Does exchange depth amplify the feedback loop?", "feed/spot × exchange depth 0/300/1000", "1,2,3"],
        ["attack", "Can the attacker profit, and does arbitrage stop it?", "spot × pool 20/100/500 × arb on/off", "1,2,3"],
        ["defense", "Does a TWAP stop a short attack?", "spot/TWAP × attack/control", "1,2,3"],
        ["defense-crash", "What does the TWAP cost in a fast crash?", "feed/spot/TWAP", "1,2,3"],
        ["twap-window", "Which window resists a short attack?", "TWAP 10/30/60 s", "1,2,3"],
        ["twap-sustained", "Can a persistent attacker defeat the TWAP?", "TWAP 10/30/60 s, hold ≈ window", "1,2,3"],
        ["twap-slow-crash", "Does the TWAP catch up if the crash is slower?", "feed/spot/TWAP, 30% over 40 s", "1,2,3"],
    ], cell_style, cell_p, bold)
    add_text(doc, "Metrics: liquidations, wrongful liquidations, bad-debt maximum and end value, "
                  "repaid and penalty value, maximum oracle lag, and the attacker's PnL and alpha. "
                  "Bad debt is debt minus collateral value at the true exchange price; a wrongful "
                  "liquidation is a liquidation of a position that was healthy at the true price "
                  "just before the block.", body)

    add_text(doc, "4. Results", h2)
    add_text(doc, "4.1 Calm market", h3)
    add_text(doc, "With no crash, the feed oracle produced zero liquidations at every depth. "
                  "The spot oracle produced one wrongful liquidation on average at pool 20 WETH "
                  "(range 0–2), and zero at pool 100 and 500. Ordinary noise flow is therefore "
                  "not enough to break a 100 WETH pool; the fragility is concentrated in very "
                  "shallow pools.", body)
    add_table(doc, [
        ["Oracle / pool", "Wrongful liquidations"],
        ["feed / 20", "0"],
        ["feed / 100", "0"],
        ["feed / 500", "0"],
        ["spot / 20", "1.00 [0, 2]"],
        ["spot / 100", "0"],
        ["spot / 500", "0"],
    ], cell_style, cell_p, bold)

    add_text(doc, "4.2 Crash market and pool depth", h3)
    add_text(doc, "In the 30% crash, the spot oracle at shallow depth produced fewer "
                  "liquidations but much more bad debt. This is the central result: the "
                  "dangerous failure is not only “more liquidations”, but liquidations that are "
                  "missed or happen too late.", body)
    add_table(doc, [
        ["Oracle / pool", "Liquidations", "Max bad debt (USD)"],
        ["feed / 20", "3.00", "2,805"],
        ["feed / 100", "2.67", "2,174"],
        ["feed / 500", "3.00", "2,161"],
        ["spot / 20", "1.00", "19,101"],
        ["spot / 100", "2.33", "16,831"],
        ["spot / 500", "3.33", "3,702"],
    ], cell_style, cell_p, bold)
    add_figure(doc, "depth.png", "Figure 1. Bad debt and wrongful liquidations vs AMM depth, "
                "feed vs spot oracle, in the crash scenario (mean over three seeds).", 15.0, caption)

    add_text(doc, "4.3 Attacker profitability", h3)
    add_text(doc, "Without the arbitrageur, the attacker's profit falls monotonically with pool "
                  "depth, because a deeper pool requires a larger sale for the same price move. "
                  "With the arbitrageur, the result is non-monotonic: at pool 20 it is too small "
                  "to matter, at pool 100 it takes part of the gain, and at pool 500 it makes the "
                  "attack unprofitable. Crucially, the wrongful liquidation still happens in the "
                  "pool-500 case: attacker profit and protocol safety are different questions.", body)
    add_table(doc, [
        ["Pool WETH", "Attacker PnL, no arbitrage (USD)", "Attacker PnL, with arbitrage (USD)"],
        ["20", "+7,340", "+7,060"],
        ["100", "+7,275", "+5,170"],
        ["500", "+6,951", "−3,578"],
    ], cell_style, cell_p, bold)
    add_figure(doc, "attack.png", "Figure 2. Attacker PnL vs AMM depth, with and without the "
                "arbitrageur. The deep-pool attack becomes unprofitable, but the liquidation still occurs.",
                12.0, caption)

    add_text(doc, "4.4 TWAP defense", h3)
    add_text(doc, "A single-block manipulation is blocked by every window tested: the spot price "
                  "moves to 1739, but the TWAP stays near 2000 and the liquidation reverts with "
                  "“healthy”. The attacker loses only fees. This is the defense working as intended.", body)
    add_table(doc, [
        ["Window", "Liquidations", "Attacker PnL (USD)"],
        ["10 s", "0", "−81"],
        ["30 s", "0", "−81"],
        ["60 s", "0", "−81"],
    ], cell_style, cell_p, bold)
    add_text(doc, "The defense is not absolute. If the attacker keeps the pool down for roughly "
                  "the window length, every window follows and the liquidation succeeds. This is "
                  "the key limitation: a TWAP makes manipulation slow and expensive, not "
                  "impossible.", body)
    add_table(doc, [
        ["Window", "Hold time", "Liquidations", "Attacker PnL (USD)"],
        ["10 s", "15 s", "1.00", "+7,275"],
        ["30 s", "40 s", "1.00", "+7,276"],
        ["60 s", "75 s", "1.00", "+7,275"],
    ], cell_style, cell_p, bold)
    add_text(doc, "The cost appears in a real crash. In the fast 20-second crash, all windows "
                  "produced zero liquidations and the same bad debt, because the liquidator "
                  "skipped positions that were unprofitable at the true price. In a slower "
                  "40-second crash, the TWAP caught up partially:", body)
    add_table(doc, [
        ["Oracle", "Liquidations", "Max bad debt (USD)"],
        ["feed", "6.33", "1,332"],
        ["spot", "6.00", "35,935"],
        ["TWAP 30 s", "1.33", "4,171"],
    ], cell_style, cell_p, bold)
    add_figure(doc, "twap-sustained.png", "Figure 3. Sustained attack: every window is "
                "defeated once the attacker holds the price down for roughly the window length.",
                12.0, caption)

    add_text(doc, "5. Discussion", h2)
    add_text(doc, "The experiments support H1 in a more interesting form than expected. A "
                  "shallower pool does not simply produce more liquidations; it produces fewer, "
                  "but much more bad debt. When the oracle is pushed far below the true price, "
                  "the liquidator either cannot profitably liquidate or the position is already "
                  "underwater, so the protocol absorbs the loss. The practical lesson is that "
                  "oracle safety should be measured by bad debt and missed liquidations, not only "
                  "by the liquidation count.", body)
    add_text(doc, "H3 is supported, but with an important caveat. The attacker's profit falls "
                  "with pool depth, and arbitrage can make a deep-pool attack unprofitable. Yet "
                  "the wrongful liquidation still occurs: the arbitrageur protects the attacker's "
                  "profit, not the borrower. A protocol cannot rely on arbitrage as a defense.", body)
    add_text(doc, "H4 is supported in both directions. The TWAP blocks short manipulation "
                  "completely, but a persistent attacker defeats any finite window. The window "
                  "therefore trades attack cost against liquidation lag: a longer window raises "
                  "the cost of manipulation, but it also delays legitimate liquidations in a real "
                  "crash. H2 is only suggestive: a shallower exchange (300) produced more bad debt "
                  "than a deeper one (1000), but the seed-to-seed variance is large and the "
                  "infinite-depth case is a special control.", body)

    add_text(doc, "6. Limitations", h2)
    add_bullets(doc, [
        "Three seeds per condition give a range, not a precise estimate. The depth and exchange "
        "cells are noisy; more seeds or longer runs are needed before making strong claims.",
        "The sustained-manipulation experiment runs with no arbitrageur and no built-in "
        "liquidator to isolate the oracle. It is the cheapest possible version of the attack, so "
        "its +7,275 USD is an upper bound on attacker profit, not a realistic market estimate.",
        "The attacker is a single EOA sending separate sell and liquidate transactions. A "
        "contract-based atomic attack would be stronger, so the measured profitability is a "
        "lower bound in that dimension.",
        "The TWAP keeper is the deployer and updates roughly once per block, not exactly once per "
        "second. A real TWAP needs a robust keeper set and a longer observation history.",
        "The fast-crash window sweep produced zero liquidations for every window because the "
        "liquidator skipped unprofitable positions. It is not evidence that the window does not "
        "matter; the slower crash is the experiment that separates the windows.",
        "The exchange is a simple finite-depth model, not a real order book; -exchange-depth is a "
        "controlled proxy for market depth, not a calibration to a real venue.",
    ], body)

    add_text(doc, "7. Reproducibility", h2)
    add_text(doc, "All runs are produced by the same scripts and the same seed list. The output "
                  "directory contains summary.json, timeseries.csv, chain_events.csv, and the node "
                  "logs for every run. The aggregated table and figures are generated from those "
                  "files.", body)
    add_text(doc, "python3 -m venv .venv", body)
    add_text(doc, ".venv/bin/pip install -r pysdk/requirements.txt", body)
    add_text(doc, ".venv/bin/python3 pysdk/examples/sweep_task23.py --experiment all --seeds 1,2,3 --parallel 3", body)
    add_text(doc, ".venv/bin/python3 pysdk/examples/analyze_task23.py", body)
    add_text(doc, ".venv/bin/python3 pysdk/examples/plot_task23.py", body)
    add_text(doc, "The full design, including every condition and the raw result tables, is in "
                  "pysdk/examples/TASK23_DESIGN.md; the aggregated results are in "
                  "results/task23/summary_table.md and results/task23/figures/.", body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "report.odt"))
    a = ap.parse_args()
    doc = load(os.path.join(ROOT, "report.odt"))

    # Find the heading paragraph and drop the empty placeholders after it.
    heading = None
    for p in doc.text.getElementsByType(P):
        if teletype.extractText(p).startswith("Research – task B"):
            heading = p
            break
    if heading is None:
        raise SystemExit("could not find the 'Research – task B' heading in report.odt")

    parent = heading.parentNode
    children = list(parent.childNodes)
    idx = children.index(heading)
    for node in children[idx + 1:]:
        if getattr(node, "tagName", "") == "text:p":
            parent.removeChild(node)

    build_content(doc)
    doc.save(a.out)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
