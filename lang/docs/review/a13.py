from h import *
P="""
enum S { a, b, c }
table J { s: S = a, spoiled: bool = false
  flow s: a -> b, b -> a | c }
operation create() { insert J {} }
operation spoil(j: ref J) { j.spoiled = true }
operation go(j: ref J) { require j.s == a else no
  j.s = b }
operation back(j: ref J) { require j.s == b else no
  j.s = a }
operation finish(j: ref J) { require j.s == b and not j.spoiled else no
  j.s = c }
"""
d=project(P,explore={}); cli(d,"check")
