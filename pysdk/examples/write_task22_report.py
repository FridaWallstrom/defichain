#!/usr/bin/env python3
"""Insert the Task 2.2 section into report.odt, before the Task 2.3B section.

    .venv/bin/python3 pysdk/examples/write_task22_report.py --out report.odt

The section describes the two agents, the evaluation protocol, the preliminary mock-model
results, three pipeline-validation cases, and the real-model rerun instructions.  It is
inserted before the paragraph that starts with "Research – task B".
"""
import argparse
import os

from odf import teletype
from odf.opendocument import load
from odf.style import (ParagraphProperties, Style, TableCellProperties,
                       TableProperties, TextProperties)
from odf.table import Table, TableCell, TableColumn, TableRow
from odf.text import P, Span

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_styles(doc):
    h2_start = Style(name="Task22H2Start", family="paragraph")
    h2_start.addElement(ParagraphProperties(margintop="0.20in", marginbottom="0.10in",
                                            keepwithnext="always"))
    h2_start.addElement(TextProperties(fontsize="13pt", fontweight="bold"))
    doc.styles.addElement(h2_start)

    h2 = Style(name="Task22H2", family="paragraph")
    h2.addElement(ParagraphProperties(margintop="0.28in", marginbottom="0.10in", keepwithnext="always"))
    h2.addElement(TextProperties(fontsize="13pt", fontweight="bold"))
    doc.styles.addElement(h2)

    h3 = Style(name="Task22H3", family="paragraph")
    h3.addElement(ParagraphProperties(margintop="0.18in", marginbottom="0.06in", keepwithnext="always"))
    h3.addElement(TextProperties(fontsize="11.5pt", fontweight="bold"))
    doc.styles.addElement(h3)

    body = Style(name="Task22Body", family="paragraph")
    body.addElement(ParagraphProperties(marginbottom="0.08in", lineheight="115%"))
    body.addElement(TextProperties(fontsize="10.5pt"))
    doc.styles.addElement(body)

    bold = Style(name="Task22Bold", family="text")
    bold.addElement(TextProperties(fontweight="bold"))
    doc.styles.addElement(bold)

    table_style = Style(name="Task22Table", family="table")
    table_style.addElement(TableProperties(width="100%", align="margins", bordermodel="collapsing"))
    doc.styles.addElement(table_style)

    cell_style = Style(name="Task22Cell", family="table-cell")
    cell_style.addElement(TableCellProperties(border="0.5pt solid #808080", padding="0.03in"))
    doc.styles.addElement(cell_style)

    cell_p = Style(name="Task22CellP", family="paragraph")
    cell_p.addElement(ParagraphProperties(marginbottom="0in", lineheight="100%"))
    cell_p.addElement(TextProperties(fontsize="9pt"))
    doc.styles.addElement(cell_p)
    return h2_start, h2, h3, body, bold, table_style, cell_style, cell_p


def p_el(text, stylename):
    p = P(stylename=stylename)
    p.addElement(Span(text=text))
    return p


def bullets(items, stylename):
    return [p_el("• " + item, stylename) for item in items]


def table_el(rows, cell_style, cell_p, bold):
    table = Table(name="Task22Table", stylename=table_style_name)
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
    return table


table_style_name = "Task22Table"


