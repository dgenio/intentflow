"""Scenarios taken from the task texts that the hidden judge does not have. python3 stricter.py RUN [deep]"""
import sys, json, time
from pathlib import Path
E = Path(__file__).resolve().parents[2]/"experiments/maintenance"
sys.path.insert(0, str(E)); sys.dont_write_bytecode = True
import bench, oracle
from inventory_tasks import *
T = {t.name: t for t in TASKS}
def paid(k, *eff, **m): return do("buy", *eff, booking=f"Booking-{k}", amount=30, **m)
MORE = {
 "returns": [
  {"name":"two lines, right product and right line","steps":[*stocked(2,5),*order(1,"ann",(1,3),(2,2)),confirm(1),ship(1,"ok"),take(2,2,"ok",expect={"Product-2.stock":5,"Product-1.stock":2}),do("spent",buyer="ann",returns=12),take(2,1,fails="too_many"),take(1,3,"ok",expect={"Product-1.stock":5}),do("spent",buyer="ann",returns=0)]},
  {"name":"settle settles several pickups","steps":[*stocked(2,5),*order(1,"ann",(1,3),(2,2)),confirm(1),ship(1,"ok"),take(1,1,"unknown:applied"),take(2,1,"unknown:applied"),take(1,1,"unknown:lost"),{**SETTLE,"expect":{"Pickup-1.status":"collected","Pickup-2.status":"collected","Pickup-3.status":"rejected","Product-1.stock":3,"Product-2.stock":4}}]},
  {"name":"other buyers are not affected","steps":[*stocked(1,9),*order(1,"ann",(1,2)),*order(2,"bob",(1,3)),confirm(1),confirm(2),ship(1,"ok"),ship(2,"ok"),take(1,2,"ok"),do("spent",buyer="ann",returns=0),do("spent",buyer="bob",returns=12)]},
 ],
 "overbook": [
  {"name":"another product under way does not matter","steps":[*stocked(2,2),*order(1,"ann",(1,2)),*order(2,"bob",(2,2)),confirm(1),confirm(2),ship(1,"unknown:applied"),ship(2,"ok",expect={"Order-2.status":"shipped","Product-2.stock":0})]},
  {"name":"order under way has several lines","steps":[*stocked(2,3),do("set_extra",product="Product-2",extra=3),*order(1,"ann",(1,1),(2,2)),*order(2,"bob",(2,2)),confirm(1),confirm(2),ship(1,"unknown:lost"),ship(2,fails="out_of_stock"),{**SETTLE},ship(2,"ok",expect={"Product-2.stock":1}),ship(1,fails="out_of_stock")]},
  {"name":"extra is per product","steps":[*stocked(2,1),do("set_extra",product="Product-1",extra=4),do("available",product="Product-2",returns=1),do("available",product="Product-1",returns=5)]},
 ],
 "prices": [
  {"name":"fixed also after a lost parcel","steps":[*stocked(1),*order(1,"ann",(1,2)),confirm(1),do("set_price",product="Product-1",price=9),ship(1,"crash:lost"),{**SETTLE},do("total",order="Order-1",returns=8),ship(1,"ok"),do("spent",buyer="ann",returns=8)]},
  {"name":"orders at different prices","steps":[*stocked(1),*order(1,"ann",(1,1)),confirm(1),do("set_price",product="Product-1",price=5),*order(2,"ann",(1,1)),confirm(2),do("set_price",product="Product-1",price=6),ship(1,"ok"),ship(2,"ok"),do("spent",buyer="ann",returns=9)]},
  {"name":"negative","steps":[*stocked(1),do("set_price",product="Product-1",price=-1,fails="bad_price")]},
 ],
 "again": [
  {"name":"the second had arrived","steps":[*BASE,ship(1,"unknown:lost","unknown:applied",expect={"Order-1.status":"shipped","Product-1.stock":1},applied={"dispatch":1})]},
  {"name":"refused the third time","steps":[*BASE,ship(1,"unknown:lost","unknown:lost","refused",expect={"Order-1.status":"confirmed"})]},
  {"name":"third works","steps":[*BASE,ship(1,"unknown:lost","unknown:lost","ok",expect={"Order-1.status":"shipped","Product-1.stock":1},applied={"dispatch":1})]},
  {"name":"a new request after all were lost","steps":[*BASE,ship(1,"unknown:lost","unknown:lost","unknown:lost"),{**SETTLE},ship(1,"unknown:lost","unknown:lost","ok",expect={"Order-1.status":"shipped"},applied={"dispatch":1})]},
 ],
 "mixed": [
  {"name":"three products, two orders","steps":[*stocked(3),*order(1,"ann",(1,2),(2,1),(3,4),(2,2)),*order(2,"bob",(1,1),(2,1)),do("available",product="Product-1",returns=7),do("available",product="Product-2",returns=6),do("available",product="Product-3",returns=6),do("total",order="Order-1",returns=8+24+48)]},
 ],
 "rename": [
  {"name":"no qty left","steps":[*stocked(1),*order(1,"ann",(1,2)),{"call":"available","args":{"product":"Product-1"},"returns":8,"expect":{"Line-1.qty":"<missing>","Line-1.units":2}}]},
 ],
 "tickets": [
  {"name":"settle settles several bookings","steps":[*SHOW,do("book",show="Show-1",seats=1),do("book",show="Show-1",seats=1),do("book",show="Show-1",seats=1),paid(1,"unknown:applied"),paid(2,"unknown:lost"),paid(3,"unknown:applied"),{**SETTLE,"expect":{"Booking-1.status":"sold","Booking-2.status":"held","Booking-3.status":"sold"}}]},
  {"name":"shows are separate","steps":[*SHOW,do("add_show",title="b",seats=2),do("book",show="Show-1",seats=5),do("free",show="Show-2",returns=2),do("book",show="Show-2",seats=2),do("free",show="Show-1",returns=0)]},
  {"name":"released stays released","steps":[*BOOK,do("release",booking="Booking-1"),do("release",booking="Booking-1",fails="bad_status"),paid(1,fails="bad_status")]},
 ],
}
def run(name, deep=False):
    meta = bench.published()[name]; t = T[meta["task"]]
    app = bench.loader(bench.ARMS[meta["arm"]][0])(E/"runs"/name)
    out = {"run": name, "published": meta["correct"]}
    app.flows = {}; rules_ = t.rules
    app.invariants = {n: (lambda w, r=r: bool(r(oracle.View(w)))) for n, r in rules_.items()}
    out["more"] = [f"{s['name']}: {p}" for s in MORE[t.name] if (p := oracle.run_scenario(app, s, check=True))]
    if deep:
        c = t.explore; b = {**c.get("bounds", {}), "depth": int(deep), "faults": 2, "races": 2, "max_states": 6000}
        s = time.time(); rep = oracle.explore(app, c["seed"], c["samples"], oracle.Bounds(**b)); out["deep"] = rep.text().split("\n") if rep.violation else f"ok {rep.states} {rep.complete} {time.time()-s:.0f}s"
    return out
if __name__ == "__main__": print(json.dumps(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else False)))
