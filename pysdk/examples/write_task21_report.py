#!/usr/bin/env python3
"""Rewrite the Task 2.1 warm-up section of report.odt more clearly.

    .venv/bin/python3 pysdk/examples/write_task21_report.py --out report.odt

Replaces everything before the "Task 2.2" heading with a structured version:
  * all four warm-up questions, answered separately,
  * the missing contract-deployment answer (question 1),
  * the default-simulation plot (question 2),
  * the AMM cost calculations and on-chain check (question 3),
  * the reorg steps with the existing reorg screenshot (question 4).
"""
import argparse
import os

from odf import teletype
from odf.draw import Frame, Image
from odf.opendocument import load
from odf.style import ParagraphProperties, Style, TextProperties
from odf.text import P, Span

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_styles(doc):
    title = Style(name="Task21Title", family="paragraph")
    title.addElement(ParagraphProperties(margintop="0.0in", marginbottom="0.10in"))
    title.addElement(TextProperties(fontsize="16pt", fontweight="bold"))
    doc.styles.addElement(title)

    h1 = Style(name="Task21H1", family="paragraph")
    h1.addElement(ParagraphProperties(margintop="0.06in", marginbottom="0.10in", keepwithnext="always"))
    h1.addElement(TextProperties(fontsize="13.5pt", fontweight="bold"))
    doc.styles.addElement(h1)

    h2 = Style(name="Task21H2", family="paragraph")
    h2.addElement(ParagraphProperties(margintop="0.22in", marginbottom="0.06in", keepwithnext="always"))
    h2.addElement(TextProperties(fontsize="11.5pt", fontweight="bold"))
    doc.styles.addElement(h2)

    body = Style(name="Task21Body", family="paragraph")
    body.addElement(ParagraphProperties(marginbottom="0.07in", lineheight="115%"))
    body.addElement(TextProperties(fontsize="10.5pt"))
    doc.styles.addElement(body)

    bullet = Style(name="Task21Bullet", family="paragraph")
    bullet.addElement(ParagraphProperties(marginleft="0.22in", textindent="-0.14in",
                                          marginbottom="0.05in", lineheight="112%"))
    bullet.addElement(TextProperties(fontsize="10.5pt"))
    doc.styles.addElement(bullet)

    code = Style(name="Task21Code", family="paragraph")
    code.addElement(ParagraphProperties(marginleft="0.25in", marginbottom="0.05in", lineheight="105%"))
    code.addElement(TextProperties(fontfamily="Liberation Mono", fontsize="9pt"))
    doc.styles.addElement(code)

    caption = Style(name="Task21Caption", family="paragraph")
    caption.addElement(ParagraphProperties(marginbottom="0.14in", textalign="center"))
    caption.addElement(TextProperties(fontsize="9pt", fontstyle="italic"))
    doc.styles.addElement(caption)

    bold = Style(name="Task21Bold", family="text")
    bold.addElement(TextProperties(fontweight="bold"))
    doc.styles.addElement(bold)
    return title, h1, h2, body, bullet, code, caption, bold


def rich(stylename, parts):
    """parts = [(text, bold?), ...]"""
    p = P(stylename=stylename)
    for text, is_bold in parts:
        if is_bold:
            p.addElement(Span(stylename=bold_name, text=text))
        else:
            p.addElement(Span(text=text))
    return p


bold_name = "Task21Bold"


def para(text, stylename):
    p = P(stylename=stylename)
    p.addElement(Span(text=text))
    return p


def bullet(text):
    return para("• " + text, "Task21Bullet")


def code(text):
    return para(text, "Task21Code")


def figure(doc, href, width_in, height_in, caption_text, caption_style):
    frame = Frame(width=f"{width_in}in", height=f"{height_in}in")
    frame.addElement(Image(href=href))
    p = P(stylename="Task21Body")
    p.addElement(frame)
    return [p, para(caption_text, caption_style)]


