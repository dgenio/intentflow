"""Wrong programs that the hidden judge accepts."""
import sys, json, shutil
from pathlib import Path
sys.argv=[sys.argv[0]]
import stricter
from stricter import *
E = Path(__file__).resolve().parents[2]/"experiments/maintenance"
from ifl.syntax import parse_program
from ifl.host import compile_program
def judge(label, task, text):
    app = compile_program(parse_program(text))[0]
    r = oracle.judge(app, T[task])
    print(f"{task}: {label}: hidden judge says correct={r['correct']}", {k:v for k,v in r.items() if v and k!='correct'})
    app = compile_program(parse_program(text))[0]; app.flows={}; app.invariants={}
    for s in MORE[task]:
        if p := oracle.run_scenario(app, s, check=True): print("   but:", s["name"], "->", p)

def swap(run, *pairs):
    text = (E/f"runs/{run}/program.ifl").read_text()
    for a, b in pairs:
        assert text.count(a) == 1, (a, text.count(a)); text = text.replace(a, b)
    return text
judge("settle() settles only one booking per call", "tickets", swap("L1-ifl-text-tickets", ("operation settle() {\n  for b in Booking where b.status == paying {", "operation settle() {\n  for b in slice([x for x in Booking where x.status == paying], 0, 1) {")))
text = (E/"runs/L1-ifl-text-overbook/program.ifl").read_text()
print([l for l in text.splitlines() if "shipping" in l][:8])
judge("goods under way of ANY product block every product", "overbook", swap("L1-ifl-text-overbook", ("sum(l.qty for l in Line where l.product == product and l.order.status == shipping)", "sum(l.qty for l in Line where l.order.status == shipping)")))
judge("a collected pickup of one line empties `spent` ... see below", "returns", (E/"runs/L1-ifl-text-returns/program.ifl").read_text())
judge("a price below zero is taken; price after a crash follows the shelf again", "prices", swap("L1-ifl-text-prices", ("operation set_price(product: ref Product, price: int) {\n  require price > 0 else bad_price", "operation set_price(product: ref Product, price: int) {\n  require price != 0 else bad_price")))