def build_elements(h2_start, h2, h3, body, bold, table_style, cell_style, cell_p):
    els = []
    els.append(p_el("Task 2.2: Your first trading Agent", h2_start))

    els.append(p_el("1. Two agents, one market", h2))
    els.append(p_el("Both agents run in the same simulation, so they see the same blocks, the same "
                    "30% crash (and the same V-shaped recovery when -rebound 0.2 is used), the same "
                    "AMM and the same built-in bots. This is the paired design used by the sweep.", body))
    els.append(p_el("Rule-based baseline: rule_momentum.py.", h3))
    els.append(p_el("The baseline observes the exchange price (the off-chain “real” price), a "
                    "short and a long moving average, realised volatility, drawdown from the peak, "
                    "the current WETH share of net worth, and the AMM reserves. It only buys or "
                    "sells WETH on the AMM; it never borrows, so it cannot be liquidated. It moves "
                    "a target fraction of net worth into WETH: 70% in a confirmed uptrend, 20% in "
                    "a confirmed downtrend, 15% in a drawdown that is still below the slow average, "
                    "and otherwise keeps the current allocation.", body))
    els.append(p_el("Risk controls: at least 30% USD in the bull target, at most 2% of AMM "
                    "reserves per trade, 3% slippage tolerance, two consecutive confirmations "
                    "before changing the target, and no leverage. The first version also de-risked "
                    "on high volatility alone; in the V-shaped scenario it kept selling into the "
                    "rebound, so the rule was changed to require an actual downtrend (price below "
                    "the slow average). This is the kind of correction that must happen before the "
                    "baseline is used for a fair comparison.", body))
    els.append(p_el("LLM agent: llm_trader_v2.py.", h3))
    els.append(p_el("The pipeline is observe → build prompt → model returns JSON → code "
                    "validation → execute → remember. The model sees numeric observations only: "
                    "exchange, oracle, lending and pool prices; pool depth and the pool-vs-exchange "
                    "basis; the last 16 exchange prices, one-step and three-step returns, realised "
                    "volatility and drawdown; wallet USD/WETH, collateral, debt, health factor, net "
                    "worth and WETH exposure; the liquidation price and extra borrow room; a compact "
                    "summary of recent AMM flow; and the last six decisions with their results. No "
                    "private key, API key, address or on-chain text is put into the prompt.", body))
    els.append(p_el("The model may return at most three actions from a strict allow-list: buy_weth, "
                    "sell_weth, deposit, withdraw, borrow and repay. The code validates the plan "
                    "sequentially through USD, WETH, collateral and debt, so a borrow followed by a "
                    "buy is checked against the post-borrow balance. Swaps are capped at 2% of AMM "
                    "reserves; WETH exposure is capped at 85% of net worth; borrows are capped at "
                    "55% LTV and at the amount that keeps health ≥ 1.6; withdrawals must also leave "
                    "health ≥ 1.6; and if health falls below 1.45 the plan is ignored and the agent "
                    "de-risks deterministically. Every action is re-clamped against fresh on-chain "
                    "state immediately before sending. The model proposes; the code decides.", body))

    els.append(p_el("2. Evaluation protocol", h2))
    els.append(p_el("The experiment has two scenarios: the default crash (25 s, 30% fall over 20 s) "
                    "and the V-shaped crash (the same fall followed by a 20% recovery). Each scenario "
                    "uses three random seeds. Both agents run in every simulation, alongside the "
                    "built-in arbitrageur, liquidator, noise traders and leveraged borrowers. The "
                    "metrics are PnL, alpha (PnL minus the PnL of holding the starting portfolio), "
                    "the number of liquidations, the number of trades, the number of decisions and "
                    "holds, LLM errors and reverts, the number of LLM calls, and the mean decision "
                    "latency.", body))
    els.append(p_el("Alpha is the main comparison, not raw PnL: a 30% market fall makes almost "
                    "everyone lose money, so the question is whether the strategy lost less than "
                    "simply holding the starting portfolio. Built-in groups have larger starting "
                    "capital than the external agents, so their raw PnL is not comparable; compare "
                    "alpha and its sign, not the raw PnL column.", body))

    els.append(p_el("3. Results (preliminary mock-model run)", h2))
    els.append(p_el("Important caveat: the checked-in runs used cmd/mockllm. The mock model does "
                    "not read the prompt and returns random but correctly formatted actions. The "
                    "numbers below therefore validate the pipeline, logging, validation and "
                    "aggregation; they are not evidence about LLM trading behaviour. The final "
                    "report must rerun the same sweep with a real OpenAI-compatible model.", body))
    els.append(table_el([
        ["Scenario", "Agent", "PnL (USD)", "Alpha (USD) [min, max]", "Alpha %", "Liq.", "Trades / decisions / holds"],
        ["default", "rule", "−16,837", "+12,998 [+10,443, +16,120]", "6.50%", "0", "5 / 30 / 25"],
        ["default", "llm", "−29,726", "+109 [−152, +480]", "0.05%", "0", "4 / 7 / 3"],
        ["vshape", "rule", "−8,419", "+1,369 [−3,261, +8,158]", "0.68%", "0", "6 / 23 / 17"],
        ["vshape", "llm", "−9,725", "+63 [−254, +338]", "0.03%", "0", "2 / 6 / 4"],
    ], cell_style, cell_p, bold))
    els.append(p_el("The LLM made 7 calls per run on average and its mean decision latency was "
                    "0.31 s. Errors and reverts were 0 except for one seed with one error, and no "
                    "external agent was liquidated. The rule-based baseline has a clear positive "
                    "alpha in the default crash (+12,998 USD, 6.5% of starting capital) and a "
                    "small, noisy positive alpha in the V-shaped scenario (+1,369 USD). The mock "
                    "LLM is essentially flat in both scenarios, which is what a random valid action "
                    "should produce. The mock runs also show that the validation layer is active: "
                    "some proposed actions are rejected, and errors and reverts are counted "
                    "separately from holds.", body))

    els.append(p_el("4. Decision cases (pipeline validation)", h2))
    els.append(p_el("These are three mock-model decisions from the default scenario. They show "
                    "that the observe → prompt → validate → execute → remember loop works, and they "
                    "illustrate the three cases the report must cover. They are not real LLM "
                    "decisions and must be replaced after the real-model rerun.", body))
    els.append(p_el("A decision that went well: sell before a fall.", h3))
    els.append(p_el("At t = 14.78 s, with the exchange price at 1,989 and the pool at 2,045, the "
                    "model proposed selling 2.128 WETH. The code accepted the action, the trade "
                    "executed, and the next observed price was 1,943.75, a 2.28% fall. The "
                    "direction was right, so the decision scores +0.0228 in the direction check. "
                    "The result is consistent, but the mock model’s reason (“mock decision #85”) "
                    "shows that the text is not a real justification.", body))
    els.append(p_el("A decision that went badly: buy before a larger fall.", h3))
    els.append(p_el("At t = 26.57 s, with the exchange price at 1,943.75 and the pool at 1,959, "
                    "the model proposed buying WETH with 4,802 USD. The code accepted it, but the "
                    "next observed price was 1,713.80, an 11.83% fall, so the direction was wrong "
                    "(score −0.1183). This is exactly the kind of case the real report should "
                    "analyse: was the model reading a false rebound, or was the crash simply "
                    "unpredictable?", body))
    els.append(p_el("A decision blocked by the validation layer.", h3))
    els.append(p_el("At t = 21.34 s, with no collateral and no debt, the model proposed borrowing "
                    "1,682 USD. The code rejected it because there was no collateral and therefore "
                    "no room under the 55% LTV policy. The validated action list was empty. This is "
                    "the safety boundary working: an invalid model output never becomes a "
                    "transaction. The real-model report should include at least one case where the "
                    "validation layer truncated an amount, not only one where it rejected an action "
                    "completely.", body))

    els.append(p_el("5. Discussion and remaining work", h2))
    els.append(p_el("The implementation side of Task 2.2 is complete: both agents run reliably, "
                    "the LLM pipeline is observable and logged, and the validation layer enforces "
                    "the risk policy. The mock runs prove that the plumbing works, but they say "
                    "nothing about whether a real model reads the market well or whether the prompt "
                    "is any good. The final evaluation must rerun the same paired sweep with a real "
                    "model and report the mean and range over three seeds, the number of calls, the "
                    "latency and the API cost.", body))
    els.append(p_el("Two fairness points matter in the final comparison. First, both agents must "
                    "run in the same simulation and under the same seed; comparing separate runs "
                    "would confound the strategy with different block timing and bot behaviour. "
                    "Second, LLM latency is a real disadvantage, not experimental error: a model "
                    "that takes ten seconds to answer is late in a fast crash. The report should "
                    "state the decision interval and the measured latency next to the alpha.", body))

    els.append(p_el("6. Reproducibility", h2))
    els.append(p_el("Offline pipeline check (no API key):", body))
    els.append(p_el("go run ./cmd/mockllm -hold 0.2 -garbage 0.05 &", body))
    els.append(p_el("export LLM_BASE_URL=http://127.0.0.1:28199/v1 LLM_MODEL=mock LLM_API_KEY=none", body))
    els.append(p_el("PYTHON=.venv/bin/python3 .venv/bin/python3 pysdk/examples/sweep_task22.py --seeds 1,2,3 --parallel 2", body))
    els.append(p_el(".venv/bin/python3 pysdk/examples/analyze_task22.py", body))
    els.append(p_el("Real model: check the endpoint first, then rerun the same sweep.", body))
    els.append(p_el("export LLM_BASE_URL=... LLM_MODEL=... LLM_API_KEY_FILE=$HOME/.llm-key", body))
    els.append(p_el(".venv/bin/python3 pysdk/examples/llm_check.py", body))
    els.append(p_el("PYTHON=.venv/bin/python3 .venv/bin/python3 pysdk/examples/sweep_task22.py --seeds 1,2,3 --parallel 2", body))
    els.append(p_el(".venv/bin/python3 pysdk/examples/analyze_task22.py", body))
    els.append(p_el("The design notes are in pysdk/examples/TASK22_DESIGN.md; the per-seed table, "
                    "the decision cases and the raw decision logs are in results/task22/. The "
                    "checked-in table is explicitly marked preliminary/mock and must be replaced "
                    "with the real-model table before submission.", body))
    return els


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "report.odt"))
    a = ap.parse_args()
    doc = load(os.path.join(ROOT, "report.odt"))

    heading = None
    for p in doc.text.getElementsByType(P):
        if teletype.extractText(p).startswith("Research – task B"):
            heading = p
            break
    if heading is None:
        raise SystemExit("could not find the 'Research – task B' heading in report.odt")

    h2_start, h2, h3, body, bold, table_style, cell_style, cell_p = make_styles(doc)
    for el in build_elements(h2_start, h2, h3, body, bold, table_style, cell_style, cell_p):
        doc.text.insertBefore(el, heading)

    doc.save(a.out)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