def build(doc, title, h1, h2, body, bullet_style, code_style, caption, bold):
    els = []

    # --- Title -------------------------------------------------------------------------
    els.append(para("Part 2", title))
    els.append(para("Task 2.1: Warm-up", h1))
    els.append(para("This section answers the four warm-up questions in order. Each answer "
                    "states the result first and then the reason, with the evidence from the "
                    "actual runs.", body))

    # --- Q1 ----------------------------------------------------------------------------
    els.append(para("1. Your chain runs contracts (ERC-20)", h2))
    els.append(para("I started the devnet with go run ./cmd/devnet and ran "
                    "pysdk/examples/basics.py against node 1 at http://127.0.0.1:28001. The "
                    "script uses web3.py and only standard Ethereum JSON-RPC calls.", body))
    els.append(bullet("Chain and account: chain id 4242; Alice starts with 10,000 ETH."))
    els.append(bullet("Deploy: Token(\"Course Coin\", \"CC\") deployed in block 1, tx "
                      "f1b6104d99efb22c…, gas 523,809, status 1, at address "
                      "0xe567754c3D6D139a34799A32882F050b2A371e91."))
    els.append(bullet("Mint and transfer: mint 1,000 CC to Alice in block 3 (tx aea4fb5d19444eef…, "
                      "gas 70,432) and transfer 250 CC to Bob in block 4 (tx fea5d3b8ee17585b…, "
                      "gas 51,723), both status 1. Final balances: Alice 750 CC, Bob 250 CC."))
    els.append(bullet("Transfer events: block 3 minted 1,000 CC from 0x000… to Alice; block 4 "
                      "moved 250 CC from Alice to Bob. The logs were read back with "
                      "token.events.Transfer.get_logs()."))
    els.append(bullet("Failed transfer: Bob tried to send 1,000 CC to Alice. Gas estimation "
                      "reverted with reason “balance”, so the transaction was rejected before "
                      "sending and no fee was spent."))
    els.append(bullet("Finality check: the script waited until block 7 (6 confirmations); the "
                      "deployment was still in block 1 with the same block hash."))
    els.append(para("This shows that the chain executes standard EVM contracts and exposes "
                    "standard receipts, balances and event logs.", body))

    # --- Q2 ----------------------------------------------------------------------------
    els.append(para("2. Understand a simulation", h2))
    els.append(para("I ran the default 60-second scenario (stored in results/run1) and plotted it "
                    "with plot_run.py. Figure 1 shows the exchange price (black), the feed oracle "
                    "(dashed blue), the AMM pool (orange), and the liquidations as red vertical "
                    "lines; the lower panels show debt, liquidatable positions and bad debt.", body))
    els.append(rich(body, [("Why the AMM price follows the exchange. ", True),
                          ("The AMM does not read the oracle; its price is the reserve ratio y/x. "
                           "If the pool is cheaper than the exchange, arbitrageurs buy WETH from "
                           "the pool and sell it on the exchange, which raises the pool price. If "
                           "the pool is dearer, they sell WETH into the pool and buy it on the "
                           "exchange, which lowers the pool price. They stop when the remaining "
                           "gap is no larger than the 0.3% fee plus price impact. So the pool "
                           "tracks the exchange within a small band and lags it slightly.", False)]))
    els.append(rich(body, [("Why the oracle lags. ", True),
                          ("The reporter sends the exchange price on-chain once per second, and "
                           "that transaction must wait to be included in a block. During a fast "
                           "crash the on-chain price is therefore a delayed, higher price; "
                           "maxOracleLagPct measures the gap. The spot oracle has no reporter "
                           "delay, but it is easier to manipulate.", False)]))
    els.append(rich(body, [("When liquidations happen. ", True),
                          ("A position is liquidatable when its health factor falls below 1: "
                           "HF = 0.80 × collateral × P_oracle / debt. With initial LTV 62–71%, "
                           "the initial health factor is 0.80 / LTV ≈ 1.13–1.29. The liquidation "
                           "price is initial price × LTV / 0.80: a 71% LTV borrower is liquidated "
                           "after about an 11.25% fall, a 62% LTV borrower after about 22.5%. A "
                           "liquidator repays up to half the debt, receives collateral plus a 5% "
                           "bonus, and can repeat the process; selling the seized WETH can push "
                           "the spot price down and cause more liquidations.", False)]))
    els.append(rich(body, [("Why those particular borrowers. ", True),
                          ("The borrowers are opened at LTVs 62%, 65%, 68% and 71%. The 71% "
                           "borrower (borrower4) is closest to the 80% liquidation threshold and "
                           "is liquidated first; then borrower3 (68%), borrower2 (65%) and "
                           "borrower1 (62%). In the plot the red lines cluster after the price "
                           "falls through these thresholds, and the number of liquidatable "
                           "positions rises from 0 to 4 as the crash deepens.", False)]))
    run_href = doc.addPicture(os.path.join(ROOT, "results", "run1", "run.png"))
    els.extend(figure(doc, run_href, 4.4, 4.4,
                      "Figure 1. Default simulation (results/run1): exchange, oracle and pool "
                      "prices, with liquidations as red lines.", caption))

    # --- Q3 ----------------------------------------------------------------------------
    els.append(para("3. Cost of an AMM", h2))
    els.append(para("For a pool with x = 500 WETH and y = 1,000,000 USD, a sale of Δ WETH "
                    "first removes the 0.3% fee: Δ' = 0.997Δ. The USD received is "
                    "Δy = y·Δ' / (x + Δ').", body))
    els.append(rich(body, [("Selling 20 WETH: ", True),
        ("Δ' = 19.94, so Δy = 1,000,000 × 19.94 / (500 + 19.94) = 38,350.58 USD. At 2,000 USD/WETH "
         "the WETH is worth 40,000 USD, so the shortfall is 1,649.42 USD (4.12%). The fee is "
         "0.3% × 40,000 = 120.00 USD; the rest, 1,529.42 USD, is price impact. The average fill "
         "is 1,917.53 USD/WETH.", False)]))
    els.append(rich(body, [("Selling 100 WETH: ", True),
        ("Δ' = 99.7, so Δy = 166,249.79 USD. The shortfall is 33,750.21 USD (16.88%): 600.00 USD "
         "fee plus 33,150.21 USD price impact. The average fill is 1,662.50 USD/WETH.", False)]))
    els.append(para("On-chain check: I ran the isolated simulation (no noise, no arbitrage, no "
                    "borrowers, no crash) with pysdk/examples/amm_cost.py. The formula matched "
                    "the actual output to 0.000000000000 USD for 20 WETH and 0.000000000029 USD "
                    "for 100 WETH. After selling 20 WETH the pool held 520 WETH / 961,649.42 USD "
                    "(price 1,849.33); after selling 100 WETH it held 600 WETH / 833,750.21 USD "
                    "(price 1,389.58).", body))
    els.append(para("The fee is linear in trade value (0.3%), while price impact grows faster "
                    "because the trade must move along x·y = k. For a small trade the fee is a "
                    "visible part of the cost; for a large trade price impact dominates.", body))

    # --- Q4 ----------------------------------------------------------------------------
    els.append(para("4. See a reorg with your own eyes", h2))
    els.append(para("I used go run ./cmd/devnet -easy -mine=false. The -easy flag keeps the "
                    "difficulty nearly constant, so one block has about the same weight as "
                    "another; the winner is then decided by total difficulty (TD), not simply by "
                    "block count.", body))
    els.append(bullet("Step 1 — partition n1 n2,n3: n1 is isolated from n2 and n3. No chain "
                      "change yet; the later payment can enter only n1’s mempool."))
    els.append(bullet("Step 2 — send 1 ETH to Bob through n1 with cast send … --async: the hash "
                      "e948c2f1…662f is returned immediately, but the transaction is only pending "
                      "in n1’s txpool. There is no receipt and Bob still has 10,000 ETH."))
    els.append(bullet("Step 3 — mine n1 1: n1 mines block 1, hash 01669d..463338, difficulty "
                      "16,160, with one transaction. TD(n1) = 16,384 (genesis) + 16,160 = 32,544. "
                      "The receipt is in block 1 with status 1, and Bob now has 10,001 ETH."))
    els.append(bullet("Step 4 — mine n2 2: n2 mines blocks 1 and 2, hashes 70ba35..b3e01d "
                      "(difficulty 15,712) and b83b1b..689503 (difficulty 15,719); n3 syncs. "
                      "TD(n2) = 16,384 + 15,712 + 15,719 = 47,815 > 32,544, so n2’s branch is "
                      "heavier and should win after healing."))
    els.append(bullet("Step 5 — heal: n1 receives the heavier branch and reorgs. The log shows "
                      "REORG depth 1: block 1 01669d..463338 → block 2 b83b1b..689503 (ancestor "
                      "genesis), with one transaction returned to the pool. reorgs n1 reports the "
                      "same event; chain n1 now shows n2’s blocks 1–2; n1’s old block is still "
                      "stored but is no longer canonical. The payment is no longer in the "
                      "canonical chain, so its receipt becomes “not found” on n1 and Bob’s "
                      "balance drops back to 10,000 ETH."))
    els.append(bullet("Step 6 — mine n2 1: n2 mines block 3, hash 0ecf17..cf9ce9, difficulty "
                      "15,467, including the pending payment. After n1 syncs, the same "
                      "transaction hash has a new receipt in block 3 with status 1, and Bob is "
                      "back to 10,001 ETH."))
    # Reuse the reorg screenshot already embedded in the document.
    els.extend(figure(doc, "Pictures/10000001000005FD00000704FB364A40.png", 4.9, 5.74,
                      "Figure 2. The reorg observed on n1: partition, mining, status, heal, "
                      "reorgs n1 and chain n1.", caption))
    els.append(rich(body, [("What if a trader treated the step-3 receipt as a “fill”? ", True),
                          ("They would release the goods at 16:46:33, but at 16:48:43 the payment "
                           "is no longer canonical. In this run it returned after about three "
                           "minutes; in general it may never return if the payer double-spends on "
                           "the winning branch. A receipt proves only inclusion in one node’s "
                           "current branch, not finality. A trader should wait for several "
                           "confirmations and re-check that the receipt is still canonical before "
                           "treating the payment as final.", False)]))
    return els


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "report.odt"))
    a = ap.parse_args()
    doc = load(os.path.join(ROOT, "report.odt"))
    title, h1, h2, body, bullet_style, code_style, caption, bold = make_styles(doc)

    # Find the Task 2.2 heading and replace everything before it.
    target = None
    for p in doc.text.getElementsByType(P):
        if teletype.extractText(p).startswith("Task 2.2"):
            target = p
            break
    if target is None:
        raise SystemExit("could not find the Task 2.2 heading in report.odt")

    for node in list(doc.text.childNodes):
        if node is target:
            break
        if getattr(node, "tagName", "") == "text:sequence-decls":
            continue
        doc.text.removeChild(node)

    els = build(doc, title, h1, h2, body, bullet_style, code_style, caption, bold)
    for el in els:
        doc.text.insertBefore(el, target)

    doc.save(a.out)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
